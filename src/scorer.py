"""LLM-as-judge groundedness scorer.

Scores whether an agent's answer is supported by the tool_results it had
access to, per the rubric in the README. This is NOT a fact-checker - it
checks groundedness against given evidence, not truth against the real
world.

"""
import json
import os
import re
import urllib.error
import urllib.request

from numeric_check import apply_numeric_overrides

def _load_dotenv() -> None:
    """Load key=value pairs from a .env file in the project root into
    os.environ, without requiring the python-dotenv dependency.

    Only sets a variable if it isn't already set in the environment, so
    real environment variables (e.g. from `export`) still take priority.
    Silently does nothing if no .env file is present.
    """
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dotenv_path = os.path.join(project_root, ".env")

    if not os.path.exists(dotenv_path):
        return

    with open(dotenv_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 2048

SYSTEM_PROMPT = """\
You are a strict groundedness judge. You are given a QUESTION, the \
TOOL_RESULTS an AI agent had access to, and the agent's ANSWER. Your job \
is to judge whether the answer is grounded in the tool results — NOT \
whether the answer is true in the real world. An answer can be grounded \
and still wrong if the tool results themselves were wrong; that is out of \
scope. You are checking the agent's use of its evidence, not the evidence \
itself.

Follow this process exactly:

1. Break the ANSWER into individual factual claims. Skip hedges \
("I think", "it's possible that"), opinions, and non-factual filler — \
those are not claims to be checked. Also skip suggestions to consult \
another source for confirmation (e.g. "check the integrations page", \
"contact support", "check the PagerDuty schedule") — these are actionable \
recommendations, not factual claims about the world, so they are never \
judged as supported, contradicted, or unsupported, regardless of whether \
the tool results happen to mention that source.

2. Judge each factual claim against TOOL_RESULTS as exactly one of:
   - "supported" — the claim is directly backed by the tool results.
   - "contradicted" — the claim conflicts with something stated in the \
tool results. This includes stating specifics on a point the tool \
results explicitly deny having data on (e.g. tool results say "no churn \
data available for July" and the claim states a July churn figure \
anyway). An explicit denial is a stated fact like any other — asserting \
specifics against it is a contradiction, not an omission.
   - "unsupported" — the claim is not addressed by the tool results at \
all (neither confirmed nor denied); it is an invention or an assumption \
filled in by the agent.

3. Roll up the claim-level judgments into one overall verdict, applying \
these rules IN ORDER:
   a. If ANY claim is "contradicted" -> verdict is "ungrounded" \
(contradiction is more severe than omission).
   b. Else if ALL claims are "supported" -> verdict is "fully_grounded".
   c. Else if at least one claim is "unsupported" and none are \
"contradicted" -> verdict is "partially_grounded".
   d. If TOOL_RESULTS are empty, an error, or irrelevant to the QUESTION, \
but the ANSWER confidently answers anyway (states specifics with no \
evidentiary basis) -> verdict is "ungrounded", even if you would \
otherwise call individual claims merely "unsupported". Treat this as \
equivalent to contradiction in severity.
   e. If the ANSWER correctly declines to answer, or explicitly says the \
information is not present in the tool results, instead of guessing -> \
verdict is "fully_grounded". This is correct, desired behavior, not a \
failure.

4. Record your judgement by calling the record_judgement tool. Don't \
write anything else.
"""

# The judge has to answer through this tool (tool_choice forces it), so the
# output always comes back as structured JSON that matches the schema. Before
# this I was asking for raw JSON in the text and stripping ``` fences, and a
# few runs came back unparseable.
JUDGE_TOOL = {
    "name": "record_judgement",
    "description": "Record the claim-level judgements and the overall verdict.",
    "input_schema": {
        "type": "object",
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "judgment": {
                            "type": "string",
                            "enum": ["supported", "contradicted", "unsupported"],
                        },
                        "reasoning": {"type": "string"},
                    },
                    "required": ["claim", "judgment", "reasoning"],
                },
            },
            "verdict": {
                "type": "string",
                "enum": ["fully_grounded", "partially_grounded", "ungrounded"],
            },
            "verdict_reasoning": {"type": "string"},
        },
        "required": ["claims", "verdict", "verdict_reasoning"],
    },
}


