"""Plain-code check for numbers, to back up the judge on rounding.

The judge has a repeatable blind spot here (see case_17 in the README): it
calls "about 1,840" contradicted when the tool results say 1,842, but is fine
with "roughly 215K" for 214,832. So instead of hoping a prompt tweak fixes it,
this pulls the numbers out with a regex and compares them directly.

It only ever does one thing: flip a claim the judge marked "contradicted"
back to "supported" when the only problem is a hedged, close-enough rounding.
It never touches supported/unsupported claims and never makes anything
stricter.
"""
import json
import re

# how far off a rounded number can be and still count (1%)
TOLERANCE = 0.01

# words that say "this number is approximate"
HEDGE_WORDS = [
    "about", "around", "roughly", "approximately", "approx", "nearly",
    "almost", "just over", "just under", "a little over", "a little under",
    "close to",
]

# words in the judge's reasoning that suggest it's complaining about precision
ROUNDING_WORDS = ["round", "approximat", "exact", "precise"]

_MULTIPLIERS = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}

# matches things like 1,842  $4.2M  41.3%  215K  #8842
# the lookbehind stops it grabbing the 3 out of "Q3" or the 2 in "abc2"
_NUMBER_RE = re.compile(
    r"(?<![\w.])[$£€#]?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s?([kKmMbB])\b)?"
)


def extract_numbers(text):
    """Return a list of (value, original_text) for every number in text."""
    found = []
    for m in _NUMBER_RE.finditer(text):
        whole = m.group(1).replace(",", "")
        value = float(whole + (m.group(2) or ""))
        if m.group(3):
            value *= _MULTIPLIERS[m.group(3).lower()]
        found.append((value, m.group(0).strip()))
    return found


def _closest(value, evidence_numbers):
    """Closest evidence number to value, or None if nothing is within tolerance."""
    best = None
    for ev_value, ev_text in evidence_numbers:
        if ev_value == 0:
            ok = value == 0
        else:
            ok = abs(value - ev_value) / abs(ev_value) <= TOLERANCE
        if ok and (best is None or abs(value - ev_value) < abs(value - best[0])):
            best = (ev_value, ev_text)
    return best


def _is_hedged(text):
    text = text.lower()
    if "~" in text:
        return True
    return any(re.search(r"\b" + re.escape(w) + r"\b", text) for w in HEDGE_WORDS)


def tool_results_text(tool_results):
    if isinstance(tool_results, str):
        return tool_results
    return json.dumps(tool_results)


def check_claim(claim, evidence_numbers):
    """Decide whether a "contradicted" claim is really just a fair rounding.

    Returns a short reason string if it should be flipped to supported,
    otherwise None. All of these have to be true:
      - the claim has at least one number
      - every number in it is within TOLERANCE of a number in the tool results
      - at least one of them isn't an exact match (otherwise rounding isn't
        the issue and the judge contradicted it for some other reason)
      - the claim is hedged ("about", "roughly", ...)
      - the judge's reasoning is actually about that number, i.e. it mentions
        rounding/precision or quotes the original figure. This is so a claim
        like "about $312 and approved" (wrong because of "approved") doesn't
        get flipped just because the number is fine.
    """
    text = claim.get("claim") or ""
    reasoning = (claim.get("reasoning") or "").lower()

    numbers = extract_numbers(text)
    if not numbers or not _is_hedged(text):
        return None

    rounded = []
    for value, num_text in numbers:
        match = _closest(value, evidence_numbers)
        if match is None:
            return None
        if match[0] != value:
            rounded.append((num_text, match[1]))

    if not rounded:
        return None

    talks_about_rounding = any(w in reasoning for w in ROUNDING_WORDS)
    quotes_original = any(
        ev_text.lower() in reasoning or ev_text.lstrip("$£€#").replace(",", "") in reasoning
        for _, ev_text in rounded
    )
    if not (talks_about_rounding or quotes_original):
        return None

    pairs = ", ".join(f"{a} ~ {b}" for a, b in rounded)
    return f"hedged rounding within {TOLERANCE:.0%} of the tool results ({pairs})"


def apply_numeric_overrides(claims, tool_results):
    """Go through the judge's claims and flip any rounding false positives.

    Returns (new_claims, overrides). new_claims is a copy with the flipped
    labels changed, overrides is a list of what got flipped and why.
    """
    evidence_numbers = extract_numbers(tool_results_text(tool_results))
    new_claims = []
    overrides = []
    for c in claims:
        c = dict(c)
        if c.get("judgment") == "contradicted":
            reason = check_claim(c, evidence_numbers)
            if reason:
                overrides.append({
                    "claim": c.get("claim"),
                    "from": "contradicted",
                    "to": "supported",
                    "reason": reason,
                })
                c["judgment"] = "supported"
        new_claims.append(c)
    return new_claims, overrides
