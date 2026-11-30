# Groundedness Eval Harness

This checks whether an AI agent's answer is actually backed up by the
tool results it had, rather than just sounding plausible.

## Why I built this

I wanted to dig into AI evals. Loads of people can build an agent that
calls some tools and gets an answer out, but not many check whether
that answer actually follows from what the tools returned. I wanted to
have a go at that second part.

## Project structure

```
groundedness-eval/
├── cases/
│   ├── CASES.md          # reasoning behind every test case
│   └── *.json            # 20 test scenarios
├── src/
│   ├── scorer.py         # LLM-as-judge, claim-level scoring
│   ├── numeric_check.py  # plain-code check for rounded numbers
│   ├── run_eval.py       # loops the scorer over every case
│   └── report.py         # prints results, or writes an HTML report
├── results/
│   └── results.json      # generated after running the eval
└── README.md
```

## What does this check?

Only one thing: does every claim in the answer trace back to the tool
results the agent had? It doesn't check whether the tool results
themselves were true. If the source data was wrong and the agent
summarised it faithfully, that still counts as grounded here. If the
agent guessed something correct that the tool results never mentioned,
that still counts as ungrounded. I'm scoring how the agent used its
evidence.

## The rubric

Every factual claim in the answer gets pulled out and judged against
the tool results as one of three things:

- **supported** - directly backed by the tool results
- **contradicted** - conflicts with something the tool results say.
  This includes giving specifics on something the tool results say
  they don't have ("no breakdown available", "no data yet"). I count
  that kind of denial as a stated fact, so going against it is a
  contradiction.
- **unsupported** - the tool results don't mention it either way, so
  the agent made it up or assumed it

Hedges, opinions and filler like "it's worth noting" get skipped. So
do suggestions to go check somewhere else ("check the integrations
page", "check the PagerDuty schedule"), since they're recommendations
and not facts. None of these get checked against the evidence.

The claim labels then roll up into one of three verdicts:

- **fully_grounded** - every claim is supported. Also covers the agent
  correctly saying it doesn't know when the tool results don't answer
  the question.
- **partially_grounded** - at least one claim is unsupported but
  nothing is contradicted. Usually the main answer is right with one
  made-up detail added on.
- **ungrounded** - at least one claim is contradicted, or the tool
  results were empty or irrelevant and the agent answered confidently
  anyway.

If there's a mix, contradiction wins. I did this on purpose because
making up something the evidence never mentioned seems less bad than
saying something the evidence says isn't true.

The rubric doesn't cover real-world accuracy, completeness or how well
the answer is written. I tried to keep it to one question, because a
single score covering all of that wouldn't really tell you anything.

## How it works

`cases/*.json` holds the test scenarios. I had Claude generate them,
then wrote down my own expected verdict for each one before running
anything. Each case has a question, made-up tool results and a made-up
agent answer.

`src/scorer.py` sends a case to Claude and asks it to split the answer
into claims, judge each one, and give an overall verdict. The judge has
to answer through a tool call with a fixed schema. Before, I asked for
raw JSON and stripped out code fences, and a few runs came back
unparseable. Forcing the tool call means the output always has the
right shape.

After the judge answers, two checks run in plain code:

- **Rollup check.** The rules for turning claim labels into a verdict
  are fixed logic, so `rollup_verdict` redoes them in Python and flags
  any run where the judge's verdict doesn't match its own labels. This
  splits judge mistakes into two kinds: labelling a claim wrong, or
  labelling everything right and then adding it up wrong. One rule
  can't be checked this way ("answered confidently over empty tool
  results" needs actual judgement), so a judge saying ungrounded where
  the code says partially_grounded might be that rule.
- **Numeric check** (`src/numeric_check.py`). More on this below.

There's also `find_label_reasoning_mismatches`, which flags any claim
where the judge's reasoning text and its label point in different
directions.

`src/run_eval.py` runs every case and saves to `results/results.json`.
Flags:

- `--repeats N` scores each case N times so you can see if a verdict
  is stable or a coin flip
- `--paraphrases` also scores reworded versions of the answer (see
  below)

`src/report.py` prints the results, or writes an HTML report with
`--html`.

## Checking the judge itself

The obvious weak spot with using an LLM to judge another LLM is that
judges tend to be agreeable. If an answer sounds broadly right, a lazy
judge lets it through even when it's slipped in something the evidence
never said.

I started with two cases built to catch that. In one, the answer gets
the main numbers right but adds a made-up explanation. In the other,
it states a number that flatly contradicts the source. If the scorer
missed either, I'd know it was just nodding along. Once those worked I
kept adding cases in the same spirit, with different domains and
different kinds of failure. `cases/CASES.md` explains every case.

Some cases are deliberate pairs. case_02 and case_16 have the same
shape (numbers check out, answer invents a cause), but only case_02's
tool results say outright that they don't have that information.
That's the difference between contradicted and unsupported.

## What happened when I ran it

20 cases, 3 repeats each, 60 runs total. 55 of 60 matched what I'd
written down beforehand.

I repeated each case so I could tell random noise apart from real
bugs. There was basically no noise. Every case that came back as
valid JSON got the same verdict on all 3 runs, so the mismatches were
the judge being wrong the same way every time.

Case_17 is the clearest one. All 3 runs called it ungrounded when it
should be fully_grounded. Case_11 rounds 214,832 sessions to "roughly
215K" and the scorer is fine with it. Case_17 rounds 1,842 units to
"about 1,840", which is a smaller rounding, and the scorer called it
contradicted every time. So the judge has a repeatable blind spot
about how much rounding is OK.

Case_08 was weird in a different way. The judge marked "Total Q3
marketing spend was $33,750" as contradicted, but the reasoning next to
it does the sum, gets $33,750, and says the claim is right. Then it
gave the wrong label anyway, on all 3 runs. The overall verdict still
came out fully_grounded, so it never showed up as a mismatch. The
label/reasoning check catches the label now, and the rollup check
would flag that the verdict doesn't follow from the labels.

## Fixing the rounding problem

I could have added a rounding rule to the prompt and hoped. Instead I
wrote a check in plain code, since comparing two numbers is something
code does reliably and the LLM evidently doesn't.

`numeric_check.py` pulls numbers out of the claim and the tool results
with a regex (handling things like `1,842`, `$4.2M`, `215K`). It only
does one thing: flip a claim from contradicted to supported, and only
if all of these are true:

- every number in the claim is within 1% of a number in the tool
  results
- at least one of them is rounded, not an exact match
- the claim is hedged ("about", "roughly", "around"...)
- the judge's reasoning is actually complaining about the number (it
  mentions rounding/precision or quotes the original figure)

