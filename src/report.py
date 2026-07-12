"""Reads results/results.json and prints a human-readable report.

Usage:
    python3 src/report.py
"""

import json
import os

RESULTS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "results",
    "results.json",
)


def load_results(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def print_case_detail(result: dict) -> None:
    case_id = result.get("id", "<unknown>")
    expected = result.get("expected_verdict")
    actual = result.get("actual_verdict")
    match = result.get("match")
    error = result.get("error")

    print(f"--- {case_id} ---")
    print(f"  expected_verdict: {expected}")
    print(f"  actual_verdict:   {actual}")
    print(f"  match:            {'yes' if match else 'no'}")

    if error:
        print(f"  ERROR: {error}")
        print()
        return

    verdict_reasoning = result.get("verdict_reasoning")
    if verdict_reasoning:
        print(f"  verdict_reasoning: {verdict_reasoning}")

    claims = result.get("claims", [])
    flagged_claims = [
        c for c in claims if c.get("judgment") in ("contradicted", "unsupported")
    ]
    if flagged_claims:
        print(f"  flagged claims ({len(flagged_claims)}):")
        for c in flagged_claims:
            judgment = c.get("judgment", "<unknown>")
            claim_text = c.get("claim", "<unknown>")
            reasoning = c.get("reasoning", "")
            print(f"    - [{judgment}] {claim_text}")
            if reasoning:
                print(f"      reasoning: {reasoning}")
    else:
        print("  flagged claims: none")

    print()


def print_summary(results: list) -> None:
    total = len(results)
    errors = [r for r in results if r.get("error")]
    matched = [r for r in results if r.get("match")]
    mismatched = [r for r in results if not r.get("match") and not r.get("error")]

    print("=== Summary ===")
    print(f"Total cases:      {total}")
    print(f"Matched expected: {len(matched)}")
    print(f"Errors:           {len(errors)}")
    print(f"Mismatched:       {len(mismatched)}")

    if mismatched:
        print("\nMismatched cases:")
        for r in mismatched:
            print(
                f"  - {r.get('id')}: expected={r.get('expected_verdict')} "
                f"actual={r.get('actual_verdict')}"
            )

    if errors:
        print("\nCases with errors:")
        for r in errors:
            print(f"  - {r.get('id')}: {r.get('error')}")


def main() -> None:
    if not os.path.exists(RESULTS_PATH):
        print(f"No results found at {RESULTS_PATH}. Run src/run_eval.py first.")
        return

    results = load_results(RESULTS_PATH)

    for result in results:
        print_case_detail(result)

    print_summary(results)


if __name__ == "__main__":
    main()
