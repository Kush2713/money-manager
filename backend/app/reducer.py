from sqlalchemy import func
from sqlalchemy.orm import Session
from decimal import Decimal
from .models import Transaction

def calculate_cumulative_metrics(user_id: str, db: Session) -> dict:
    """
    Computes user balance and spending statistics.
    All calculations retrieve high-precision numbers.
    """
    # 1. Total credits: sum of INCOMING transaction amounts (which are stored as positive)
    credits_sum = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id,
        Transaction.direction == "INCOMING"
    ).scalar()
    total_credits = Decimal(str(credits_sum or "0.00"))

    # 2. Total debits: sum of OUTBOUND transaction amounts (which are stored as negative)
    # Return absolute value for user-facing debit totals
    debits_sum = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id,
        Transaction.direction == "OUTBOUND"
    ).scalar()
    total_debits = abs(Decimal(str(debits_sum or "0.00")))

    # 3. Net Savings: credits - debits (credits + negative debits in DB)
    net_savings = total_credits - total_debits

    # 4. Expected savings & points pools
    savings_sum = db.query(func.sum(Transaction.expected_savings)).filter(
        Transaction.user_id == user_id
    ).scalar()
    projected_savings_pool = Decimal(str(savings_sum or "0.00"))

    points_sum = db.query(func.sum(Transaction.expected_points)).filter(
        Transaction.user_id == user_id
    ).scalar()
    projected_points_pool = int(points_sum or 0)

    # 5. Spend per category
    # Net Category Spend = -sum(amount) for that category (so debits increase it, credits decrease/refund it)
    categories = ["Food & Dining", "Travel", "Salary", "Miscellaneous"]
    category_spending = {}

    for cat in categories:
        cat_sum = db.query(func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id,
            Transaction.category == cat
        ).scalar()
        
        net_spent = -Decimal(str(cat_sum or "0.00"))
        
        # Clamp typical debit categories to 0 if they become net positive (credits exceed debits)
        # except Salary, which is naturally credit-heavy and represents inbound income flow.
        if cat != "Salary" and net_spent < 0:
            net_spent = Decimal("0.00")
            
        category_spending[cat] = net_spent

    return {
        "total_credits": total_credits,
        "total_debits": total_debits,
        "net_savings": net_savings,
        "projected_savings_pool": projected_savings_pool,
        "projected_points_pool": projected_points_pool,
        "category_spending": category_spending
    }
