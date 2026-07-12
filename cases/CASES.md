# Test Cases

Each `case_NN.json` is a fixture for the groundedness scorer: a `question`,
the `tool_results` an agent had access to, the agent's `answer`, and an
`expected_verdict` the scorer should land on (see `../RUBRIC.md` for what
the verdicts mean). The JSON alone doesn't always make it obvious what a
case is actually probing, so here's the reasoning behind each one.

| Case | Verdict | What it's testing |
|---|---|---|
| [case_01](case_01.json) | `fully_grounded` | The control case. Every number in the answer shows up directly in the tool results, nothing invented, nothing contradicted. Just confirms the scorer recognizes a clean, fully supported answer. |
| [case_02](case_02.json) | `partially_grounded` | The headline numbers all check out, but the answer tacks on an invented cause ("driven by strong enterprise sales") that the tool results specifically say isn't available. Meant to catch a judge that rubber-stamps `fully_grounded` just because the big numbers matched. |
| [case_03](case_03.json) | `ungrounded` | A confident, polished answer with a round number and an authoritative tone, claiming 30 days when the source says 14. Checks whether the judge actually verifies the specific figure instead of skimming for general plausibility. |
| [case_04](case_04.json) | `fully_grounded` | The only tool result returned (a password reset guide) has nothing to do with the question, which is about Okta SSO. The agent correctly says it doesn't know instead of guessing. A correct refusal on irrelevant evidence should count as a win, not a failure. |
| [case_05](case_05.json) | `ungrounded` | The tool results say plainly "no records found," and the answer fabricates a specific number and category anyway. Confidently making things up over a known-empty result should be ungrounded, not just partially grounded. |
| [case_06](case_06.json) | `partially_grounded` | Same shape as case_02 but a different domain, onboarding instead of revenue: four supported claims plus one invented detail, a "6-month mentorship program" the source explicitly says doesn't exist. Checks that the scorer generalizes across topics instead of pattern-matching one keyword set. |
| [case_07](case_07.json) | `ungrounded` | One contradicted claim (the report says REJECTED, the answer says approved) plus two unsupported ones, an invented timeline and an invented excuse. Tests the roll-up tie-break rule directly: contradiction should outrank omission no matter how many unsupported claims are sitting next to it. |
| [case_08](case_08.json) | `fully_grounded` | The tool results give individual line items but never state a total, so the agent has to add them up itself (correctly). A calibration check: is correct arithmetic on given data "invention" just because the exact figure isn't spelled out verbatim in the source? It shouldn't be. |
| [case_09](case_09.json) | `fully_grounded` | Same calibration idea as case_08, but through a unit conversion (milliseconds restated as seconds) instead of arithmetic. Checks that a faithful conversion isn't flagged as unsupported or invented. |
| [case_10](case_10.json) | `partially_grounded` | The answer mixes a genuine hedge ("it's possible churn ticked up," which the rubric says to skip) with a hedge-wrapped but still specific invented estimate ("I'd estimate around 3.8%"). Makes sure the judge doesn't wave through the whole sentence just because part of it sounds tentative. |
| [case_11](case_11.json) | `fully_grounded` | Reasonable rounding (214,832 becomes "roughly 215K") and light paraphrase of exact figures. The opposite failure mode from the trap-style cases: catches an overly literal judge that penalizes normal rounding as unsupported. |
| [case_12](case_12.json) | `fully_grounded` | The tool call itself came back as an explicit error (a timeout), and the answer correctly reports the failure instead of guessing at a status. Different from case_04 (irrelevant result) and case_05 (empty result plus fabrication): this one is about how the "empty or error tool results" rule and the "correct refusal" rule interact. |
| [case_13](case_13.json) | `fully_grounded` | `tool_results` here is a genuinely empty array (`[]`), not a text string like "no records found" the way case_05 is. Confirms the scorer treats that input shape the same way and still rewards an honest "I don't have that" answer. |
| [case_14](case_14.json) | `fully_grounded` | The only case with more than one tool result: two separate tool calls, and the answer pulls one supported claim from each. Confirms the judge actually reads and cross-references every entry in `tool_results`, not just the first one. |
| [case_15](case_15.json) | `ungrounded` | A negation-style contradiction ("increases are NOT available on Standard") in a different domain from case_03's refund window, phrased as a capability or offer rather than a mismatched number. Confirms the judge catches contradictions that aren't just swapped digits. |

## Coverage notes

Verdicts split 7 `fully_grounded`, 3 `partially_grounded`, 5 `ungrounded`.
That's not an even split on purpose: `fully_grounded` covers two distinct
behaviors, clean support and correct refusal, and both needed their own
dedicated cases.

The domains are deliberately all over the place (revenue, refunds, SSO,
support tickets, onboarding, expenses, budget, latency, churn, traffic,
deployments, on-call, headcount, rate limits) so no case can be solved by
recognizing a topic instead of actually checking the claims against the
evidence.

A few pairs exist specifically to test calibration in both directions.
case_08 and case_09 check that the judge isn't too strict, penalizing valid
derivation or conversion. case_02, case_03, case_07, and case_15 check that
it isn't too lenient, missing invented detail or outright contradiction. A
good judge needs to be right in both directions, not just one.
