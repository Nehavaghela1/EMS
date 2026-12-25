"""Request models for the six-step pay run (package 8). No logic."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class LopSummaryIn(BaseModel):
    period_year: int
    period_month: int
    employee_id: UUID
    # P23 / O47: "Actual LOP" is computed by the pay run's resolver, never sent.
    lop_adjustment_days: Decimal | None = None
    comment: str | None = None


class LopReversalIn(BaseModel):
    period_year: int
    period_month: int
    source_period_year: int
    source_period_month: int
    employee_id: UUID
    reversed_days: Decimal
    comment: str


class BonusCreateIn(BaseModel):
    employee_id: UUID
    payout_date: date
    bonus_type: str
    amount: Decimal
    comment: str | None = None


class BonusActionIn(BaseModel):
    pay_action: str
    partial_amount: Decimal | None = None
    partial_percent: Decimal | None = None
    remainder_action: str | None = None
    comment: str | None = None


class RecoveryCreateIn(BaseModel):
    employee_id: UUID
    origin_type: str
    origin_id: str
    total_amount: Decimal
    instalment_count: int
    remainder_action: str = "carry_forward"
    comment: str | None = None


class UnlockIn(BaseModel):
    reason: str = ""
