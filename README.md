# AI Challenge 06 — Policy Benefits Calculator

A reusable Python module that calculates insurance coverage for medical expenses
based on a policy definition. Given a policy (JSON) and a list of expenses, it
returns the covered amount, copay, and a human-readable explanation for every claim.

---

## Features

| Rule | Description |
|------|-------------|
| Waiting period | Claims submitted before the required waiting days are denied |
| Exclusions | Named sub-benefits explicitly excluded from coverage |
| Annual limit | Cumulative cap per benefit type; exhausted limit denies further claims |
| Per-visit / sub-benefit limit | Per-claim cap; sub-benefit limit overrides parent when lower |
| Policy-level deductible | Member pays first N THB before insurance benefits apply |
| Copay (percentage + fixed) | Member co-pays a share of every eligible claim |
| Partial remaining limit | When the remaining annual limit is less than the eligible amount, only the remainder is covered |
| Chronological processing | Expenses are always sorted by date before processing; earlier claims consume limits first |

---

## Project Structure

```
AI_Challenge_06/
├── src/
│   ├── __init__.py        # Public API exports
│   ├── calculator.py      # Core reusable calculation engine
│   └── models.py          # Data classes (Policy, Expense, ExpenseResult, …)
├── data/
│   ├── policy.json        # Policy definition
│   └── expenses.json      # 20 sample medical expenses
├── results/
│   └── output.json        # Generated output (created on first run)
├── tests/
│   └── test_calculator.py # 16 unit tests
├── main.py                # CLI entry point
├── requirements.txt
└── README.md
```

---

## Quick Start

### 1. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 2. Run the calculator

```bash
python main.py
```

Save results to a JSON file:

```bash
python main.py --output results/output.json
```

Use custom policy / expense files:

```bash
python main.py --policy path/to/policy.json --expenses path/to/expenses.json
```

### 3. Run tests

```bash
python -m pytest tests/ -v
```

---

## Using the Module Programmatically

```python
from src.calculator import calculate_benefits, load_policy, load_expenses, summary_to_dict
import json

policy = load_policy(json.load(open("data/policy.json")))
expenses = load_expenses(json.load(open("data/expenses.json")))

summary = calculate_benefits(policy, expenses)

for result in summary.results:
    print(f"{result.expense_id}: {result.decision} — covered {result.covered_amount:.2f} THB")
    print(f"  {result.reason}")

print(f"\nRemaining limits: {summary.remaining_limits}")
```

---

## Policy JSON Format

```json
{
  "policy_id": "POL-2024-001",
  "member_id": "MEM-001",
  "start_date": "2024-01-01",
  "end_date": "2024-12-31",
  "deductible": 2000,
  "benefits": {
    "OUTPATIENT": {
      "annual_limit": 15000,
      "per_visit_limit": 3000,
      "copay_percentage": 20,
      "copay_fixed": 0,
      "waiting_period_days": 30,
      "exclusions": ["Cosmetic Surgery"],
      "sub_benefits": {
        "Doctor Visit": { "per_visit_limit": 1500 }
      }
    }
  }
}
```

---

## Output Format (per expense)

```json
{
  "expense_id": "EXP-006",
  "submitted_amount": 4000.0,
  "covered_amount": 2400.0,
  "copay_amount": 600.0,
  "member_pays": 1600.0,
  "decision": "PARTIALLY_COVERED",
  "reason": "Per-visit limit capped at 3,000.00 THB (submitted: 4,000.00 THB). 20% copay applied: 600.00 THB. Covered: 2,400.00 THB. Member pays: 1,600.00 THB.",
  "remaining_annual_limit": 11500.0,
  "remaining_visit_limit": 3000.0
}
```

---

## 20 Sample Expenses — Scenario Coverage

| # | Scenario | Decision |
|---|----------|----------|
| EXP-001 | OUTPATIENT within 30-day waiting period | DENIED |
| EXP-002 | Claim fully absorbed by deductible | DENIED |
| EXP-003 | Deductible partially consumed + 20% copay | PARTIALLY_COVERED |
| EXP-004 | Excluded sub-benefit (Cosmetic Surgery) | DENIED |
| EXP-005 | VISION — no copay, no waiting, within limits | COVERED |
| EXP-006 | Amount exceeds per-visit limit + 20% copay | PARTIALLY_COVERED |
| EXP-007 | INPATIENT within 90-day waiting period | DENIED |
| EXP-008 | DENTAL within 180-day waiting period | DENIED |
| EXP-009 | Normal OUTPATIENT lab test with 20% copay | PARTIALLY_COVERED |
| EXP-010 | INPATIENT after waiting period — 10% copay | PARTIALLY_COVERED |
| EXP-011 | OUTPATIENT follow-up — 20% copay | PARTIALLY_COVERED |
| EXP-012 | VISION exceeds per-visit limit | PARTIALLY_COVERED |
| EXP-013 | OUTPATIENT — draining annual limit | PARTIALLY_COVERED |
| EXP-014 | DENTAL Orthodontics (excluded, past waiting period) | DENIED |
| EXP-015 | OUTPATIENT — draining annual limit | PARTIALLY_COVERED |
| EXP-016 | MATERNITY within 270-day waiting period | DENIED |
| EXP-017 | OUTPATIENT specialist — draining annual limit | PARTIALLY_COVERED |
| EXP-018 | OUTPATIENT — remaining limit less than eligible | PARTIALLY_COVERED |
| EXP-019 | OUTPATIENT — annual limit fully exhausted | DENIED |
| EXP-020 | DENTAL after waiting period — fully covered | COVERED |

---

## Unit Tests (16 tests)

| Test | Coverage |
|------|----------|
| `test_full_coverage_no_copay` | Normal full coverage |
| `test_copay_percentage` | 20% copay calculation |
| `test_per_visit_limit_caps_expense` | Per-visit cap |
| `test_sub_benefit_limit_overrides_parent` | Sub-benefit limit |
| `test_waiting_period_denial` | Waiting period denial |
| `test_expense_on_exactly_waiting_period_boundary` | Boundary: exactly meets waiting period |
| `test_exclusion_denial` | Exclusion denial |
| `test_annual_limit_exhaustion` | Annual limit exhausted → DENIED |
| `test_partial_remaining_annual_limit` | Partial remaining limit |
| `test_deductible_full_then_partial_absorption` | Deductible full then partial |
| `test_multiple_expenses_consume_same_limit` | Multiple claims drain shared limit |
| `test_copay_and_per_visit_limit_combined` | Copay + per-visit limit together |
| `test_unknown_benefit_type_denied` | Unknown benefit type |
| `test_chronological_processing_order` | Chronological sorting enforced |
| `test_summary_totals_match_individual_results` | Summary consistency |
| `test_load_policy_and_expenses_from_dict` | End-to-end from dict input |

---

## Calculation Rule Order

For each expense the engine applies rules in this sequence:

1. **Policy date range** — must fall within `start_date` to `end_date`
2. **Waiting period** — days elapsed since `start_date` must be >= `waiting_period_days`
3. **Exclusion** — sub-benefit must not appear in `exclusions` list
4. **Annual limit** — if remaining limit is 0, claim is denied immediately
5. **Per-visit / sub-benefit limit** — eligible amount = min(submitted, visit_cap)
6. **Deductible** — any remaining deductible is consumed first (reduces eligible amount)
7. **Annual limit cap** — eligible is further capped at remaining annual limit
8. **Copay** — copay percentage and/or fixed amount applied to eligible amount
9. **State update** — annual limit and deductible state updated for subsequent claims
