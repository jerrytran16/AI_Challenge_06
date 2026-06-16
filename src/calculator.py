"""
Policy Benefits Calculator
Reusable module for computing insurance coverage per medical expense.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Union

from .models import (
    BenefitConfig,
    CalculationSummary,
    CalculatorState,
    Expense,
    ExpenseResult,
    Policy,
    SubBenefitConfig,
)

# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def load_policy(data: dict) -> Policy:
    """Parse a policy dictionary (from JSON) into a Policy object."""
    benefits: dict[str, BenefitConfig] = {}
    for benefit_name, cfg in data["benefits"].items():
        sub_benefits: dict[str, SubBenefitConfig] = {
            k: SubBenefitConfig(per_visit_limit=v["per_visit_limit"])
            for k, v in cfg.get("sub_benefits", {}).items()
        }
        benefits[benefit_name] = BenefitConfig(
            annual_limit=cfg["annual_limit"],
            per_visit_limit=cfg["per_visit_limit"],
            copay_percentage=cfg.get("copay_percentage", 0.0),
            copay_fixed=cfg.get("copay_fixed", 0.0),
            waiting_period_days=cfg.get("waiting_period_days", 0),
            exclusions=cfg.get("exclusions", []),
            sub_benefits=sub_benefits,
        )
    return Policy(
        policy_id=data["policy_id"],
        member_id=data["member_id"],
        start_date=_parse_date(data["start_date"]),
        end_date=_parse_date(data["end_date"]),
        deductible=float(data.get("deductible", 0)),
        benefits=benefits,
    )


def load_expenses(data: list[dict]) -> list[Expense]:
    """Parse a list of expense dictionaries (from JSON) into Expense objects."""
    return [
        Expense(
            expense_id=e["expense_id"],
            date=_parse_date(e["date"]),
            benefit_type=e["benefit_type"],
            sub_benefit=e["sub_benefit"],
            amount=float(e["amount"]),
            diagnosis=e["diagnosis"],
            provider=e["provider"],
        )
        for e in data
    ]


def load_policy_from_file(path: str) -> Policy:
    with open(path, "r", encoding="utf-8") as f:
        return load_policy(json.load(f))


def load_expenses_from_file(path: str) -> list[Expense]:
    with open(path, "r", encoding="utf-8") as f:
        return load_expenses(json.load(f))


# ---------------------------------------------------------------------------
# Core calculation
# ---------------------------------------------------------------------------

def _initial_state(policy: Policy) -> CalculatorState:
    annual_remaining = {
        benefit: cfg.annual_limit
        for benefit, cfg in policy.benefits.items()
    }
    return CalculatorState(
        deductible_remaining=policy.deductible,
        annual_remaining=annual_remaining,
    )


def _parse_date(value: Union[str, date]) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%Y-%m-%d").date()


def _round2(value: float) -> float:
    return round(value, 2)


def _process_single_expense(
    expense: Expense,
    policy: Policy,
    state: CalculatorState,
) -> ExpenseResult:
    """
    Apply all benefit rules to one expense and update state in place.
    Returns an ExpenseResult describing the coverage decision.
    """
    benefit_cfg = policy.benefits.get(expense.benefit_type)

    # ── Unknown benefit type ────────────────────────────────────────────────
    if benefit_cfg is None:
        return ExpenseResult(
            expense_id=expense.expense_id,
            submitted_amount=expense.amount,
            covered_amount=0.0,
            copay_amount=0.0,
            member_pays=expense.amount,
            decision="DENIED",
            reason=f"Benefit type '{expense.benefit_type}' is not covered under this policy.",
            remaining_annual_limit=0.0,
            remaining_visit_limit=0.0,
        )

    remaining_annual = state.annual_remaining[expense.benefit_type]

    def _denied(reason: str) -> ExpenseResult:
        return ExpenseResult(
            expense_id=expense.expense_id,
            submitted_amount=expense.amount,
            covered_amount=0.0,
            copay_amount=0.0,
            member_pays=expense.amount,
            decision="DENIED",
            reason=reason,
            remaining_annual_limit=_round2(remaining_annual),
            remaining_visit_limit=_round2(benefit_cfg.per_visit_limit),
        )

    # ── Rule 1: Policy date range ───────────────────────────────────────────
    if not (policy.start_date <= expense.date <= policy.end_date):
        return _denied("Expense date is outside the policy coverage period.")

    # ── Rule 2: Waiting period ──────────────────────────────────────────────
    days_elapsed = (expense.date - policy.start_date).days
    if days_elapsed < benefit_cfg.waiting_period_days:
        return _denied(
            f"Waiting period not satisfied. "
            f"Required: {benefit_cfg.waiting_period_days} days. "
            f"Elapsed: {days_elapsed} days since policy start."
        )

    # ── Rule 3: Exclusion ───────────────────────────────────────────────────
    for excluded in benefit_cfg.exclusions:
        if excluded.lower() == expense.sub_benefit.lower():
            return _denied(
                f"'{expense.sub_benefit}' is explicitly excluded under "
                f"{expense.benefit_type} benefits."
            )

    # ── Rule 4: Annual limit already exhausted ──────────────────────────────
    if remaining_annual <= 0:
        return _denied(
            f"Annual limit for {expense.benefit_type} has been fully exhausted "
            f"(limit: {benefit_cfg.annual_limit:,.2f} THB)."
        )

    # ── Rule 5: Per-visit limit (apply sub-benefit limit if defined) ────────
    sub_cfg = benefit_cfg.sub_benefits.get(expense.sub_benefit)
    visit_cap = benefit_cfg.per_visit_limit
    if sub_cfg is not None:
        visit_cap = min(visit_cap, sub_cfg.per_visit_limit)

    eligible = min(expense.amount, visit_cap)
    visit_limit_applied = eligible < expense.amount

    # ── Rule 6: Policy-level deductible ────────────────────────────────────
    deductible_applied = 0.0
    if state.deductible_remaining > 0:
        deductible_applied = min(eligible, state.deductible_remaining)
        state.deductible_remaining -= deductible_applied
        eligible -= deductible_applied

    # ── Rule 7: Apply annual limit cap (may give partial coverage) ──────────
    if eligible > remaining_annual:
        eligible = remaining_annual
        annual_limit_partial = True
    else:
        annual_limit_partial = False

    # ── Rule 8: Copay ───────────────────────────────────────────────────────
    copay_pct_amount = _round2(eligible * benefit_cfg.copay_percentage / 100)
    copay_fixed = benefit_cfg.copay_fixed
    copay_amount = _round2(min(copay_pct_amount + copay_fixed, eligible))
    covered_amount = _round2(eligible - copay_amount)

    # ── Update state ────────────────────────────────────────────────────────
    state.annual_remaining[expense.benefit_type] = _round2(
        remaining_annual - eligible
    )
    new_remaining_annual = state.annual_remaining[expense.benefit_type]

    # ── Build decision and reason ───────────────────────────────────────────
    member_pays = _round2(expense.amount - covered_amount)

    if covered_amount <= 0 and deductible_applied > 0:
        decision = "DENIED"
        reason_parts = [
            f"Full amount applied to annual deductible "
            f"({deductible_applied:,.2f} THB). No benefit payable until "
            f"deductible is met (remaining: {state.deductible_remaining:,.2f} THB)."
        ]
    elif covered_amount == expense.amount:
        decision = "COVERED"
        reason_parts = [f"Fully covered: {covered_amount:,.2f} THB."]
    else:
        decision = "PARTIALLY_COVERED"
        reason_parts = []
        if visit_limit_applied:
            reason_parts.append(
                f"Per-visit limit capped at {visit_cap:,.2f} THB "
                f"(submitted: {expense.amount:,.2f} THB)."
            )
        if deductible_applied > 0:
            reason_parts.append(
                f"Annual deductible applied: {deductible_applied:,.2f} THB."
            )
        if annual_limit_partial:
            reason_parts.append(
                f"Annual limit partially remaining: only {remaining_annual:,.2f} THB "
                f"available for coverage."
            )
        if copay_amount > 0:
            if benefit_cfg.copay_percentage > 0:
                reason_parts.append(
                    f"{benefit_cfg.copay_percentage:.0f}% copay applied: "
                    f"{copay_amount:,.2f} THB."
                )
            if copay_fixed > 0:
                reason_parts.append(f"Fixed copay: {copay_fixed:,.2f} THB.")
        reason_parts.append(
            f"Covered: {covered_amount:,.2f} THB. Member pays: {member_pays:,.2f} THB."
        )

    return ExpenseResult(
        expense_id=expense.expense_id,
        submitted_amount=expense.amount,
        covered_amount=covered_amount,
        copay_amount=copay_amount,
        member_pays=member_pays,
        decision=decision,
        reason=" ".join(reason_parts),
        remaining_annual_limit=_round2(new_remaining_annual),
        remaining_visit_limit=_round2(visit_cap),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def calculate_benefits(
    policy: Policy,
    expenses: list[Expense],
) -> CalculationSummary:
    """
    Process all expenses against a policy and return a CalculationSummary.

    Expenses are automatically sorted chronologically before processing so
    that limit consumption is applied in the correct order.
    """
    sorted_expenses = sorted(expenses, key=lambda e: e.date)
    state = _initial_state(policy)
    results: list[ExpenseResult] = []

    for expense in sorted_expenses:
        result = _process_single_expense(expense, policy, state)
        results.append(result)

    total_submitted = _round2(sum(r.submitted_amount for r in results))
    total_covered = _round2(sum(r.covered_amount for r in results))
    total_member_pays = _round2(sum(r.member_pays for r in results))

    return CalculationSummary(
        results=results,
        remaining_limits={k: _round2(v) for k, v in state.annual_remaining.items()},
        total_submitted=total_submitted,
        total_covered=total_covered,
        total_member_pays=total_member_pays,
    )


def result_to_dict(result: ExpenseResult) -> dict:
    """Convert an ExpenseResult to a JSON-serialisable dictionary."""
    return {
        "expense_id": result.expense_id,
        "submitted_amount": result.submitted_amount,
        "covered_amount": result.covered_amount,
        "copay_amount": result.copay_amount,
        "member_pays": result.member_pays,
        "decision": result.decision,
        "reason": result.reason,
        "remaining_annual_limit": result.remaining_annual_limit,
        "remaining_visit_limit": result.remaining_visit_limit,
    }


def summary_to_dict(summary: CalculationSummary) -> dict:
    """Convert a CalculationSummary to a JSON-serialisable dictionary."""
    return {
        "results": [result_to_dict(r) for r in summary.results],
        "remaining_limits": summary.remaining_limits,
        "total_submitted": summary.total_submitted,
        "total_covered": summary.total_covered,
        "total_member_pays": summary.total_member_pays,
    }
