"""ORM models.

Columns prefixed ``gt_`` hold synthetic ground truth. They are used only to evaluate
models and ring detection and are never used as features or shown as evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="analyst")  # admin | analyst | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Customer(Base):
    __tablename__ = "customers"
    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    segment: Mapped[str] = mapped_column(String(20), default="personal")
    kyc_score: Mapped[float] = mapped_column(Float, default=0.5)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(20), default="synthetic")


class Account(Base):
    __tablename__ = "accounts"
    account_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.customer_id"), nullable=True, index=True)
    account_type: Mapped[str] = mapped_column(String(20), default="personal")
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    data_source: Mapped[str] = mapped_column(String(20), default="synthetic")
    risk_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    risk_tier: Mapped[str] = mapped_column(String(12), default="low", index=True)
    model_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    split: Mapped[str | None] = mapped_column(String(10), nullable=True)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    gt_is_fraud: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gt_ring_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gt_fraud_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    customer: Mapped[Customer | None] = relationship()


class Device(Base):
    __tablename__ = "devices"
    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_type: Mapped[str] = mapped_column(String(20), default="unknown")
    os: Mapped[str] = mapped_column(String(30), default="unknown")


class IPAddress(Base):
    __tablename__ = "ip_addresses"
    ip_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ip_address: Mapped[str] = mapped_column(String(45), unique=True, index=True)
    ip_type: Mapped[str] = mapped_column(String(20), default="residential")


class Merchant(Base):
    __tablename__ = "merchants"
    merchant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40))
    is_high_risk: Mapped[bool] = mapped_column(Boolean, default=False)


class Transaction(Base):
    __tablename__ = "transactions"
    transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    tx_type: Mapped[str] = mapped_column(String(16), index=True)
    src_account: Mapped[str | None] = mapped_column(ForeignKey("accounts.account_id"), nullable=True, index=True)
    dst_account: Mapped[str | None] = mapped_column(ForeignKey("accounts.account_id"), nullable=True, index=True)
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.merchant_id"), nullable=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    channel: Mapped[str] = mapped_column(String(20), default="online")
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.device_id"), nullable=True)
    ip_id: Mapped[str | None] = mapped_column(ForeignKey("ip_addresses.ip_id"), nullable=True)
    data_source: Mapped[str] = mapped_column(String(20), default="synthetic")
    risk_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    reason_mask: Mapped[int] = mapped_column(Integer, default=0)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    gt_is_fraud: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FraudRing(Base):
    __tablename__ = "fraud_rings"
    ring_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(12), index=True)  # ring | watchlist
    severity: Mapped[str] = mapped_column(String(12))
    score: Mapped[float] = mapped_column(Float, index=True)
    size: Mapped[int] = mapped_column(Integer)
    suspicious_transactions: Mapped[int] = mapped_column(Integer, default=0)
    suspicious_value: Mapped[float] = mapped_column(Float, default=0.0)
    mean_member_risk: Mapped[float] = mapped_column(Float, default=0.0)
    typologies: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    review_status: Mapped[str] = mapped_column(String(16), default="open")  # open | investigating | confirmed | dismissed


class RingMember(Base):
    __tablename__ = "ring_members"
    ring_id: Mapped[str] = mapped_column(ForeignKey("fraud_rings.ring_id", ondelete="CASCADE"), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.account_id"), primary_key=True, index=True)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    alert_type: Mapped[str] = mapped_column(String(16), index=True)  # transaction | account | ring
    severity: Mapped[str] = mapped_column(String(12), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    transaction_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    account_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ring_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)  # new | acknowledged | escalated | resolved | false_positive
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="batch")  # batch | live


class Case(Base):
    __tablename__ = "cases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | in_progress | closed
    priority: Mapped[str] = mapped_column(String(12), default="medium")
    account_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ring_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    notes: Mapped[list["CaseNote"]] = relationship(back_populates="case", cascade="all, delete-orphan", order_by="CaseNote.created_at")


class CaseNote(Base):
    __tablename__ = "case_notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    case: Mapped[Case] = relationship(back_populates="notes")


class Feedback(Base):
    __tablename__ = "analyst_feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[str] = mapped_column(String(20))  # confirmed_fraud | false_positive
    comment: Mapped[str] = mapped_column(Text, default="")
    model_score: Mapped[float] = mapped_column(Float, default=0.0)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(40), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    production_model: Mapped[str] = mapped_column(String(40))
    metrics: Mapped[dict] = mapped_column(JSON)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    uploaded_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rows_received: Mapped[int] = mapped_column(Integer, default=0)
    rows_valid: Mapped[int] = mapped_column(Integer, default=0)
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


Index("ix_tx_src_time", Transaction.src_account, Transaction.timestamp)
