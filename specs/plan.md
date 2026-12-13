# Build plan

Implements [`spec.md`](spec.md). Each step ends with its checks passing before
the next one starts. AC numbers refer to the spec's acceptance criteria.

## 1. Set up the project

- Python project with dependencies for DuckDB, the Anthropic SDK and a test
  runner.
- Separate parts so other files can be supported later:
  - **CloudNova rules:** cleaning, business definitions and table descriptions.
  - **Question answering:** model calls, query safety, running queries.
  - **Chat:** input and output in the command line.
- Settings for the data file path and model name.
- Tests use small made-up rows, never rows copied from `data/`.

**Done when:** an empty test run passes on a fresh install.

## 2. Load and clean the data

- Check the columns and reject a file that doesn't match.
- Apply the F2 rules and remove duplicates.
- Store the result in DuckDB, with money as exact decimals.
- Keep a record of dropped copies, conflicting IDs and unknown values.

**Done when:** AC1–AC6 pass.

## 3. Define the business measures

- Build named database views and table macros (for those that take rates) for recognized revenue, refunds, pending and failed
  exposure, active subscriptions and MRR, churn and CSAT.
- Make conversion rates a parameter with defaults of 1.08 and 1.27.
- Test each view on made-up rows with known answers.

**Done when:** every F3 rule has a passing test.

## 4. Produce reference results

- Calculate the answers to the six questions with a separate script that reads
  the CSV directly and shares no code with steps 2 and 3.
- Save them in `data/`, so customer names aren't committed.

**Done when:** you have reviewed and accepted the figures.

## 5. Turn questions into queries

- Send the model the question, earlier questions and queries, the view and
  column descriptions, and the rules. Send no rows or results.
- The model returns one of: a query, a clarifying question, or a reason for
  declining.
- Run queries with writing and outside file and network access turned off.
- Log every request so that what was sent can be checked.

**Done when:** AC18 and AC20 pass, and tests with a stand-in model cover each of
the three kinds of reply.

## 6. Build the chat

- Show the answer, how it was worked out, caveats and the query.
- Handle follow-ups, stated conversion rates, errors and exit.

**Done when:** AC14–AC17 and AC19 pass.

## 7. Accept

- Run the six questions and their rewordings against the reference results
  (AC7–AC13).
- Add setup and usage instructions to the README.

**Done when:** all acceptance criteria pass, or each failure is documented.

## What you need to provide

- Claude API access (`ant auth login` or an API key), needed from step 5.
- A review of the reference results in step 4.

## Risks

| Risk | Handling |
| --- | --- |
| The model writes a plausible but wrong query | Named views carry the business rules; the query is shown; acceptance tests compare figures |
| Reference and app share the same wrong assumption | The script catches calculation errors only; review the rules and figures yourself |
| The briefing's conversion rule turns out to be right | The conversion is defined in one place and easy to change |
