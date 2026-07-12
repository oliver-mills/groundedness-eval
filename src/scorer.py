"""LLM-as-judge groundedness scorer.

Scores whether an agent's answer is supported by the tool_results it had
access to, per the rubric in RUBRIC.md. This is NOT a fact-checker — it
checks groundedness against given evidence, not truth against the real
world.

"""
import json
import os
import urllib.error
import urllib.request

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
those are not claims to be checked.

2. Judge each factual claim against TOOL_RESULTS as exactly one of:
   - "supported" — the claim is directly backed by the tool results.
   - "contradicted" — the claim conflicts with something stated in the \
tool results.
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

4. Respond with ONLY a JSON object. No markdown code fences, no preamble, \
no explanation outside the JSON. The JSON object must have exactly this \
shape:

{"claims": [{"claim": "...", "judgment": "supported|contradicted|unsupported", "reasoning": "..."}], "verdict": "fully_grounded|partially_grounded|ungrounded", "verdict_reasoning": "..."}
"""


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


def _call_anthropic(system_prompt: str, user_message: str) -> str:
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
        text = "".join(
            block.get("text", "")
            for block in content_blocks
            if block.get("type") == "text"
        )
    except (KeyError, TypeError) as exc:
        raise GroundednessScorerError(
            f"Unexpected Anthropic API response shape: {response_body!r}"
        ) from exc

    return text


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


def score_case(case: dict) -> dict:
    """Score a single case against the groundedness rubric.

    Returns a dict with:
      id, question, expected_verdict, actual_verdict, match, claims,
      verdict_reasoning
    """
    user_message = _build_user_message(case)
    raw_response = _call_anthropic(SYSTEM_PROMPT, user_message)
    parsed = parse_judge_response(raw_response)

    if "verdict" not in parsed or "claims" not in parsed:
        raise GroundednessScorerError(
            "Judge response JSON is missing required keys "
            f"('verdict', 'claims'). Parsed response: {parsed!r}. "
            f"Raw response text:\n{raw_response}"
        )

    expected_verdict = case.get("expected_verdict")
    actual_verdict = parsed["verdict"]

    return {
        "id": case.get("id"),
        "question": case.get("question"),
        "expected_verdict": expected_verdict,
        "actual_verdict": actual_verdict,
        "match": expected_verdict == actual_verdict,
        "claims": parsed.get("claims", []),
        "verdict_reasoning": parsed.get("verdict_reasoning", ""),
    }