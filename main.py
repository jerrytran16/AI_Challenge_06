"""
CLI entry point for the Policy Benefits Calculator.

Usage:
    python main.py
    python main.py --policy data/policy.json --expenses data/expenses.json
    python main.py --output results/output.json
"""
import argparse
import json
import os
import sys

# Allow running from project root without installing the package
sys.path.insert(0, os.path.dirname(__file__))

from src.calculator import (
    calculate_benefits,
    load_expenses_from_file,
    load_policy_from_file,
    result_to_dict,
    summary_to_dict,
)

_DECISION_COLOUR = {
    "COVERED": "\033[92m",          # green
    "PARTIALLY_COVERED": "\033[93m",  # yellow
    "DENIED": "\033[91m",           # red
}
_RESET = "\033[0m"


def _colour(text: str, decision: str) -> str:
    code = _DECISION_COLOUR.get(decision, "")
    return f"{code}{text}{_RESET}" if code else text


def print_results(summary) -> None:
    sep = "=" * 80
    print(f"\n{sep}")
    print("  POLICY BENEFITS CALCULATOR - RESULTS")
    print(sep)

    for r in summary.results:
        print(f"\n{'-' * 80}")
        print(f"  {r.expense_id}   {_colour(r.decision, r.decision)}")
        print(f"{'-' * 80}")
        print(f"  Submitted:   {r.submitted_amount:>10,.2f} THB")
        print(f"  Covered:     {r.covered_amount:>10,.2f} THB")
        print(f"  Copay:       {r.copay_amount:>10,.2f} THB")
        print(f"  Member pays: {r.member_pays:>10,.2f} THB")
        print(f"  Reason:      {r.reason}")
        print(f"  Annual limit remaining: {r.remaining_annual_limit:,.2f} THB")

    print(f"\n{sep}")
    print("  SUMMARY")
    print(sep)
    print(f"  Total submitted:   {summary.total_submitted:>12,.2f} THB")
    print(f"  Total covered:     {summary.total_covered:>12,.2f} THB")
    print(f"  Total member pays: {summary.total_member_pays:>12,.2f} THB")

    print(f"\n  Remaining benefit limits:")
    for benefit, remaining in summary.remaining_limits.items():
        print(f"    {benefit:<15} {remaining:>10,.2f} THB")
    print(f"{sep}\n")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Policy Benefits Calculator")
    parser.add_argument(
        "--policy",
        default=os.path.join(os.path.dirname(__file__), "data", "policy.json"),
        help="Path to policy JSON file",
    )
    parser.add_argument(
        "--expenses",
        default=os.path.join(os.path.dirname(__file__), "data", "expenses.json"),
        help="Path to expenses JSON file",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path to save results as JSON",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress console output (useful when --output is set)",
    )
    args = parser.parse_args(argv)

    policy = load_policy_from_file(args.policy)
    expenses = load_expenses_from_file(args.expenses)
    summary = calculate_benefits(policy, expenses)

    if not args.quiet:
        print_results(summary)

    if args.output:
        os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(summary_to_dict(summary), f, indent=2, ensure_ascii=False)
        print(f"Results saved to: {args.output}")


if __name__ == "__main__":
    main()
