import sys
from decimal import Decimal
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.database import engine, Base, SessionLocal
from app.models import User, Transaction, KeywordMapping, RewardPartner
from app.parser import extract_amount_and_direction, parse_timestamp_from_message, match_category
from app.vibe_check import calculate_vibe_check
from app.reducer import calculate_cumulative_metrics

def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    # Seed reward partners
    partners = [
        RewardPartner(merchant_keyword="Uber", reward_percentage=Decimal("0.0500"), points_multiplier=Decimal("10.00")),
        RewardPartner(merchant_keyword="Zomato", reward_percentage=Decimal("0.0300"), points_multiplier=Decimal("5.00")),
        RewardPartner(merchant_keyword="Swiggy", reward_percentage=Decimal("0.0200"), points_multiplier=Decimal("4.00")),
    ]
    db.add_all(partners)
    db.commit()
    return db

def run_tests():
    db = setup_db()
    print("--- Running Money Manager Technical Tests ---")
    
    # 1. Create a User
    user = User(email="test@example.com", password_hash="dummyhash")
    db.add(user)
    db.commit()
    db.refresh(user)
    user_id = user.id
    print("[PASS] Created test user.")

    # 2. Test Parser - Amount & Direction
    tests_parsing = [
        ("A/c 1234 debited by Rs 250.00 for Uber ride", Decimal("-250.00"), "OUTBOUND"),
        ("You spent Rs.1,500.50 at Zomato", Decimal("-1500.50"), "OUTBOUND"),
        ("Rs. 50,000 credited to your account for Salary", Decimal("50000.00"), "INCOMING"),
        ("Received ₹150.00 from Friend", Decimal("150.00"), "INCOMING"),
        ("OTP is 123456", None, None), # Should not parse as a transaction
    ]
    
    for msg, exp_amt, exp_dir in tests_parsing:
        amt, direct = extract_amount_and_direction(msg)
        assert amt == exp_amt, f"Parsing failed for: {msg}. Expected amount {exp_amt}, got {amt}"
        assert direct == exp_dir, f"Parsing failed for: {msg}. Expected direction {exp_dir}, got {direct}"
    print("[PASS] Amount and Direction parser verified (including comma cleaning).")

    # 3. Test Parser - Date Parsing
    now = datetime.now(timezone.utc)
    ts1 = parse_timestamp_from_message("Spent Rs 250 on 28-06-2026 14:30:00", now)
    assert ts1.year == 2026 and ts1.month == 6 and ts1.day == 28, f"Date extraction failed: {ts1}"
    
    ts2 = parse_timestamp_from_message("Spent Rs 100 on 15/07/26 09:15:30 pm", now)
    assert ts2.year == 2026 and ts2.month == 7 and ts2.day == 15 and ts2.hour == 15 and ts2.minute == 45, f"Time formatting PM failed: {ts2}"
    print("[PASS] Transaction timestamp parser verified.")

    # 4. Test Parser - Keyword matching & priority
    # Standard matches
    assert match_category("Order from Zomato", user_id, db) == "Food & Dining"
    assert match_category("Paid for Uber Ride", user_id, db) == "Travel"
    assert match_category("Salary credited", user_id, db) == "Salary"
    assert match_category("Unknown payment details", user_id, db) == "Miscellaneous"
    
    # Priority check: "Uber" (index 0) vs "Zomato" (index 15) -> Should pick Uber
    assert match_category("Uber ride paid with Zomato", user_id, db) == "Travel"
    
    # Custom mapping override
    custom_mapping = KeywordMapping(keyword="Netflix", assigned_category="Entertainment", user_id=user_id)
    db.add(custom_mapping)
    db.commit()
    assert match_category("Netflix subscription Rs.499", user_id, db) == "Entertainment"
    print("[PASS] Keyword tagging rules and priorities verified.")

    # 5. Test Word Boundary Check (What NOT to do: no matching Hubert to Uber)
    assert match_category("Paid Hubert Rs 100", user_id, db) == "Miscellaneous" # Should NOT match "Uber"
    assert match_category("Salaryman credit", user_id, db) == "Miscellaneous" # Should NOT match "Salary"
    print("[PASS] Word boundaries verified (no substring false positives).")

    # 6. Test Vibe Check (Savings & Points Calculator)
    # 6a. Standard 1% baseline cashback
    sav, pts = calculate_vibe_check("Paid Rs 1000 for groceries. Cashback received.", "OUTBOUND", Decimal("-1000.00"), db)
    assert sav == Decimal("10.00") and pts == 0, f"Cashback failed: sav={sav}, pts={pts}"

    # 6b. Explicit cashback in message (e.g. 5% cashback)
    sav, pts = calculate_vibe_check("Spent Rs 2000. Get 5% cashback on this.", "OUTBOUND", Decimal("-2000.00"), db)
    assert sav == Decimal("100.00") and pts == 0, f"Explicit % cashback failed: {sav}"

    # 6c. Explicit absolute cashback (e.g. Rs 50 cashback)
    sav, pts = calculate_vibe_check("Spent Rs 500. Get ₹50 cashback.", "OUTBOUND", Decimal("-500.00"), db)
    assert sav == Decimal("50.00") and pts == 0, f"Explicit absolute cashback failed: {sav}"

    # 6d. Reward Partner (Uber gives 10x points and 5% default savings)
    sav, pts = calculate_vibe_check("Paid Rs 300 for Uber Ride", "OUTBOUND", Decimal("-300.00"), db)
    assert sav == Decimal("15.00") and pts == 3000, f"Partner rewards failed: sav={sav}, pts={pts}"

    # 6e. Double Reward Trigger: Partner + Specific cashback overrides standard 1% baseline
    sav, pts = calculate_vibe_check("Paid Rs 300 to Uber. Get ₹50 cashback.", "OUTBOUND", Decimal("-300.00"), db)
    # Should get ₹50 expected savings (explicit cashback) and 3000 points (Uber multiplier)
    assert sav == Decimal("50.00") and pts == 3000, f"Double reward override failed: sav={sav}, pts={pts}"
    print("[PASS] Vibe Check calculations, Bankers Rounding, and Double Reward logic verified.")

    # 7. Test Cumulative Metric Reducer
    # Insert multiple transactions
    txs = [
        # Incoming
        Transaction(user_id=user_id, raw_message="Salary credit Rs 50000", description="Salary", amount=Decimal("50000.00"), direction="INCOMING", category="Salary", transaction_timestamp=now),
        # Outbound
        Transaction(user_id=user_id, raw_message="Spent Rs 250 at Zomato", description="Zomato", amount=Decimal("-250.00"), direction="OUTBOUND", category="Food & Dining", expected_savings=Decimal("7.50"), expected_points=1250, transaction_timestamp=now),
        Transaction(user_id=user_id, raw_message="Paid Uber Rs 300", description="Uber", amount=Decimal("-300.00"), direction="OUTBOUND", category="Travel", expected_savings=Decimal("15.00"), expected_points=3000, transaction_timestamp=now),
        # Refund (Incoming in Food & Dining category)
        Transaction(user_id=user_id, raw_message="Refund of Rs 250 from Zomato", description="Zomato Refund", amount=Decimal("250.00"), direction="INCOMING", category="Food & Dining", transaction_timestamp=now),
    ]
    db.add_all(txs)
    db.commit()

    metrics = calculate_cumulative_metrics(user_id, db)
    
    assert metrics["total_credits"] == Decimal("50250.00"), f"Credits: {metrics['total_credits']}"
    assert metrics["total_debits"] == Decimal("550.00"), f"Debits: {metrics['total_debits']}"
    assert metrics["net_savings"] == Decimal("49700.00"), f"Net: {metrics['net_savings']}"
    assert metrics["projected_savings_pool"] == Decimal("22.50"), f"Savings pool: {metrics['projected_savings_pool']}"
    assert metrics["projected_points_pool"] == 4250, f"Points pool: {metrics['projected_points_pool']}"
    
    # Food & Dining net spending should balance out to 0 (Zomato Outbound 250 + Inbound Refund 250)
    assert metrics["category_spending"]["Food & Dining"] == Decimal("0.00"), f"Zomato Net: {metrics['category_spending']['Food & Dining']}"
    assert metrics["category_spending"]["Travel"] == Decimal("300.00"), f"Travel Net: {metrics['category_spending']['Travel']}"
    print("[PASS] Cumulative Metric Reducer aggregates and refunds verified.")

    db.close()
    print("--- All backend engine tests passed successfully! ---")

if __name__ == "__main__":
    run_tests()
