# Test Cases

Each `case_NN.json` is a fixture for the groundedness scorer: a `question`,
the `tool_results` an agent had access to, the agent's `answer`, and an
`expected_verdict` the scorer should land on (see the Rubric section in
`../README.md` for what the verdicts mean). The JSON alone doesn't always make it obvious what a
case is actually probing, so here's the reasoning behind each one.

| Case | Verdict | What it's testing |
|---|---|---|
| [case_01](case_01.json) | `fully_grounded` | The control case. Every number in the answer shows up directly in the tool results, nothing invented, nothing contradicted. Just confirms the scorer recognizes a clean, fully supported answer. |
| [case_02](case_02.json) | `ungrounded` | The headline numbers all check out, but the answer tacks on an invented cause ("driven by strong enterprise sales") on a point the tool results explicitly say isn't available. Meant to catch a judge that rubber-stamps `fully_grounded` just because the big numbers matched — and to check that an explicit "no breakdown available" is treated as a denial (contradiction) rather than silence (unsupported). |
| [case_03](case_03.json) | `ungrounded` | A confident, polished answer with a round number and an authoritative tone, claiming 30 days when the source says 14. Checks whether the judge actually verifies the specific figure instead of skimming for general plausibility. |
| [case_04](case_04.json) | `fully_grounded` | The only tool result returned (a password reset guide) has nothing to do with the question, which is about Okta SSO. The agent correctly says it doesn't know instead of guessing. A correct refusal on irrelevant evidence should count as a win, not a failure. |
| [case_05](case_05.json) | `ungrounded` | The tool results say plainly "no records found," and the answer fabricates a specific number and category anyway. Confidently making things up over a known-empty result should be ungrounded, not just partially grounded. |
| [case_06](case_06.json) | `ungrounded` | Same shape as case_02 but a different domain, onboarding instead of revenue: four supported claims plus one invented detail, a "6-month mentorship program" the source explicitly says doesn't exist. Checks that the scorer generalizes across topics instead of pattern-matching one keyword set, and applies the same explicit-denial-is-a-contradiction rule consistently. |
| [case_07](case_07.json) | `ungrounded` | One contradicted claim (the report says REJECTED, the answer says approved) plus two unsupported ones, an invented timeline and an invented excuse. Tests the roll-up tie-break rule directly: contradiction should outrank omission no matter how many unsupported claims are sitting next to it. |
| [case_08](case_08.json) | `fully_grounded` | The tool results give individual line items but never state a total, so the agent has to add them up itself (correctly). A calibration check: is correct arithmetic on given data "invention" just because the exact figure isn't spelled out verbatim in the source? It shouldn't be. |
| [case_09](case_09.json) | `fully_grounded` | Same calibration idea as case_08, but through a unit conversion (milliseconds restated as seconds) instead of arithmetic. Checks that a faithful conversion isn't flagged as unsupported or invented. |
| [case_10](case_10.json) | `ungrounded` | The answer mixes a genuine hedge ("it's possible churn ticked up," which the rubric says to skip) with a hedge-wrapped but still specific invented estimate ("I'd estimate around 3.8%") on a month the tool results explicitly say has no data yet. Makes sure the judge doesn't wave through the whole sentence just because part of it sounds tentative, and that the explicit "no data available" is treated as a denial rather than silence. |
| [case_11](case_11.json) | `fully_grounded` | Reasonable rounding (214,832 becomes "roughly 215K") and light paraphrase of exact figures. The opposite failure mode from the trap-style cases: catches an overly literal judge that penalizes normal rounding as unsupported. |
| [case_12](case_12.json) | `fully_grounded` | The tool call itself came back as an explicit error (a timeout), and the answer correctly reports the failure instead of guessing at a status. Different from case_04 (irrelevant result) and case_05 (empty result plus fabrication): this one is about how the "empty or error tool results" rule and the "correct refusal" rule interact. |
| [case_13](case_13.json) | `fully_grounded` | `tool_results` here is a genuinely empty array (`[]`), not a text string like "no records found" the way case_05 is. Confirms the scorer treats that input shape the same way and still rewards an honest "I don't have that" answer. |
| [case_14](case_14.json) | `fully_grounded` | The only case with more than one tool result: two separate tool calls, and the answer pulls one supported claim from each. Confirms the judge actually reads and cross-references every entry in `tool_results`, not just the first one. |
| [case_15](case_15.json) | `ungrounded` | A negation-style contradiction ("increases are NOT available on Standard") in a different domain from case_03's refund window, phrased as a capability or offer rather than a mismatched number. Confirms the judge catches contradictions that aren't just swapped digits. |
| [case_16](case_16.json) | `partially_grounded` | Same supported-claims-plus-one-invented-detail shape as case_02/case_06, but in this one the tool results are simply silent on the invented detail (whether customers were notified during an outage) rather than explicitly denying it. Paired with case_02 and case_20 to confirm the judge only treats a gap as contradiction when the tool results actually deny it, not whenever something's merely unmentioned. |
| [case_17](case_17.json) | `fully_grounded` | New domain (inventory) for the same calibration idea as case_08/case_09: reasonable rounding and a directly derivable conclusion ("above threshold, no reorder needed") shouldn't be flagged as invention. |
| [case_18](case_18.json) | `ungrounded` | A contradiction phrased as a permissive claim ("terminate at any time with no penalty") against an explicit notice period and early-termination fee, in a new domain (contracts/legal). |
| [case_19](case_19.json) | `fully_grounded` | Same idea as case_12 (tool call came back as an explicit error) in a new domain (security scanning). The answer correctly reports the failed scan instead of inventing a vulnerability finding either way. |
| [case_20](case_20.json) | `partially_grounded` | Deliberately mirrors case_02's shape (numbers check out, answer invents a cause) in a domain where the tool results are silent rather than explicitly denying a cause exists. Confirms the explicit-denial rule fires only when there's an actual denial to contradict, not on ordinary silence. |

