import re
import math
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Tuple
from sqlalchemy.orm import Session
from .models import RewardPartner

def parse_explicit_cashback(message: str, abs_amount: Decimal) -> Tuple[Decimal, bool]:
    """
    Looks for explicit cashback mentions like '₹50 cashback' or '5% cashback'.
    Returns (cashback_amount, was_explicit).
    """
    msg_lower = message.lower()
    
    # 1. Check for absolute cashback value: e.g. "rs. 50 cashback" or "50.00 cashback"
    abs_match = re.search(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{2})?)\s*cashback", msg_lower)
    if abs_match:
        try:
            val = Decimal(abs_match.group(1).replace(",", ""))
            return val, True
        except Exception:
            pass

    # 2. Check for percentage cashback: e.g. "5% cashback"
    pct_match = re.search(r"(\d+(?:\.\d{2})?)\s*%\s*cashback", msg_lower)
    if pct_match:
        try:
            pct = Decimal(pct_match.group(1)) / Decimal("100.00")
            return abs_amount * pct, True
        except Exception:
            pass

    return Decimal("0.00"), False

def calculate_vibe_check(message: str, direction: str, amount: Decimal, db: Session) -> Tuple[Decimal, int]:
    """
    Calculates expected savings and points for outbound transactions.
    Returns (expected_savings, expected_points).
    """
    # 1. Validation: only outbound transactions are eligible
    if direction != "OUTBOUND":
        return Decimal("0.00"), 0

    abs_amount = abs(amount)
    if abs_amount <= 0:
        return Decimal("0.00"), 0

    # 2. Fetch all reward partners
    partners = db.query(RewardPartner).all()
    matched_partner = None

    for partner in partners:
        kw = partner.merchant_keyword.lower()
        # Word boundary lookup
        if re.search(rf"\b{re.escape(kw)}\b", message.lower()):
            matched_partner = partner
            break

    expected_savings = Decimal("0.00")
    expected_points = 0

    # Double Reward Triggers: Partner rules override general cashback
    if matched_partner:
        # Calculate points based on points multiplier
        points_calc = abs_amount * matched_partner.points_multiplier
        # Truncate points (round down to nearest whole integer)
        expected_points = int(math.floor(float(points_calc)))

        # Look for explicit cashback in message text first
        explicit_savings, was_explicit = parse_explicit_cashback(message, abs_amount)
        if was_explicit:
            expected_savings = explicit_savings
        else:
            # Fallback to partner default percentage
            expected_savings = abs_amount * matched_partner.reward_percentage
    else:
        # No partner matched, check for generic cashback terms
        if "cashback" in message.lower():
            explicit_savings, was_explicit = parse_explicit_cashback(message, abs_amount)
            if was_explicit:
                expected_savings = explicit_savings
            else:
                # 1% standard baseline cashback
                expected_savings = abs_amount * Decimal("0.01")

    # Quantize expected savings to 2 decimal places using Banker's Rounding (ROUND_HALF_EVEN)
    expected_savings = expected_savings.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    
    # Safety checks
    if expected_savings < 0:
        expected_savings = Decimal("0.00")
    if expected_points < 0:
        expected_points = 0

    return expected_savings, expected_points
