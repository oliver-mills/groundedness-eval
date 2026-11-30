"""Runs the groundedness eval over every case in cases/ and writes
results/results.json.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python3 src/run_eval.py
    python3 src/run_eval.py --repeats 3   # score each case 3x to check verdict stability
    python3 src/run_eval.py --paraphrases # also score the reworded answers in each case
"""

import argparse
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


def expand_paraphrases(cases: list) -> list:
    """For each case with a "paraphrases" list, add an extra case per
    paraphrase with the answer swapped out. Same tool results, same expected
    verdict - the wording changed but the meaning didn't, so the verdict
    shouldn't either.

    The new cases get ids like case_17_p1 and a paraphrase_of field so the
    report can group them back together.
    """
    expanded = []
    for case in cases:
        expanded.append(case)
        for i, text in enumerate(case.get("paraphrases", []), start=1):
            variant = dict(case)
            variant["id"] = f"{case.get('id')}_p{i}"
            variant["answer"] = text
            variant["paraphrase_of"] = case.get("id")
            variant.pop("paraphrases", None)
            expanded.append(variant)
    return expanded


def _score_one_run(case: dict) -> dict:
    """Score a case once and normalize the outcome (success or error) into
    a single run record: actual_verdict, match, claims, verdict_reasoning,
    label_reasoning_mismatches, rollup_verdict, rollup_disagrees,
    judge_verdict, judge_match, numeric_overrides, error.
    """
    try:
        result = score_case(case)
        return {
            "actual_verdict": result["actual_verdict"],
            "match": result["match"],
            "claims": result["claims"],
            "verdict_reasoning": result["verdict_reasoning"],
            "label_reasoning_mismatches": result["label_reasoning_mismatches"],
            "rollup_verdict": result["rollup_verdict"],
            "rollup_disagrees": result["rollup_disagrees"],
            "judge_verdict": result["judge_verdict"],
            "judge_match": result["judge_match"],
            "numeric_overrides": result["numeric_overrides"],
            "error": None,
        }
    except GroundednessScorerError as exc:
        return {
            "actual_verdict": None,
            "match": False,
            "claims": [],
            "verdict_reasoning": None,
            "label_reasoning_mismatches": [],
            "rollup_verdict": None,
            "rollup_disagrees": False,
            "judge_verdict": None,
            "judge_match": False,
            "numeric_overrides": [],
            "error": str(exc),
        }
    except Exception as exc:  # noqa: BLE001 - record any unexpected error, keep going
        return {
            "actual_verdict": None,
            "match": False,
            "claims": [],
            "verdict_reasoning": None,
            "label_reasoning_mismatches": [],
            "rollup_verdict": None,
            "rollup_disagrees": False,
            "judge_verdict": None,
            "judge_match": False,
            "numeric_overrides": [],
            "error": f"unexpected error: {exc}",
        }


def summarize_runs(runs: list) -> dict:
    """Roll a case's repeated runs up into stability stats.

    A case is "stable" if every run landed on the same verdict (errors
    count as their own distinct outcome, so a case that errors on one run
    and succeeds on another is also unstable).
    """
    verdict_counts: dict = {}
    for run in runs:
        key = run["actual_verdict"] if run["actual_verdict"] is not None else "ERROR"
        verdict_counts[key] = verdict_counts.get(key, 0) + 1

    match_count = sum(1 for run in runs if run["match"])
    judge_match_count = sum(1 for run in runs if run.get("judge_match"))
    run_count = len(runs)

    return {
        "run_count": run_count,
        "match_count": match_count,
        "match_rate": match_count / run_count if run_count else 0.0,
        "judge_match_count": judge_match_count,
        "verdict_counts": verdict_counts,
        "stable": len(verdict_counts) <= 1,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the groundedness eval over every case.")
    parser.add_argument(
        "--repeats", "-n", type=int, default=1,
        help="how many times to score each case, to check verdict stability (default: 1)",
    )
    parser.add_argument(
        "--paraphrases", action="store_true",
        help="also score each case's hand-written paraphrases of the answer",
    )
    args = parser.parse_args()
    repeats = max(1, args.repeats)

    cases = load_cases(CASES_DIR)
    if args.paraphrases:
        cases = expand_paraphrases(cases)
    print(f"Loaded {len(cases)} case(s) from {CASES_DIR}, {repeats} repeat(s) each\n")

    total_calls = len(cases) * repeats
    calls_made = 0

    results = []
    for case in cases:
        case_id = case.get("id", "<unknown>")
        expected = case.get("expected_verdict", "<unknown>")

        runs = []
        for _ in range(repeats):
            runs.append(_score_one_run(case))
            calls_made += 1
            if calls_made < total_calls:
                time.sleep(SLEEP_BETWEEN_CALLS_SECONDS)

        summary = summarize_runs(runs)
        stability = "stable" if summary["stable"] else f"UNSTABLE {summary['verdict_counts']}"
        print(
            f"[{case_id}] expected={expected} match_rate={summary['match_count']}/{summary['run_count']} "
            f"-> {stability}"
        )

        results.append({
            "id": case_id,
            "question": case.get("question"),
            "expected_verdict": expected,
            "paraphrase_of": case.get("paraphrase_of"),
            "runs": runs,
            **summary,
        })

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nWrote {len(results)} case result(s) to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
