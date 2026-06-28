import math
from datetime import datetime, timezone, timedelta
from typing import Optional
from decimal import Decimal
from fastapi import FastAPI, Depends, HTTPException, status, Response, Cookie
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .config import settings
from .database import engine, Base, get_db
from .models import User, Transaction, KeywordMapping, RewardPartner
from .schemas import (
    UserCreate, UserResponse, TokenResponse, IngestRequest,
    TransactionResponse, PaginatedTransactions, CategoryUpdateRequest,
    CategoryUpdateResponse, SummaryStatsResponse, KeywordMappingCreate,
    KeywordMappingResponse
)
from .auth import (
    hash_password, verify_password, create_access_token,
    create_refresh_token, decode_token, get_current_user
)
from .parser import extract_amount_and_direction, parse_timestamp_from_message, match_category
from .vibe_check import calculate_vibe_check
from .reducer import calculate_cumulative_metrics

# Initialize FastAPI App
app = FastAPI(title="Money Manager Engine", version="1.0.0")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup Database & Seeding Setup
@app.on_event("startup")
def on_startup():
    # Create tables
    Base.metadata.create_all(bind=engine)
    
    # Seed default Reward Partners if empty
    db = next(get_db())
    try:
        if db.query(RewardPartner).count() == 0:
            default_partners = [
                RewardPartner(merchant_keyword="Uber", reward_percentage=Decimal("0.0500"), points_multiplier=Decimal("10.00")),
                RewardPartner(merchant_keyword="Zomato", reward_percentage=Decimal("0.0300"), points_multiplier=Decimal("5.00")),
                RewardPartner(merchant_keyword="Swiggy", reward_percentage=Decimal("0.0200"), points_multiplier=Decimal("4.00")),
            ]
            db.add_all(default_partners)
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"Error seeding partners: {e}")
    finally:
        db.close()


# ----------------------------------------------------
# 1. AUTHENTICATION ENDPOINTS
# ----------------------------------------------------

