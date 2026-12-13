# Acceptance results

Run on 2026-12-13 with `claude-opus-5-5`, against the sample ledger.

| Criteria | Result | How it was checked |
| --- | --- | --- |
| AC1–AC6 loading and cleaning | Pass | Automated tests, including on the sample file |
| AC7–AC12 the six questions | Pass | Live answers against `scripts/reference_results.py` |
| AC13 two rewordings of each | Pass | 12 live rewordings give the same figures |
| AC14 what each answer shows | Pass | Automated tests and review of live answers |
| AC14a queries can be run again | Pass | All 20 live queries reproduced their table on a saved database |
| AC15 stated conversion rate | Pass | Live: rate applied and shown, next question back to 1.08 |
| AC16 declines | Pass | Live: profit margin and next year's revenue |
| AC17 clarifies | Pass | Live: "Who are our best customers?" |
| AC18 nothing from the file is sent | Pass | No customer name, email, account ID or invoice ID in 27 logged requests |
| AC19 failures keep the chat open | Pass | Automated tests with a stand-in model; no live outage tried |
| AC20 queries can't change or reach anything | Pass | Automated tests |

A follow-up question ("What's our MRR?", then "And for EMEA?") also worked.

## Limits of these results

- Each live question was asked once. The model's wording and SQL can differ
  between runs.
- The reference script and the app were written by the same author, so they
  would share any misreading of a rule.
- No top-five customer in the sample has a CSAT of 2 or lower, so flagging one
  was not seen on real data.
- The currency conversion deliberately differs from the written briefing, which
  still needs review.

## Running it again

```sh
uv run cloudnova-chat --save-db       # needed to re-run returned queries
uv run python scripts/acceptance.py   # billed to your Claude Console account
```
