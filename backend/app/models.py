import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Numeric, Boolean, Integer, DateTime, ForeignKey, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from .database import Base

def generate_uuid():
    return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # Relationships
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")
    keyword_mappings = relationship("KeywordMapping", back_populates="user", cascade="all, delete-orphan")


class RewardPartner(Base):
    __tablename__ = "reward_partners"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    merchant_keyword = Column(String(100), unique=True, nullable=False, index=True)
    # Store e.g. 0.05 for 5%
    reward_percentage = Column(Numeric(5, 4), nullable=False, default=0.0)
    # Store e.g. 10.00 for 10x points
    points_multiplier = Column(Numeric(5, 2), nullable=False, default=1.00)


class KeywordMapping(Base):
    __tablename__ = "keyword_mappings"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    keyword = Column(String(100), nullable=False)
    assigned_category = Column(String(100), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)

    # Relationships
    user = relationship("User", back_populates="keyword_mappings")

    __table_args__ = (
        UniqueConstraint("user_id", "keyword", name="unique_user_keyword"),
    )


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    raw_message = Column(String, nullable=False)
    description = Column(String(255), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False) # positive = incoming/credit, negative = outbound/debit
    direction = Column(String(10), nullable=False) # 'INCOMING' or 'OUTBOUND'
    category = Column(String(100), nullable=False, default="Miscellaneous")
    is_manual_override = Column(Boolean, nullable=False, default=False)
    expected_savings = Column(Numeric(12, 2), nullable=False, default=0.00)
    expected_points = Column(Integer, nullable=False, default=0)
    transaction_timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # Relationships
    user = relationship("User", back_populates="transactions")

    __table_args__ = (
        UniqueConstraint("user_id", "raw_message", "transaction_timestamp", name="unique_user_transaction"),
        CheckConstraint("direction IN ('INCOMING', 'OUTBOUND')", name="check_direction_values"),
        CheckConstraint("expected_savings >= 0", name="check_savings_positive"),
        CheckConstraint("expected_points >= 0", name="check_points_positive"),
    )
