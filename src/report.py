"""Reads results/results.json and prints a human-readable report.

Usage:
    python3 src/report.py
    python3 src/report.py --html               # also write results/report.html
    python3 src/report.py --html out/report.html
"""

import argparse
import html as html_lib
import json
import os
from datetime import datetime

RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results"
)
RESULTS_PATH = os.path.join(RESULTS_DIR, "results.json")
DEFAULT_HTML_PATH = os.path.join(RESULTS_DIR, "report.html")


def load_results(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def print_case_detail(result: dict) -> None:
    case_id = result.get("id", "<unknown>")
    expected = result.get("expected_verdict")
    runs = result.get("runs", [])
    run_count = result.get("run_count", len(runs))
    match_count = result.get("match_count", sum(1 for r in runs if r.get("match")))
    stable = result.get("stable", True)
    verdict_counts = result.get("verdict_counts", {})

    print(f"--- {case_id} ---")
    print(f"  expected_verdict: {expected}")
    print(
        f"  runs: {run_count}   matched: {match_count}/{run_count}   "
        f"{'stable' if stable else 'UNSTABLE ' + str(verdict_counts)}"
    )

    for i, run in enumerate(runs, start=1):
        label = f"run {i}/{run_count}" if run_count > 1 else "run"
        error = run.get("error")
        if error:
            print(f"  [{label}] ERROR: {error}")
            continue

        actual = run.get("actual_verdict")
        status = "MATCH" if run.get("match") else "MISMATCH"
        print(f"  [{label}] actual={actual} -> {status}")

        reasoning = run.get("verdict_reasoning")
        if reasoning:
            print(f"      verdict_reasoning: {reasoning}")

        claims = run.get("claims", [])
        flagged_claims = [
            c for c in claims if c.get("judgment") in ("contradicted", "unsupported")
        ]
        for c in flagged_claims:
            print(f"      - [{c.get('judgment', '<unknown>')}] {c.get('claim', '<unknown>')}")
            if c.get("reasoning"):
                print(f"        reasoning: {c.get('reasoning')}")

        for m in run.get("label_reasoning_mismatches", []):
            print(f"      ! label/reasoning mismatch: [{m.get('judgment')}] {m.get('claim')}")

        for o in run.get("numeric_overrides", []):
            print(f"      ~ numeric check: {o.get('from')} -> {o.get('to')}: {o.get('claim')}")
            print(f"        ({o.get('reason')})")
        if run.get("judge_verdict") and run.get("judge_verdict") != actual:
            print(f"      (judge on its own said {run.get('judge_verdict')})")

        if run.get("rollup_disagrees"):
            print(
                f"      ! rollup disagrees: judge said {run.get('judge_verdict', actual)}, "
                f"claim labels give {run.get('rollup_verdict')}"
            )

    print()


def print_summary(results: list) -> None:
    total_cases = len(results)
    total_runs = sum(r.get("run_count", len(r.get("runs", []))) for r in results)
    total_matches = sum(r.get("match_count", 0) for r in results)
    overall_match_rate = (total_matches / total_runs) if total_runs else 0.0

    fully_matching = [r for r in results if r.get("match_rate", 0) == 1.0]
    not_fully_matching = [r for r in results if r.get("match_rate", 0) < 1.0]
    unstable = [r for r in results if not r.get("stable", True)]
    error_cases = [r for r in results if any(run.get("error") for run in r.get("runs", []))]
    label_issue_cases = [
        r for r in results if any(run.get("label_reasoning_mismatches") for run in r.get("runs", []))
    ]
    rollup_cases = [
        r for r in results if any(run.get("rollup_disagrees") for run in r.get("runs", []))
    ]
    override_cases = [
        r for r in results if any(run.get("numeric_overrides") for run in r.get("runs", []))
    ]
    judge_matches = sum(r.get("judge_match_count", r.get("match_count", 0)) for r in results)

    print("=== Summary ===")
    print(f"Total cases:                {total_cases}")
    print(f"Total runs:                 {total_runs}")
    print(f"Overall match rate:         {total_matches}/{total_runs} ({overall_match_rate:.0%})")
    if total_runs:
        print(f"  judge alone (no numeric):  {judge_matches}/{total_runs} ({judge_matches / total_runs:.0%})")
    print(f"Cases matching every run:   {len(fully_matching)}/{total_cases}")
    print(f"Unstable cases:             {len(unstable)}")
    print(f"Cases with errors:          {len(error_cases)}")
    print(f"Label/reasoning mismatches: {len(label_issue_cases)}")
    print(f"Rollup disagreements:       {len(rollup_cases)}")
    print(f"Numeric check overrides:    {len(override_cases)}")

    if unstable:
        print("\nUnstable cases (verdict changed across runs):")
        for r in unstable:
            print(f"  - {r.get('id')}: {r.get('verdict_counts')}")

    if not_fully_matching:
        print("\nCases with at least one non-matching run:")
        for r in not_fully_matching:
            print(
                f"  - {r.get('id')}: expected={r.get('expected_verdict')} "
                f"match_rate={r.get('match_count')}/{r.get('run_count')} "
                f"verdicts={r.get('verdict_counts')}"
            )

    if label_issue_cases:
        print("\nCases with label/reasoning mismatches:")
        for r in label_issue_cases:
            count = sum(len(run.get("label_reasoning_mismatches", [])) for run in r.get("runs", []))
            print(f"  - {r.get('id')}: {count} instance(s) across {r.get('run_count')} run(s)")

    if override_cases:
        print("\nCases where the numeric check flipped a claim:")
        for r in override_cases:
            n = sum(len(run.get("numeric_overrides", [])) for run in r.get("runs", []))
            print(f"  - {r.get('id')}: {n} override(s) across {r.get('run_count')} run(s)")

    if rollup_cases:
        print("\nCases where the judge's verdict doesn't follow from its own claim labels:")
        for r in rollup_cases:
            for i, run in enumerate(r.get("runs", []), start=1):
                if run.get("rollup_disagrees"):
                    print(
                        f"  - {r.get('id')} run {i}: judge={run.get('actual_verdict')} "
                        f"labels={run.get('rollup_verdict')}"
                    )

    if error_cases:
        print("\nCases with errors:")
        for r in error_cases:
            for i, run in enumerate(r.get("runs", []), start=1):
                if run.get("error"):
                    print(f"  - {r.get('id')} run {i}: {run.get('error')}")


def _main_verdict(result: dict):
    """Most common verdict across a case's runs."""
    counts = result.get("verdict_counts") or {}
    if not counts:
        return None
    return max(counts, key=counts.get)


def paraphrase_groups(results: list) -> list:
    """Group each original case with its paraphrases.

    Returns a list of (case_id, [(id, verdict), ...], consistent) for every
    case that had paraphrases scored. consistent means every version of the
    answer got the same verdict.
    """
    by_id = {r.get("id"): r for r in results}
    groups = {}
    for r in results:
        base = r.get("paraphrase_of")
        if base:
            groups.setdefault(base, []).append(r)

    out = []
    for base, variants in groups.items():
        rows = []
        if base in by_id:
            rows.append((base, _main_verdict(by_id[base])))
        rows += [(v.get("id"), _main_verdict(v)) for v in variants]
        verdicts = set(v for _, v in rows)
        out.append((base, rows, len(verdicts) == 1))
    return out


def print_paraphrase_summary(results: list) -> None:
    groups = paraphrase_groups(results)
    if not groups:
        return
    consistent = sum(1 for _, _, ok in groups if ok)
    print(f"\n=== Paraphrase check ===")
    print(f"Cases where every rewording got the same verdict: {consistent}/{len(groups)}")
    for base, rows, ok in groups:
        if not ok:
            print(f"  - {base} changed with wording: " + ", ".join(f"{i}={v}" for i, v in rows))


VERDICT_STATUS = {
    "fully_grounded": ("good", "✓"),
    "partially_grounded": ("warning", "!"),
    "ungrounded": ("critical", "✕"),
}


def _esc(value) -> str:
    return html_lib.escape(str(value if value is not None else ""))


def _status_badge(label: str, status: str, icon: str) -> str:
    return (
        f'<span class="badge badge--{status}">'
        f'<span class="dot dot--{status}">{icon}</span>{_esc(label)}</span>'
    )


def _verdict_badge(verdict: str | None) -> str:
    if not verdict:
        return _status_badge("ERROR", "critical", "?")
    status, icon = VERDICT_STATUS.get(verdict, ("critical", "?"))
    return _status_badge(verdict, status, icon)


def _verdict_count_badge(verdict: str, count: int) -> str:
    label = f"{verdict} ×{count}"
    if verdict == "ERROR":
        return _status_badge(label, "critical", "?")
    status, icon = VERDICT_STATUS.get(verdict, ("critical", "?"))
    return _status_badge(label, status, icon)


def _claims_html(claims: list) -> str:
    flagged = [c for c in claims if c.get("judgment") in ("contradicted", "unsupported")]
    if not flagged:
        return '<p class="muted">No flagged claims.</p>'

    items = []
    for c in flagged:
        judgment = c.get("judgment", "unknown")
        status = "critical" if judgment == "contradicted" else "warning"
        icon = "✕" if judgment == "contradicted" else "!"
        claim_text = _esc(c.get("claim", ""))
        claim_reasoning = _esc(c.get("reasoning", ""))
        items.append(
            f"<li>{_status_badge(judgment, status, icon)} "
            f"<span class='claim-text'>{claim_text}</span>"
            + (f"<div class='claim-reasoning'>{claim_reasoning}</div>" if claim_reasoning else "")
            + "</li>"
        )
    return f'<ul class="claims">{"".join(items)}</ul>'


def _label_mismatches_html(mismatches: list) -> str:
    if not mismatches:
        return ""
    items = []
    for m in mismatches:
        items.append(
            f"<li>{_status_badge(m.get('judgment', 'unknown'), 'warning', '!')} "
            f"<span class='claim-text'>{_esc(m.get('claim', ''))}</span>"
            f"<div class='claim-reasoning'>{_esc(m.get('reasoning', ''))}</div></li>"
        )
    return (
        '<p class="muted" style="margin-top:12px;">'
        "Label/reasoning mismatch — reasoning reads as inconsistent with the label:</p>"
        f'<ul class="claims">{"".join(items)}</ul>'
    )


def _run_html(run: dict, index: int, run_count: int) -> str:
    error = run.get("error")
    if error:
        inner = f'<p class="error-text"><strong>Error:</strong> {_esc(error)}</p>'
    else:
        reasoning = run.get("verdict_reasoning")
        inner = f'<p class="reasoning">{_esc(reasoning)}</p>' if reasoning else ""
        inner += _claims_html(run.get("claims", []))
        inner += _label_mismatches_html(run.get("label_reasoning_mismatches", []))
        for o in run.get("numeric_overrides", []):
            inner += (
                '<p class="muted" style="margin-top:12px;">'
                f"{_status_badge('Numeric check', 'good', '✓')} "
                f"Flipped <em>{_esc(o.get('claim'))}</em> from {_esc(o.get('from'))} to "
                f"{_esc(o.get('to'))}: {_esc(o.get('reason'))}</p>"
            )
        if run.get("judge_verdict") and run.get("judge_verdict") != run.get("actual_verdict"):
            inner += (
                '<p class="muted">Judge on its own said '
                f"<strong>{_esc(run.get('judge_verdict'))}</strong>.</p>"
            )
        if run.get("rollup_disagrees"):
            inner += (
                '<p class="muted" style="margin-top:12px;">'
                f"{_status_badge('Rollup disagrees', 'warning', '!')} "
                f"Judge said <strong>{_esc(run.get('judge_verdict', run.get('actual_verdict')))}</strong> but its claim "
                f"labels add up to <strong>{_esc(run.get('rollup_verdict'))}</strong>.</p>"
            )

    match_badge = (
        _status_badge("Match", "good", "✓")
        if run.get("match")
        else _status_badge("Mismatch", "critical", "✕")
    )
    verdict_badge = _verdict_badge(run.get("actual_verdict"))

    if run_count == 1:
        return f'<div class="run-body">{inner}</div>'

    title = f"Run {index}/{run_count}"
    return f"""
    <details class="run">
      <summary><span class="run-title">{_esc(title)}</span> {verdict_badge} {match_badge}</summary>
      <div class="run-body">{inner}</div>
    </details>
    """


def _case_card_html(result: dict) -> str:
    case_id = result.get("id", "<unknown>")
    question = result.get("question", "")
    expected = result.get("expected_verdict")
    runs = result.get("runs", [])
    run_count = result.get("run_count", len(runs))
    match_count = result.get("match_count", sum(1 for r in runs if r.get("match")))
    stable = result.get("stable", True)
    verdict_counts = result.get("verdict_counts", {})

    overall_badge = (
        _status_badge(f"{match_count}/{run_count} matched", "good", "✓")
        if match_count == run_count
        else _status_badge(
            f"{match_count}/{run_count} matched", "critical" if match_count == 0 else "warning",
            "✕" if match_count == 0 else "!",
        )
    )
    stability_badge = (
        _status_badge("Stable", "good", "✓") if stable else _status_badge("Unstable", "warning", "!")
    )

    distribution = "".join(
        _verdict_count_badge(verdict, count) for verdict, count in verdict_counts.items()
    )

    header_line = (
        f'<div class="verdicts">'
        f'<div><span class="label">Expected</span> {_verdict_badge(expected)}</div>'
        f'<div><span class="label">Result</span> {overall_badge}</div>'
        + (f'<div><span class="label">Stability</span> {stability_badge}</div>' if run_count > 1 else "")
        + "</div>"
    )
    distribution_line = (
        f'<div class="verdicts" style="margin-top:-6px;">'
        f'<span class="label">Verdicts across runs</span> {distribution}</div>'
        if run_count > 1
        else ""
    )

    runs_html = "".join(_run_html(run, i, run_count) for i, run in enumerate(runs, start=1))

    return f"""
    <section class="case">
      <div class="case-head">
        <div>
          <span class="case-id">{_esc(case_id)}</span>
          <p class="question">{_esc(question)}</p>
        </div>
      </div>
      {header_line}
      {distribution_line}
      {runs_html}
    </section>
    """


def _stat_tile(label: str, value, status: str | None) -> str:
    dot = f'<span class="dot dot--{status}"></span>' if status else ""
    return f"""
    <div class="tile">
      <div class="tile-label">{dot}{_esc(label)}</div>
      <div class="tile-value">{value}</div>
    </div>
    """


def build_html_report(results: list) -> str:
    total_cases = len(results)
    total_runs = sum(r.get("run_count", len(r.get("runs", []))) for r in results)
    total_matches = sum(r.get("match_count", 0) for r in results)
    overall_match_rate = (total_matches / total_runs) if total_runs else 0.0

    fully_matching = [r for r in results if r.get("match_rate", 0) == 1.0]
    unstable = [r for r in results if not r.get("stable", True)]
    error_cases = [r for r in results if any(run.get("error") for run in r.get("runs", []))]
    label_issue_cases = [
        r for r in results if any(run.get("label_reasoning_mismatches") for run in r.get("runs", []))
    ]
    rollup_cases = [
        r for r in results if any(run.get("rollup_disagrees") for run in r.get("runs", []))
    ]
    override_cases = [
        r for r in results if any(run.get("numeric_overrides") for run in r.get("runs", []))
    ]
    judge_matches = sum(r.get("judge_match_count", r.get("match_count", 0)) for r in results)
    judge_rate = judge_matches / total_runs if total_runs else 0.0

    groups = paraphrase_groups(results)
    paraphrase_tile = []
    if groups:
        ok = sum(1 for _, _, consistent in groups if consistent)
        paraphrase_tile = [
            _stat_tile("Paraphrase consistent", f"{ok}/{len(groups)}", "good" if ok == len(groups) else "warning")
        ]

    tiles = "".join(
        [
            _stat_tile("Total cases", total_cases, None),
            _stat_tile("Total runs", total_runs, None),
            _stat_tile("Match rate", f"{overall_match_rate:.0%}", "good" if overall_match_rate == 1.0 else "warning"),
            _stat_tile("Judge alone", f"{judge_rate:.0%}", None),
            _stat_tile("Matching every run", f"{len(fully_matching)}/{total_cases}", "good" if len(fully_matching) == total_cases else "warning"),
            _stat_tile("Unstable cases", len(unstable), "good" if not unstable else "critical"),
            _stat_tile("Errors", len(error_cases), "good" if not error_cases else "critical"),
            _stat_tile("Label/reasoning issues", len(label_issue_cases), "good" if not label_issue_cases else "warning"),
            _stat_tile("Rollup disagreements", len(rollup_cases), "good" if not rollup_cases else "warning"),
            _stat_tile("Numeric overrides", len(override_cases), None),
        ] + paraphrase_tile
    )

    cases_html = "".join(_case_card_html(r) for r in results)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Groundedness Eval Report</title>
<style>
  :root {{
    --page: #f9f9f7;
    --surface-1: #fcfcfb;
    --text-primary: #0b0b0b;
    --text-secondary: #52514e;
    --text-muted: #898781;
    --border: rgba(11,11,11,0.10);
    --gridline: #e1e0d9;
    --good: #0ca30c;
    --warning: #fab219;
    --critical: #d03b3b;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --page: #0d0d0d;
      --surface-1: #1a1a19;
      --text-primary: #ffffff;
      --text-secondary: #c3c2b7;
      --text-muted: #898781;
      --border: rgba(255,255,255,0.10);
      --gridline: #2c2c2a;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 32px 16px 64px;
    background: var(--page);
    color: var(--text-primary);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  }}
  .container {{ max-width: 880px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .subtitle {{ color: var(--text-muted); font-size: 13px; margin: 0 0 28px; }}
  .tiles {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 12px;
    margin-bottom: 32px;
  }}
  .tile {{
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
  }}
  .tile-label {{
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--text-muted);
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-bottom: 6px;
  }}
  .tile-value {{ font-size: 28px; font-weight: 600; }}
  .case {{
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 18px 20px;
    margin-bottom: 14px;
  }}
  .case-head {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }}
  .case-id {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px;
    color: var(--text-muted);
  }}
  .question {{ margin: 4px 0 0; font-size: 15px; color: var(--text-primary); }}
  .verdicts {{
    display: flex;
    flex-wrap: wrap;
    gap: 20px;
    margin: 14px 0;
    font-size: 13px;
    align-items: center;
  }}
  .label {{ color: var(--text-muted); margin-right: 6px; }}
  .reasoning {{ font-size: 14px; color: var(--text-secondary); margin: 10px 0; }}
  .muted {{ color: var(--text-muted); font-size: 13px; }}
  .error-text {{ color: var(--text-primary); font-size: 14px; }}
  .claims {{ list-style: none; margin: 10px 0 0; padding: 0; }}
  .claims li {{
    border-top: 1px solid var(--gridline);
    padding: 10px 0;
    font-size: 13px;
  }}
  .claim-text {{ color: var(--text-primary); }}
  .claim-reasoning {{ color: var(--text-secondary); margin-top: 4px; }}
  .run {{
    border-top: 1px solid var(--gridline);
    margin-top: 10px;
    padding-top: 10px;
  }}
  .run summary {{
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 13px;
    list-style: none;
  }}
  .run summary::-webkit-details-marker {{ display: none; }}
  .run-title {{ color: var(--text-secondary); font-weight: 600; }}
  .run-body {{ margin-top: 8px; }}
  .badge {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--border);
    font-size: 12px;
    font-weight: 600;
    color: var(--text-primary);
    background: var(--surface-1);
    white-space: nowrap;
  }}
  .dot {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 15px;
    height: 15px;
    border-radius: 50%;
    font-size: 10px;
    color: #ffffff;
  }}
  .dot--good {{ background: var(--good); }}
  .dot--warning {{ background: var(--warning); color: #2a1e00; }}
  .dot--critical {{ background: var(--critical); }}
</style>
</head>
<body>
  <div class="container">
    <h1>Groundedness Eval Report</h1>
    <p class="subtitle">Generated {generated_at} &middot; {total_cases} case(s) &middot; {total_runs} run(s)</p>
    <div class="tiles">{tiles}</div>
    {cases_html}
  </div>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Report on groundedness eval results.")
    parser.add_argument(
        "--html",
        nargs="?",
        const=DEFAULT_HTML_PATH,
        default=None,
        metavar="PATH",
        help=f"also write an HTML report (default: {DEFAULT_HTML_PATH})",
    )
    args = parser.parse_args()

    if not os.path.exists(RESULTS_PATH):
        print(f"No results found at {RESULTS_PATH}. Run src/run_eval.py first.")
        return

    results = load_results(RESULTS_PATH)

    for result in results:
        print_case_detail(result)

    print_summary(results)
    print_paraphrase_summary(results)

    if args.html:
        os.makedirs(os.path.dirname(os.path.abspath(args.html)), exist_ok=True)
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(build_html_report(results))
        print(f"\nWrote HTML report to {args.html}")


if __name__ == "__main__":
    main()
