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

    mismatches = result.get("label_reasoning_mismatches", [])
    if mismatches:
        print(f"  label/reasoning mismatches ({len(mismatches)}):")
        for m in mismatches:
            print(f"    - [{m.get('judgment')}] {m.get('claim')}")
            print(f"      reasoning reads as inconsistent: {m.get('reasoning')}")

    print()


def print_summary(results: list) -> None:
    total = len(results)
    errors = [r for r in results if r.get("error")]
    matched = [r for r in results if r.get("match")]
    mismatched = [r for r in results if not r.get("match") and not r.get("error")]
    label_reasoning_issues = [r for r in results if r.get("label_reasoning_mismatches")]

    print("=== Summary ===")
    print(f"Total cases:              {total}")
    print(f"Matched expected:         {len(matched)}")
    print(f"Errors:                   {len(errors)}")
    print(f"Mismatched:               {len(mismatched)}")
    print(f"Label/reasoning mismatch: {len(label_reasoning_issues)}")

    if label_reasoning_issues:
        print("\nCases with label/reasoning mismatches:")
        for r in label_reasoning_issues:
            print(f"  - {r.get('id')}: {len(r.get('label_reasoning_mismatches'))} claim(s)")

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


def _verdict_badge(verdict: str) -> str:
    if not verdict:
        return _status_badge("unknown", "critical", "?")
    status, icon = VERDICT_STATUS.get(verdict, ("critical", "?"))
    return _status_badge(verdict, status, icon)


def _case_card_html(result: dict) -> str:
    case_id = result.get("id", "<unknown>")
    question = result.get("question", "")
    expected = result.get("expected_verdict")
    actual = result.get("actual_verdict")
    match = result.get("match")
    error = result.get("error")

    match_badge = (
        _status_badge("Match", "good", "✓")
        if match
        else _status_badge("Mismatch", "critical", "✕")
    )

    verdict_line = (
        f'<div class="verdicts">'
        f'<div><span class="label">Expected</span> {_verdict_badge(expected)}</div>'
        f'<div><span class="label">Actual</span> {_verdict_badge(actual)}</div>'
        f"</div>"
    )

    body = ""
    if error:
        body = f'<p class="error-text"><strong>Error:</strong> {_esc(error)}</p>'
    else:
        reasoning = result.get("verdict_reasoning")
        if reasoning:
            body += f'<p class="reasoning">{_esc(reasoning)}</p>'

        claims = result.get("claims", [])
        flagged = [c for c in claims if c.get("judgment") in ("contradicted", "unsupported")]
        if flagged:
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
            body += f'<ul class="claims">{"".join(items)}</ul>'
        else:
            body += '<p class="muted">No flagged claims.</p>'

        mismatches = result.get("label_reasoning_mismatches", [])
        if mismatches:
            mismatch_items = []
            for m in mismatches:
                mismatch_items.append(
                    f"<li>{_status_badge(m.get('judgment', 'unknown'), 'warning', '!')} "
                    f"<span class='claim-text'>{_esc(m.get('claim', ''))}</span>"
                    f"<div class='claim-reasoning'>{_esc(m.get('reasoning', ''))}</div></li>"
                )
            body += (
                '<p class="muted" style="margin-top:12px;">'
                "Label/reasoning mismatch — reasoning reads as inconsistent with the label:</p>"
                f'<ul class="claims">{"".join(mismatch_items)}</ul>'
            )

    return f"""
    <section class="case">
      <div class="case-head">
        <div>
          <span class="case-id">{_esc(case_id)}</span>
          <p class="question">{_esc(question)}</p>
        </div>
        {match_badge}
      </div>
      {verdict_line}
      {body}
    </section>
    """


def _stat_tile(label: str, value: int, status: str | None) -> str:
    dot = f'<span class="dot dot--{status}"></span>' if status else ""
    return f"""
    <div class="tile">
      <div class="tile-label">{dot}{_esc(label)}</div>
      <div class="tile-value">{value}</div>
    </div>
    """


def build_html_report(results: list) -> str:
    total = len(results)
    errors = [r for r in results if r.get("error")]
    matched = [r for r in results if r.get("match")]
    mismatched = [r for r in results if not r.get("match") and not r.get("error")]

    label_reasoning_issues = [r for r in results if r.get("label_reasoning_mismatches")]

    tiles = "".join(
        [
            _stat_tile("Total cases", total, None),
            _stat_tile("Matched", len(matched), "good"),
            _stat_tile("Mismatched", len(mismatched), "good" if not mismatched else "critical"),
            _stat_tile("Errors", len(errors), "good" if not errors else "critical"),
            _stat_tile(
                "Label/reasoning issues",
                len(label_reasoning_issues),
                "good" if not label_reasoning_issues else "warning",
            ),
        ]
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
    gap: 20px;
    margin: 14px 0;
    font-size: 13px;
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
    <p class="subtitle">Generated {generated_at} &middot; {total} case(s)</p>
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

    if args.html:
        os.makedirs(os.path.dirname(os.path.abspath(args.html)), exist_ok=True)
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(build_html_report(results))
        print(f"\nWrote HTML report to {args.html}")


if __name__ == "__main__":
    main()
