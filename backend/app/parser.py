import re
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Optional, Tuple, List
from sqlalchemy.orm import Session
from .models import KeywordMapping

GLOBAL_DEFAULTS = [
    {"keyword": "zomato", "assigned_category": "Food & Dining"},
    {"keyword": "swiggy", "assigned_category": "Food & Dining"},
    {"keyword": "eatclub", "assigned_category": "Food & Dining"},
    {"keyword": "uber", "assigned_category": "Travel"},
    {"keyword": "ola", "assigned_category": "Travel"},
    {"keyword": "rapido", "assigned_category": "Travel"},
    {"keyword": "makemytrip", "assigned_category": "Travel"},
    {"keyword": "salary", "assigned_category": "Salary"},
    {"keyword": "paycheck", "assigned_category": "Salary"},
    {"keyword": "direct deposit", "assigned_category": "Salary"},
]

def extract_amount_and_direction(message: str) -> Tuple[Optional[Decimal], Optional[str]]:
    """
    Parses the message to extract transaction amount and direction (INCOMING or OUTBOUND).
    Returns (amount, direction) or (None, None) if parsing fails.
    """
    msg_lower = message.lower()

    # Amount extraction regex: matches Rs., INR, or ₹ followed by digits/decimals, potentially with commas
    amount_pattern = r"(?:rs\.?|inr|₹)\s*([\d,]+\.\d{2}|[\d,]+)"
    
    # 1. Look for targeted verb + amount patterns to reduce confusion
    debit_verbs = r"debit(?:ed)?|spent|paid|sent|withdrawn|payment|transfer(?:red)? to"
    credit_verbs = r"credit(?:ed)?|received|added|refund(?:ed)?|deposit(?:ed)?"
    
    debit_match = re.search(rf"\b({debit_verbs})\b.*?(?:rs\.?|inr|₹)\s*([\d,]+\.\d{{2}}|[\d,]+)", msg_lower)
    credit_match = re.search(rf"\b({credit_verbs})\b.*?(?:rs\.?|inr|₹)\s*([\d,]+\.\d{{2}}|[\d,]+)", msg_lower)

    # Alternate patterns where amount comes before the verb: e.g. "Rs 250 paid"
    debit_alt_match = re.search(rf"(?:rs\.?|inr|₹)\s*([\d,]+\.\d{{2}}|[\d,]+).*?\b({debit_verbs})\b", msg_lower)
    credit_alt_match = re.search(rf"(?:rs\.?|inr|₹)\s*([\d,]+\.\d{{2}}|[\d,]+).*?\b({credit_verbs})\b", msg_lower)

    amount_str = None
    direction = None

    if debit_match:
        amount_str = debit_match.group(2)
        direction = "OUTBOUND"
    elif credit_match:
        amount_str = credit_match.group(2)
        direction = "INCOMING"
    elif debit_alt_match:
        amount_str = debit_alt_match.group(1)
        direction = "OUTBOUND"
    elif credit_alt_match:
        amount_str = credit_alt_match.group(1)
        direction = "INCOMING"
    else:
        # Fallback: search for any amount and infer direction from general context keywords
        all_amounts = re.findall(amount_pattern, msg_lower)
        if all_amounts:
            # Pick first amount
            amount_str = all_amounts[0]
            
            # Check context
            has_debit_keyword = any(re.search(rf"\b{verb}\b", msg_lower) for verb in debit_verbs.split("|"))
            has_credit_keyword = any(re.search(rf"\b{verb}\b", msg_lower) for verb in credit_verbs.split("|"))
            
            if has_debit_keyword and not has_credit_keyword:
                direction = "OUTBOUND"
            elif has_credit_keyword and not has_debit_keyword:
                direction = "INCOMING"
            elif has_debit_keyword and has_credit_keyword:
                # If both are present, search their position in the string relative to amount
                debit_pos = msg_lower.find("debit") if msg_lower.find("debit") != -1 else msg_lower.find("paid")
                credit_pos = msg_lower.find("credit") if msg_lower.find("credit") != -1 else msg_lower.find("received")
                if debit_pos < credit_pos:
                    direction = "OUTBOUND"
                else:
                    direction = "INCOMING"
            else:
                # No clear verbs, check default signs
                direction = "OUTBOUND" # Safe fallback

    if not amount_str:
        return None, None

    # Clean amount string
    try:
        clean_amount = Decimal(amount_str.replace(",", ""))
        # If transaction is outbound, database amount is stored as negative
        if direction == "OUTBOUND":
            clean_amount = -clean_amount
        return clean_amount, direction
    except Exception:
        return None, None


def parse_timestamp_from_message(message: str, fallback: Optional[datetime] = None) -> datetime:
    """
    Attempts to extract transaction timestamp from raw text. Falls back to ingestion time.
    """
    # Look for date patterns like 28-06-2026, 28/06/2026, 28-06-26
    date_match = re.search(r"\b(\d{2})[-/](\d{2})[-/](\d{2,4})\b", message)
    time_match = re.search(r"\b(\d{2}):(\d{2})(?::(\d{2}))?\s*(am|pm|AM|PM)?\b", message)
    
    now = fallback or datetime.now(timezone.utc)
    
    if not date_match:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)

    try:
        day = int(date_match.group(1))
        month = int(date_match.group(2))
        year_str = date_match.group(3)
        if len(year_str) == 2:
            year = 2000 + int(year_str)
        else:
            year = int(year_str)

        hour, minute, second = 12, 0, 0
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2))
            if time_match.group(3):
                second = int(time_match.group(3))
            
            ampm = time_match.group(4)
            if ampm:
                ampm = ampm.lower()
                if ampm == "pm" and hour < 12:
                    hour += 12
                elif ampm == "am" and hour == 12:
                    hour = 0

        # Create datetime with Indian Standard Time (IST) offset as default, then convert to UTC
        # IST is UTC+5:30
        tz_offset = timezone(timedelta(hours=5, minutes=30))
        dt = datetime(year, month, day, hour, minute, second, tzinfo=tz_offset)
        return dt.astimezone(timezone.utc)
    except Exception:
        return now


def match_category(message: str, user_id: str, db: Session) -> str:
    """
    Matches keywords inside message against user-defined and global keyword rules.
    Selects category based on:
    1. First appearance (earliest index)
    2. Longest keyword matching (tie-breaker)
    """
    # 1. Fetch user custom mappings and global mappings
    custom_mappings = db.query(KeywordMapping).filter(KeywordMapping.user_id == user_id).all()
    
    # 2. Combine them (custom mappings override global defaults)
    all_mappings = []
    seen_keywords = set()

    for m in custom_mappings:
        all_mappings.append({"keyword": m.keyword.lower(), "category": m.assigned_category})
        seen_keywords.add(m.keyword.lower())

    for g in GLOBAL_DEFAULTS:
        kw = g["keyword"].lower()
        if kw not in seen_keywords:
            all_mappings.append({"keyword": kw, "category": g["assigned_category"]})

    # 3. Find matches
    matches = []
    for mapping in all_mappings:
        kw = mapping["keyword"]
        # Use word boundaries \b for safe lookup (e.g. avoid matching Hubert for Uber)
        pattern = rf"\b{re.escape(kw)}\b"
        match = re.search(pattern, message.lower())
        if match:
            matches.append({
                "category": mapping["category"],
                "start_idx": match.start(),
                "length": len(kw)
            })

    if not matches:
        return "Miscellaneous"

    # Sort rules:
    # 1. Earlier index in text takes precedence.
    # 2. Longer string length takes precedence.
    matches.sort(key=lambda x: (x["start_idx"], -x["length"]))
    return matches[0]["category"]