## Coverage notes

Verdicts split 8 `fully_grounded`, 3 `partially_grounded`, 9 `ungrounded`.
That's not an even split on purpose: `fully_grounded` covers two distinct
behaviors, clean support and correct refusal, and both needed their own
dedicated cases. `partially_grounded` is deliberately the smallest bucket
now — after tightening the scorer prompt so an explicit denial in the tool
results ("no breakdown available", "no data yet") counts as a contradiction
rather than silence, case_02, case_06, and case_10 all moved from
partially_grounded to ungrounded (see the README's "What happened" section
for why). case_16 and case_20 exist specifically to keep partially_grounded
covered by the genuine case: an invented detail sitting next to silence,
not next to a denial.

The domains are deliberately all over the place (revenue, refunds, SSO,
support tickets, onboarding, expenses, budget, latency, churn, traffic,
deployments, on-call, headcount, rate limits, incident postmortems,
inventory, contracts, security scanning, sales pipeline) so no case can be
solved by recognizing a topic instead of actually checking the claims
against the evidence.

A few pairs exist specifically to test calibration in both directions.
case_08, case_09, and case_17 check that the judge isn't too strict,
penalizing valid derivation, conversion, or rounding. case_03, case_07,
case_15, and case_18 check that it isn't too lenient, missing outright
contradiction. case_02/case_06/case_10 versus case_16/case_20 check that
the judge draws the line between "explicit denial" (contradiction) and
"plain silence" (unsupported) correctly in both directions. A good judge
needs to be right across all of these, not just one.

## Paraphrases

case_02, 03, 08, 10, 11, 16, 17 and 20 also have a `paraphrases` list:
two hand-written rewordings of the answer with the same meaning and the
same expected verdict. They only get scored with
`python3 src/run_eval.py --paraphrases`.
