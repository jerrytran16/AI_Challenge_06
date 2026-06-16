"""
Unit tests for the Policy Benefits Calculator.
Covers: normal coverage, copay, per-visit limits, deductible, waiting period,
        exclusions, annual limit exhaustion, partial remaining limit,
        multiple expenses consuming the same limit, and edge cases.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from datetime import date

from src.calculator import calculate_benefits, load_expenses, load_policy
from src.models import BenefitConfig, Expense, Policy, SubBenefitConfig


# ---------------------------------------------------------------------------
# Fixtures — minimal policy and helper builders
# ---------------------------------------------------------------------------

def make_policy(
    deductible: float = 0.0,
    annual_limit: float = 100_000.0,
    per_visit_limit: float = 5_000.0,
    copay_percentage: float = 0.0,
    waiting_period_days: int = 0,
    exclusions: list[str] | None = None,
    sub_benefits: dict | None = None,
    start_date: date = date(2024, 1, 1),
    end_date: date = date(2024, 12, 31),
) -> Policy:
    benefit = BenefitConfig(
        annual_limit=annual_limit,
        per_visit_limit=per_visit_limit,
        copay_percentage=copay_percentage,
        waiting_period_days=waiting_period_days,
        exclusions=exclusions or [],
        sub_benefits={
            k: SubBenefitConfig(per_visit_limit=v)
            for k, v in (sub_benefits or {}).items()
        },
    )
    return Policy(
        policy_id="TEST-POL",
        member_id="TEST-MEM",
        start_date=start_date,
        end_date=end_date,
        deductible=deductible,
        benefits={"OUTPATIENT": benefit},
    )


def make_expense(
    amount: float,
    sub_benefit: str = "Doctor Visit",
    expense_date: date = date(2024, 3, 1),
    expense_id: str = "EXP-TEST",
    benefit_type: str = "OUTPATIENT",
) -> Expense:
    return Expense(
        expense_id=expense_id,
        date=expense_date,
        benefit_type=benefit_type,
        sub_benefit=sub_benefit,
        amount=amount,
        diagnosis="Test diagnosis",
        provider="Test Hospital",
    )


# ---------------------------------------------------------------------------
# Test 01 — Normal full coverage (no copay, no deductible)
# ---------------------------------------------------------------------------

def test_full_coverage_no_copay():
    policy = make_policy(annual_limit=10_000, per_visit_limit=5_000, copay_percentage=0)
    expense = make_expense(amount=2_000)
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "COVERED"
    assert result.covered_amount == 2_000.0
    assert result.copay_amount == 0.0
    assert result.member_pays == 0.0


# ---------------------------------------------------------------------------
# Test 02 — Copay percentage applied correctly
# ---------------------------------------------------------------------------

def test_copay_percentage():
    policy = make_policy(annual_limit=10_000, per_visit_limit=5_000, copay_percentage=20)
    expense = make_expense(amount=1_000)
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "PARTIALLY_COVERED"
    assert result.covered_amount == 800.0
    assert result.copay_amount == 200.0
    assert result.member_pays == 200.0


# ---------------------------------------------------------------------------
# Test 03 — Per-visit limit caps the expense
# ---------------------------------------------------------------------------

def test_per_visit_limit_caps_expense():
    policy = make_policy(annual_limit=10_000, per_visit_limit=1_500, copay_percentage=0)
    expense = make_expense(amount=3_000)
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "PARTIALLY_COVERED"
    assert result.covered_amount == 1_500.0
    assert result.member_pays == 1_500.0


# ---------------------------------------------------------------------------
# Test 04 — Sub-benefit limit overrides parent per-visit limit
# ---------------------------------------------------------------------------

def test_sub_benefit_limit_overrides_parent():
    policy = make_policy(
        annual_limit=10_000,
        per_visit_limit=3_000,
        copay_percentage=0,
        sub_benefits={"Doctor Visit": 1_000},
    )
    expense = make_expense(amount=2_500, sub_benefit="Doctor Visit")
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "PARTIALLY_COVERED"
    assert result.covered_amount == 1_000.0
    assert result.remaining_visit_limit == 1_000.0


# ---------------------------------------------------------------------------
# Test 05 — Waiting period denies the claim
# ---------------------------------------------------------------------------

def test_waiting_period_denial():
    policy = make_policy(waiting_period_days=30)
    expense = make_expense(amount=1_000, expense_date=date(2024, 1, 10))  # day 9 < 30
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "DENIED"
    assert "waiting period" in result.reason.lower()
    assert result.covered_amount == 0.0


# ---------------------------------------------------------------------------
# Test 06 — Expense on exact last day of waiting period is covered
# ---------------------------------------------------------------------------

def test_expense_on_exactly_waiting_period_boundary():
    policy = make_policy(waiting_period_days=30)
    # Day 30 = exactly at boundary: (2024-01-31 - 2024-01-01).days = 30 >= 30
    expense = make_expense(expense_date=date(2024, 1, 31), amount=500)
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "COVERED"
    assert result.covered_amount == 500.0


# ---------------------------------------------------------------------------
# Test 07 — Exclusion denies the claim
# ---------------------------------------------------------------------------

def test_exclusion_denial():
    policy = make_policy(exclusions=["Cosmetic Surgery"])
    expense = make_expense(amount=5_000, sub_benefit="Cosmetic Surgery")
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "DENIED"
    assert "excluded" in result.reason.lower()
    assert result.covered_amount == 0.0


# ---------------------------------------------------------------------------
# Test 08 — Annual limit exhausted denies subsequent claim
# ---------------------------------------------------------------------------

def test_annual_limit_exhaustion():
    # annual_limit == first claim amount so nothing remains for the second
    policy = make_policy(annual_limit=2_000, per_visit_limit=2_000, copay_percentage=0)
    expenses = [
        make_expense(amount=2_000, expense_id="EXP-A", expense_date=date(2024, 2, 1)),
        make_expense(amount=2_000, expense_id="EXP-B", expense_date=date(2024, 3, 1)),
    ]
    summary = calculate_benefits(policy, expenses)

    first = next(r for r in summary.results if r.expense_id == "EXP-A")
    second = next(r for r in summary.results if r.expense_id == "EXP-B")

    assert first.decision == "COVERED"
    assert first.covered_amount == 2_000.0

    assert second.decision == "DENIED"
    assert "exhausted" in second.reason.lower()
    assert second.covered_amount == 0.0


# ---------------------------------------------------------------------------
# Test 09 — Partial remaining annual limit partially covers large expense
# ---------------------------------------------------------------------------

def test_partial_remaining_annual_limit():
    policy = make_policy(annual_limit=2_500, per_visit_limit=5_000, copay_percentage=0)
    expenses = [
        make_expense(amount=2_000, expense_id="EXP-A", expense_date=date(2024, 2, 1)),
        make_expense(amount=2_000, expense_id="EXP-B", expense_date=date(2024, 3, 1)),
    ]
    summary = calculate_benefits(policy, expenses)

    second = next(r for r in summary.results if r.expense_id == "EXP-B")
    assert second.decision == "PARTIALLY_COVERED"
    assert second.covered_amount == 500.0
    assert second.remaining_annual_limit == 0.0


# ---------------------------------------------------------------------------
# Test 10 — Deductible fully absorbs one claim and partially absorbs next
# ---------------------------------------------------------------------------

def test_deductible_full_then_partial_absorption():
    policy = make_policy(deductible=1_500, annual_limit=10_000, copay_percentage=0)

    # First expense fully absorbed by deductible
    expense1 = make_expense(amount=1_000, expense_id="EXP-A", expense_date=date(2024, 2, 1))
    # Second expense partially absorbed (500 remaining deductible)
    expense2 = make_expense(amount=2_000, expense_id="EXP-B", expense_date=date(2024, 3, 1))

    summary = calculate_benefits(policy, [expense1, expense2])
    r1 = next(r for r in summary.results if r.expense_id == "EXP-A")
    r2 = next(r for r in summary.results if r.expense_id == "EXP-B")

    assert r1.decision == "DENIED"
    assert r1.covered_amount == 0.0
    assert r1.member_pays == 1_000.0

    # 500 deductible remaining consumed; 1500 eligible after deductible; covered 1500
    # member still pays the 500 deductible portion → PARTIALLY_COVERED
    assert r2.decision == "PARTIALLY_COVERED"
    assert r2.covered_amount == 1_500.0
    assert r2.member_pays == 500.0


# ---------------------------------------------------------------------------
# Test 11 — Multiple expenses deplete shared annual limit
# ---------------------------------------------------------------------------

def test_multiple_expenses_consume_same_limit():
    policy = make_policy(annual_limit=5_000, per_visit_limit=5_000, copay_percentage=0)
    expenses = [
        make_expense(amount=1_500, expense_id=f"EXP-{i:02d}",
                     expense_date=date(2024, i + 1, 1))
        for i in range(1, 5)  # 4 claims of 1500 each
    ]
    summary = calculate_benefits(policy, expenses)

    covered = [r for r in summary.results if r.decision in ("COVERED", "PARTIALLY_COVERED")]
    denied = [r for r in summary.results if r.decision == "DENIED"]

    total_covered = sum(r.covered_amount for r in covered)
    assert total_covered <= 5_000.0
    assert summary.remaining_limits["OUTPATIENT"] >= 0.0
    # Third or fourth expense should be denied or partially covered
    assert len(denied) > 0 or any(r.decision == "PARTIALLY_COVERED" for r in summary.results)


# ---------------------------------------------------------------------------
# Test 12 — Copay + per-visit limit combined
# ---------------------------------------------------------------------------

def test_copay_and_per_visit_limit_combined():
    policy = make_policy(annual_limit=10_000, per_visit_limit=2_000, copay_percentage=25)
    expense = make_expense(amount=3_000)
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    # Eligible = min(3000, 2000) = 2000; copay = 25% of 2000 = 500; covered = 1500
    assert result.decision == "PARTIALLY_COVERED"
    assert result.covered_amount == 1_500.0
    assert result.copay_amount == 500.0
    assert result.member_pays == 1_500.0  # 1000 excess + 500 copay


# ---------------------------------------------------------------------------
# Test 13 — Unknown benefit type is denied
# ---------------------------------------------------------------------------

def test_unknown_benefit_type_denied():
    policy = make_policy()
    expense = make_expense(amount=1_000, benefit_type="UNKNOWN_TYPE")
    summary = calculate_benefits(policy, [expense])
    result = summary.results[0]

    assert result.decision == "DENIED"
    assert "not covered" in result.reason.lower()


# ---------------------------------------------------------------------------
# Test 14 — Expenses are processed in chronological order regardless of JSON order
# ---------------------------------------------------------------------------

def test_chronological_processing_order():
    policy = make_policy(annual_limit=3_000, per_visit_limit=5_000, copay_percentage=0)
    # Intentionally out of order in list — later date first
    expenses = [
        make_expense(amount=2_000, expense_id="EXP-LATER",  expense_date=date(2024, 6, 1)),
        make_expense(amount=2_000, expense_id="EXP-EARLIER", expense_date=date(2024, 2, 1)),
    ]
    summary = calculate_benefits(policy, expenses)

    earlier = next(r for r in summary.results if r.expense_id == "EXP-EARLIER")
    later = next(r for r in summary.results if r.expense_id == "EXP-LATER")

    # Earlier claim should consume the limit; later should be denied/partial
    assert earlier.decision == "COVERED"
    assert later.decision in ("DENIED", "PARTIALLY_COVERED")


# ---------------------------------------------------------------------------
# Test 15 — Summary totals are consistent with individual results
# ---------------------------------------------------------------------------

def test_summary_totals_match_individual_results():
    policy = make_policy(annual_limit=10_000, per_visit_limit=5_000, copay_percentage=10)
    expenses = [
        make_expense(amount=1_000, expense_id="EXP-A", expense_date=date(2024, 2, 1)),
        make_expense(amount=2_000, expense_id="EXP-B", expense_date=date(2024, 3, 1)),
    ]
    summary = calculate_benefits(policy, expenses)

    assert summary.total_submitted == sum(r.submitted_amount for r in summary.results)
    assert summary.total_covered == sum(r.covered_amount for r in summary.results)
    assert summary.total_member_pays == sum(r.member_pays for r in summary.results)


# ---------------------------------------------------------------------------
# Test 16 — Full data pipeline: load from dict and run calculation
# ---------------------------------------------------------------------------

def test_load_policy_and_expenses_from_dict():
    policy_data = {
        "policy_id": "POL-DICT",
        "member_id": "MEM-DICT",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "deductible": 0,
        "benefits": {
            "OUTPATIENT": {
                "annual_limit": 10000,
                "per_visit_limit": 3000,
                "copay_percentage": 20,
                "waiting_period_days": 0,
                "exclusions": [],
                "sub_benefits": {},
            }
        },
    }
    expenses_data = [
        {
            "expense_id": "EXP-D01",
            "date": "2024-05-01",
            "benefit_type": "OUTPATIENT",
            "sub_benefit": "Doctor Visit",
            "amount": 2000,
            "diagnosis": "Flu",
            "provider": "Clinic A",
        }
    ]
    policy = load_policy(policy_data)
    expenses = load_expenses(expenses_data)
    summary = calculate_benefits(policy, expenses)

    result = summary.results[0]
    assert result.decision == "PARTIALLY_COVERED"
    assert result.covered_amount == 1600.0
    assert result.copay_amount == 400.0
