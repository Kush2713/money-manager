from pydantic import BaseModel, EmailStr, Field, condecimal
from decimal import Decimal
from datetime import datetime
from typing import Optional, List, Dict

# User Schemas
class UserBase(BaseModel):
    email: EmailStr

class UserCreate(UserBase):
    password: str = Field(..., min_length=8)

class UserResponse(UserBase):
    id: str
    created_at: datetime

    class Config:
        from_attributes = True

class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int

# Ingestion Schemas
class IngestRequest(BaseModel):
    raw_message: str
    fallback_timestamp: Optional[datetime] = None

# Transaction Schemas
class TransactionResponse(BaseModel):
    id: str
    description: str
    amount: Decimal
    direction: str
    category: str
    is_manual_override: bool
    expected_savings: Decimal
    expected_points: int
    transaction_timestamp: datetime

    class Config:
        from_attributes = True

class PaginatedTransactions(BaseModel):
    transactions: List[TransactionResponse]
    pagination: Dict[str, int]

class CategoryUpdateRequest(BaseModel):
    category: str

class CategoryUpdateResponse(BaseModel):
    transaction: TransactionResponse
    updated_metrics: Dict

# Summary Stats Schemas
class SummaryStatsResponse(BaseModel):
    total_credits: Decimal
    total_debits: Decimal
    net_savings: Decimal
    projected_savings_pool: Decimal
    projected_points_pool: int
    category_spending: Dict[str, Decimal]

# Keyword Mapping Schemas
class KeywordMappingBase(BaseModel):
    keyword: str
    assigned_category: str

class KeywordMappingCreate(KeywordMappingBase):
    pass

class KeywordMappingResponse(KeywordMappingBase):
    id: str
    user_id: Optional[str]

    class Config:
        from_attributes = True

# Reward Partner Schemas
class RewardPartnerResponse(BaseModel):
    id: str
    merchant_keyword: str
    reward_percentage: Decimal
    points_multiplier: Decimal

    class Config:
        from_attributes = True
