"""Runs the groundedness eval over every case in cases/ and writes
results/results.json.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python3 src/run_eval.py
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scorer import GroundednessScorerError, score_case

CASES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cases")
RESULTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
RESULTS_PATH = os.path.join(RESULTS_DIR, "results.json")

SLEEP_BETWEEN_CALLS_SECONDS = 1.5


def load_cases(cases_dir: str) -> list:
    case_paths = sorted(glob.glob(os.path.join(cases_dir, "*.json")))
    cases = []
    for path in case_paths:
        with open(path, "r", encoding="utf-8") as f:
            cases.append(json.load(f))
    return cases


def main() -> None:
    cases = load_cases(CASES_DIR)
    print(f"Loaded {len(cases)} case(s) from {CASES_DIR}\n")

    results = []
    for i, case in enumerate(cases):
        case_id = case.get("id", "<unknown>")
        expected = case.get("expected_verdict", "<unknown>")

        try:
            result = score_case(case)
            actual = result["actual_verdict"]
            status = "MATCH" if result["match"] else "MISMATCH"
            print(f"[{case_id}] expected={expected} actual={actual} -> {status}")
            results.append(result)
        except GroundednessScorerError as exc:
            print(f"[{case_id}] expected={expected} actual=ERROR -> {exc}")
            results.append({
                "id": case_id,
                "question": case.get("question"),
                "expected_verdict": expected,
                "actual_verdict": None,
                "match": False,
                "claims": [],
                "verdict_reasoning": None,
                "label_reasoning_mismatches": [],
                "error": str(exc),
            })
        except Exception as exc:  # noqa: BLE001 - record any unexpected error, keep going
            print(f"[{case_id}] expected={expected} actual=ERROR -> unexpected error: {exc}")
            results.append({
                "id": case_id,
                "question": case.get("question"),
                "expected_verdict": expected,
                "actual_verdict": None,
                "match": False,
                "claims": [],
                "verdict_reasoning": None,
                "label_reasoning_mismatches": [],
                "error": f"unexpected error: {exc}",
            })

        if i < len(cases) - 1:
            time.sleep(SLEEP_BETWEEN_CALLS_SECONDS)

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nWrote {len(results)} result(s) to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
