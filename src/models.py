"""Data models for the Policy Benefits Calculator."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class SubBenefitConfig:
    per_visit_limit: float


@dataclass
class BenefitConfig:
    annual_limit: float
    per_visit_limit: float
    copay_percentage: float = 0.0
    copay_fixed: float = 0.0
    waiting_period_days: int = 0
    deductible: float = 0.0
    exclusions: list[str] = field(default_factory=list)
    sub_benefits: dict[str, SubBenefitConfig] = field(default_factory=dict)


@dataclass
class Policy:
    policy_id: str
    member_id: str
    start_date: date
    end_date: date
    deductible: float
    benefits: dict[str, BenefitConfig]


@dataclass
class Expense:
    expense_id: str
    date: date
    benefit_type: str
    sub_benefit: str
    amount: float
    diagnosis: str
    provider: str


@dataclass
class ExpenseResult:
    expense_id: str
    submitted_amount: float
    covered_amount: float
    copay_amount: float
    member_pays: float
    decision: str          # COVERED | PARTIALLY_COVERED | DENIED
    reason: str
    remaining_annual_limit: float
    remaining_visit_limit: float


@dataclass
class CalculatorState:
    """Mutable state tracking limits consumed across all processed expenses."""
    deductible_remaining: float
    annual_remaining: dict[str, float] = field(default_factory=dict)

    def clone(self) -> "CalculatorState":
        return CalculatorState(
            deductible_remaining=self.deductible_remaining,
            annual_remaining=dict(self.annual_remaining),
        )


@dataclass
class CalculationSummary:
    results: list[ExpenseResult]
    remaining_limits: dict[str, float]
    total_submitted: float
    total_covered: float
    total_member_pays: float