@app.post("/api/v1/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    # Check if user exists
    existing_user = db.query(User).filter(User.email == user_in.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create user
    new_user = User(
        email=user_in.email,
        password_hash=hash_password(user_in.password)
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/api/v1/auth/login", response_model=TokenResponse)
def login(response: Response, user_in: UserCreate, db: Session = Depends(get_db)):
    # Verify user
    user = db.query(User).filter(User.email == user_in.email).first()
    if not user or not verify_password(user_in.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    
    # Generate tokens
    access_token = create_access_token(data={"sub": user.id})
    refresh_token = create_refresh_token(data={"sub": user.id})
    
    # Set Refresh Token in secure HTTP-only cookie
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=False, # Set to True in production (requires HTTPS)
        samesite="lax", # Strict or Lax depending on configuration
        path="/api/v1/auth/refresh",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600
    )
    
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    }


@app.post("/api/v1/auth/refresh", response_model=TokenResponse)
def refresh_token(response: Response, refresh_token: Optional[str] = Cookie(None)):
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token missing")
    
    # Decode and validate refresh token
    payload = decode_token(refresh_token)
    user_id = payload.get("sub")
    is_refresh = payload.get("refresh")
    
    if not user_id or not is_refresh:
        raise HTTPException(status_code=401, detail="Invalid token type")
        
    # Generate new access token
    new_access_token = create_access_token(data={"sub": user_id})
    
    return {
        "access_token": new_access_token,
        "token_type": "Bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    }


@app.post("/api/v1/auth/logout")
def logout(response: Response):
    # Clear secure cookie
    response.delete_cookie(key="refresh_token", path="/api/v1/auth/refresh")
    return {"message": "Successfully logged out"}


# ----------------------------------------------------
# 2. INGESTION & TRANSACTION ENDPOINTS
# ----------------------------------------------------

@app.post("/api/v1/transactions/ingest", response_model=TransactionResponse)
def ingest_transaction(
    response: Response,
    request: IngestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    raw = request.raw_message
    
    # 1. Parse amount and direction
    amount, direction = extract_amount_and_direction(raw)
    if amount is None or direction is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message does not contain a valid transaction amount or credit/debit keywords."
        )
    
    # 2. Determine description / merchant
    description = None
    # Match merchant keywords to clean description using word boundaries
    for partner in db.query(RewardPartner).all():
        if re.search(rf"\b{re.escape(partner.merchant_keyword.lower())}\b", raw.lower()):
            description = partner.merchant_keyword
            break
            
    if not description:
        # Match user custom keywords using word boundaries
        for mapping in db.query(KeywordMapping).filter(KeywordMapping.user_id == current_user.id).all():
            if re.search(rf"\b{re.escape(mapping.keyword.lower())}\b", raw.lower()):
                description = mapping.keyword.capitalize()
                break
                
    if not description:
        # General description extraction with noise word filtering
        noise_terms = ["your account", "my account", "your a/c", "a/c", "account", "self", "bank", "credit card", "payment"]
        matches = re.finditer(r"\b(?:for|at|to|from|spent on|paid|spent)\s+([a-zA-Z0-9\s'.,!?]{3,50})\b", raw, re.IGNORECASE)
        best_match = None
        
        for m in matches:
            candidate = m.group(1).strip()
            candidate_words = candidate.split()
            cleaned_words = []
            for w in candidate_words:
                w_clean = w.strip(".,!?")
                if w_clean.lower() in ["rs", "rs.", "inr", "on", "via", "at", "bal", "balance", "for", "to", "received", "credited", "debited"]:
                    break
                if re.match(r"^\d", w_clean):
                    break
                cleaned_words.append(w_clean)
                
            candidate = " ".join(cleaned_words).strip()
            
            if not candidate or len(candidate) < 3:
                continue
            if any(noise in candidate.lower() for noise in noise_terms):
                continue
            if candidate.lower() in ["the", "your", "this", "that"]:
                continue
            best_match = candidate
            break
            
        if best_match:
            description = best_match
        else:
            if "salary" in raw.lower() or "paycheck" in raw.lower():
                description = "Salary"
            else:
                description = "Unknown Transaction"
    
    # 3. Parse timestamp
    timestamp = parse_timestamp_from_message(raw, request.fallback_timestamp)
    
    # 4. Idempotency Check: (user_id, raw_message, transaction_timestamp)
    existing = db.query(Transaction).filter(
        Transaction.user_id == current_user.id,
        Transaction.raw_message == raw,
        Transaction.transaction_timestamp == timestamp
    ).first()
    
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing
        
    # 5. Run automatic category classification
    category = match_category(raw, current_user.id, db)
    
    # 6. Calculate expected savings & points via Vibe Check
    savings, points = calculate_vibe_check(raw, direction, amount, db)
    
    # 7. Write to database
    new_tx = Transaction(
        user_id=current_user.id,
        raw_message=raw,
        description=description,
        amount=amount,
        direction=direction,
        category=category,
        is_manual_override=False,
        expected_savings=savings,
        expected_points=points,
        transaction_timestamp=timestamp
    )
    
    try:
        db.add(new_tx)
        db.commit()
        db.refresh(new_tx)
        response.status_code = status.HTTP_201_CREATED
        return new_tx
    except IntegrityError:
        db.rollback()
        # Rollback and retry lookup if a concurrent transaction succeeded
        existing = db.query(Transaction).filter(
            Transaction.user_id == current_user.id,
            Transaction.raw_message == raw,
            Transaction.transaction_timestamp == timestamp
        ).first()
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
        raise HTTPException(status_code=500, detail="Database write conflict occurred")


@app.get("/api/v1/transactions", response_model=PaginatedTransactions)
def get_transactions(
    limit: int = 20,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Retrieve paginated transactions sorted newest first
    query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    total_records = query.count()
    
    transactions = query.order_by(Transaction.transaction_timestamp.desc())\
                        .limit(limit)\
                        .offset(offset)\
                        .all()
                        
    return {
      "transactions": transactions,
      "pagination": {
        "limit": limit,
        "offset": offset,
        "total_records": total_records
      }
    }


@app.put("/api/v1/transactions/{transaction_id}/category", response_model=CategoryUpdateResponse)
def update_transaction_category(
    transaction_id: str,
    update_in: CategoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Retrieve transaction, checking user ownership
    tx = db.query(Transaction).filter(
        Transaction.id == transaction_id,
        Transaction.user_id == current_user.id
    ).first()
    
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
        
    # Update category parameters
    tx.category = update_in.category
    tx.is_manual_override = True
    db.commit()
    db.refresh(tx)
    
    # Recalculate dashboard aggregates
    metrics = calculate_cumulative_metrics(current_user.id, db)
    
    return {
        "transaction": tx,
        "updated_metrics": metrics
    }


@app.delete("/api/v1/transactions/{transaction_id}")
def delete_transaction(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Retrieve transaction, checking user ownership
    tx = db.query(Transaction).filter(
        Transaction.id == transaction_id,
        Transaction.user_id == current_user.id
    ).first()
    
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
        
    db.delete(tx)
    db.commit()
    
    # Recalculate statistics
    metrics = calculate_cumulative_metrics(current_user.id, db)
    return {
        "message": "Transaction deleted successfully",
        "updated_metrics": metrics
    }


# ----------------------------------------------------
# 3. ANALYTICS & STATS ENDPOINTS
# ----------------------------------------------------

@app.get("/api/v1/analytics/summary", response_model=SummaryStatsResponse)
def get_analytics_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return calculate_cumulative_metrics(current_user.id, db)


# ----------------------------------------------------
# 4. CUSTOM KEYWORD MAPPING SETTINGS ENDPOINTS
# ----------------------------------------------------

@app.get("/api/v1/keywords", response_model=list[KeywordMappingResponse])
def get_keyword_mappings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(KeywordMapping).filter(KeywordMapping.user_id == current_user.id).all()


@app.post("/api/v1/keywords", response_model=KeywordMappingResponse, status_code=status.HTTP_201_CREATED)
def create_keyword_mapping(
    mapping_in: KeywordMappingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Check if keyword already mapped
    existing = db.query(KeywordMapping).filter(
        KeywordMapping.user_id == current_user.id,
        KeywordMapping.keyword == mapping_in.keyword.lower()
    ).first()
    
    if existing:
        raise HTTPException(status_code=400, detail="Keyword already mapped for this user")
        
    new_map = KeywordMapping(
        keyword=mapping_in.keyword.lower(),
        assigned_category=mapping_in.assigned_category,
        user_id=current_user.id
    )
    
    try:
        db.add(new_map)
        db.commit()
        db.refresh(new_map)
        return new_map
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Keyword conflict occurred")


@app.delete("/api/v1/keywords/{keyword_id}")
def delete_keyword_mapping(
    keyword_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    mapping = db.query(KeywordMapping).filter(
        KeywordMapping.id == keyword_id,
        KeywordMapping.user_id == current_user.id
    ).first()
    
    if not mapping:
        raise HTTPException(status_code=404, detail="Keyword mapping not found")
        
    db.delete(mapping)
    db.commit()
    return {"message": "Keyword mapping deleted"}
import re

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