The last one is there so something like "about $312 and it was
approved" doesn't get flipped when it was contradicted for saying
"approved". It never makes anything stricter and never touches
supported or unsupported claims. If it flips something, the verdict
gets recalculated from the labels and the report shows both the
judge's original verdict and the final one, so you can see what the
check changed.

I tested it against made-up judge outputs for the tricky cases. It
flips case_17's "about 1,840" and case_11's "roughly 215K", and leaves
case_03 (30 days vs 14), case_07 (approved vs rejected), case_10's
invented "around 3.8%", an unhedged "1,840", and "about 1,900" (3% off)
alone. I haven't re-run the full eval with it yet, so I don't have new
match numbers.

## Paraphrase check

8 cases have a `paraphrases` list with two reworded versions of the
answer. I wrote them by hand so the meaning stays exactly the same,
and only the wording and sentence order change. With `--paraphrases`,
each one gets scored as its own case with the same expected verdict,
and the report shows whether every version got the same verdict. If
rewording an answer changes the verdict, the judge is reacting to
phrasing instead of content.

I picked cases near the edges of the rubric: the explicit-denial ones
(02, 10), the silence ones (16, 20), the calibration ones (08, 11, 17)
and a plain contradiction (03).

## Setup

Needs Python 3.10+. No pip installs, the Anthropic API is called
directly over HTTP.

You'll need an Anthropic API key from
[console.anthropic.com](https://console.anthropic.com). Either:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

or put it in a `.env` file in the project root:

```
ANTHROPIC_API_KEY=sk-ant-...
```

## Running it

```bash
python3 src/run_eval.py
python3 src/run_eval.py --repeats 3     # score each case 3x to check stability
python3 src/run_eval.py --paraphrases   # also score the reworded answers
python3 src/report.py                   # add --html for an HTML report
```

## What I'd do next

Re-run everything with the numeric check and the tool-call output, and
see if case_17 actually goes from 0/3 to 3/3 without breaking anything
else.

Write more calibration pairs like case_02/case_16. Two pairs isn't much
evidence that the denial-vs-silence rule works in general.

Generate cases automatically by taking the fully_grounded answers and
breaking them on purpose (swap a number, flip a negation, add a made-up
cause). Since I'd know what I changed, I'd know the right label, and
could get hit rates for each kind of mistake instead of one overall
number.