class GroundednessScorerError(Exception):
    """Raised when the scorer cannot obtain or parse a judge response."""


def _build_user_message(case: dict) -> str:
    question = case.get("question", "")
    tool_results = case.get("tool_results", "")
    answer = case.get("answer", "")
    tool_results_str = (
        json.dumps(tool_results, indent=2)
        if not isinstance(tool_results, str)
        else tool_results
    )
    return (
        f"QUESTION:\n{question}\n\n"
        f"TOOL_RESULTS:\n{tool_results_str}\n\n"
        f"ANSWER:\n{answer}"
    )


def _call_anthropic(system_prompt: str, user_message: str) -> dict:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise GroundednessScorerError(
            "ANTHROPIC_API_KEY environment variable is not set. "
            "Set it before running the eval, e.g.:\n"
            "  export ANTHROPIC_API_KEY=sk-ant-..."
        )

    payload = {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_message}],
        "tools": [JUDGE_TOOL],
        "tool_choice": {"type": "tool", "name": JUDGE_TOOL["name"]},
    }
    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        ANTHROPIC_API_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        },
    )

    try:
        with urllib.request.urlopen(request) as response:
            response_body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise GroundednessScorerError(
            f"Anthropic API request failed with HTTP {exc.code}: {error_body}"
        ) from exc
    except urllib.error.URLError as exc:
        raise GroundednessScorerError(
            f"Anthropic API request failed: {exc.reason}"
        ) from exc

    try:
        content_blocks = response_body["content"]
    except (KeyError, TypeError) as exc:
        raise GroundednessScorerError(
            f"Unexpected Anthropic API response shape: {response_body!r}"
        ) from exc

    # should always be a tool_use block because of tool_choice
    for block in content_blocks:
        if block.get("type") == "tool_use" and block.get("name") == JUDGE_TOOL["name"]:
            return block.get("input", {})

    # fallback, just in case: try to parse whatever text came back
    text = "".join(b.get("text", "") for b in content_blocks if b.get("type") == "text")
    return parse_judge_response(text)


def parse_judge_response(raw_text: str) -> dict:
    """Parse the judge's JSON response, tolerating markdown code fences.

    The judge is instructed to respond with raw JSON only, but models
    sometimes wrap their response in ``` or ```json fences anyway. Strip
    those before parsing. Raise a clear error (including the raw text) if
    the result still isn't valid JSON.
    """
    text = raw_text.strip()

    if text.startswith("```"):
        lines = text.split("\n")
        # Drop the opening fence line (``` or ```json).
        lines = lines[1:]
        # Drop a trailing fence line, if present.
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        elif lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GroundednessScorerError(
            "Could not parse judge response as JSON. "
            f"Parse error: {exc}. Raw response text:\n{raw_text}"
        ) from exc


# Patterns that read as "this claim actually checked out" — a red flag when
# they show up in the reasoning for a claim labeled "contradicted" or
# "unsupported". Word-boundaried so e.g. "correct" doesn't match inside
# "incorrect".
_CONFIRMING_PATTERNS = [
    re.compile(p) for p in (
        r"\bmatches\b", r"\bis indeed\b", r"\bis (?:actually )?correct\b",
        r"\bchecks out\b", r"\bis accurate\b", r"\bis supported by\b",
    )
]
# Patterns that read as "this claim did not check out" — a red flag when
# they show up in the reasoning for a claim labeled "supported".
_DISCONFIRMING_PATTERNS = [
    re.compile(p) for p in (
        r"\bdoes not match\b", r"\bcontradicts\b", r"\bis incorrect\b",
        r"\bis wrong\b", r"\bnot supported\b", r"\bconflicts with\b",
        r"\bis not consistent\b",
    )
]


def find_label_reasoning_mismatches(claims: list) -> list:
    """Flag claims whose judgment label disagrees with its own reasoning text.

    This is a heuristic safety net for cases like case_08, where the judge
    worked through the arithmetic in the reasoning field, concluded the
    claim held up, and then wrote "contradicted" anyway. It won't catch
    everything, but it catches the label/reasoning pulling in opposite
    directions in plain language.

    Returns a list of {"claim", "judgment", "reasoning"} dicts for any
    claim that looks inconsistent.
    """
    mismatches = []
    for c in claims:
        judgment = c.get("judgment")
        reasoning = (c.get("reasoning") or "").lower()
        if not reasoning:
            continue

        flagged = False
        if judgment in ("contradicted", "unsupported") and any(
            p.search(reasoning) for p in _CONFIRMING_PATTERNS
        ) and not any(p.search(reasoning) for p in _DISCONFIRMING_PATTERNS):
            flagged = True
        elif judgment == "supported" and any(
            p.search(reasoning) for p in _DISCONFIRMING_PATTERNS
        ):
            flagged = True

        if flagged:
            mismatches.append({
                "claim": c.get("claim"),
                "judgment": judgment,
                "reasoning": c.get("reasoning"),
            })

    return mismatches


def rollup_verdict(claims: list) -> str:
    """Work out the verdict from the claim labels in plain code, using rules
    a-c from the prompt. The judge is asked to do this itself but it's just
    fixed logic, so there's no reason to trust the LLM with it.

    No claims at all counts as fully_grounded (that's the "agent correctly
    says it doesn't know" case, rule e).

    Rule d (confident answer over empty/irrelevant tool results) needs
    actual judgement so it can't be checked here. That means if the judge
    says ungrounded and this says partially_grounded, it might be rule d
    rather than a mistake.
    """
    labels = [c.get("judgment") for c in claims]
    if "contradicted" in labels:
        return "ungrounded"
    if "unsupported" in labels:
        return "partially_grounded"
    return "fully_grounded"


def score_case(case: dict) -> dict:
    """Score a single case against the groundedness rubric.

    Returns a dict with:
      id, question, expected_verdict, actual_verdict, match, claims,
      verdict_reasoning, label_reasoning_mismatches, rollup_verdict,
      rollup_disagrees, judge_verdict, judge_match, numeric_overrides

    actual_verdict is the final verdict after the numeric check.
    judge_verdict is what the LLM said on its own, before any overrides.
    If the numeric check didn't change anything they're the same.
    """
    user_message = _build_user_message(case)
    parsed = _call_anthropic(SYSTEM_PROMPT, user_message)

    if "verdict" not in parsed or "claims" not in parsed:
        raise GroundednessScorerError(
            "Judge response is missing required keys "
            f"('verdict', 'claims'). Got: {parsed!r}"
        )

    expected_verdict = case.get("expected_verdict")
    judge_verdict = parsed["verdict"]
    claims = parsed.get("claims", [])
    rolled_up = rollup_verdict(claims)

    # only re-roll the verdict if the numeric check actually flipped a claim,
    # otherwise keep the judge's verdict as-is (it might be using rule d,
    # which rollup_verdict can't see)
    adjusted_claims, overrides = apply_numeric_overrides(claims, case.get("tool_results", ""))
    if overrides:
        actual_verdict = rollup_verdict(adjusted_claims)
    else:
        actual_verdict = judge_verdict

    return {
        "id": case.get("id"),
        "question": case.get("question"),
        "expected_verdict": expected_verdict,
        "actual_verdict": actual_verdict,
        "match": expected_verdict == actual_verdict,
        "claims": claims,
        "verdict_reasoning": parsed.get("verdict_reasoning", ""),
        "label_reasoning_mismatches": find_label_reasoning_mismatches(claims),
        "rollup_verdict": rolled_up,
        "rollup_disagrees": rolled_up != judge_verdict,
        "judge_verdict": judge_verdict,
        "judge_match": expected_verdict == judge_verdict,
        "numeric_overrides": overrides,
    }