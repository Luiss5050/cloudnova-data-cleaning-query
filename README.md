# CloudNova Data Cleaning Query

A project for cleaning and querying CloudNova data.

## Status

The first version is built and passes its acceptance criteria; see
[`specs/acceptance.md`](specs/acceptance.md) for results and their limits.
Requirements are in [`specs/spec.md`](specs/spec.md).

## Layout

| Path | Purpose |
| --- | --- |
| `docs/` | [Architecture diagram](docs/architecture.md) |
| `specs/` | Specification and build plan |
| `src/cloudnova_query/` | Application code: CloudNova rules, question answering, chat |
| `scripts/` | `reference_results.py`: independent answers to the example questions, written to `data/` |
| `tests/` | Automated tests; test rows are made up, and checks on the real file are skipped without it |
| `.gitignore` | Keeps secrets, local settings, dependencies and build output out of git |

## Evals

`evals/` holds a small set of cases, seeded from the stakeholder questions in the
business briefing, plus one that should be declined and one that should get a
clarifying question.

```sh
uv run python evals/run.py               # all cases; billed to your Claude account
uv run python evals/run.py --repeat 3    # several runs, to spot inconsistency
```

Each case prints PASS or FAIL with the reason, and the command exits with 1 if
any fail. Expected figures are calculated from your data file at run time by the
reference script. Cases are listed in `evals/cases.json`, and the pass rules are
in `evals/graders.py`. The top-accounts case checks names, order and revenue, not
the CSAT flag.

## Data

The source files live in `data/`, which is deliberately not committed:

- `cloudnova_invoices.csv`: the invoice ledger export
- `BUSINESS_CONTEXT.md.docx`: data dictionary, business rules and example questions

## Assumptions

### Plan names

Matching ignores case and surrounding spaces. The mapping was inferred from the
price per seat billed under each spelling.

| Values in the data | Plan | List price per seat per month (USD) |
| --- | --- | --- |
| `Starter`, `Start`, `Tier 1` | Starter | 49 |
| `Pro`, `Professional`, `Tier 2` | Pro | 99 |
| `Enterprise`, `ENT`, `Tier 3` | Enterprise | 299 |

### Customers and accounts

- `account_name` is the customer name, and a customer can have several accounts.
- Names are normalized by trimming, collapsing repeated spaces and ignoring case.
- Different suffixes mean different customers (`Acme Co` and `Acme Corp` are
  kept separate).
- Known conflict: 976 account IDs appear under more than one customer name.
  Customer-level results therefore group by name, not by `account_id`.

### Users

The app is for business stakeholders (finance, sales, leadership) who don't
write code. Answers are in plain language with a short note on how they were
worked out.

### Interface

The first version is a command-line chat.

### Technology

Python, with DuckDB storing the cleaned data and running SQL queries. Each
answer returns the SQL that produced it. The model is Claude Opus 5.5
(`claude-opus-5-5`) by default and can be changed in a setting.

### AI model and data privacy

The app uses a hosted Claude model that sees no data rows. It receives the
question, column definitions and business rules, and writes a query that runs
locally. Results are formatted locally. Whatever the user types in a question is
sent to the provider.

### Data files

The first version answers questions about the CloudNova invoice ledger only
(`cloudnova_invoices.csv`, or newer exports with the same columns). Support for
other files is planned later, so the CloudNova cleaning and business rules will
be kept separate from the question-answering part.

### Currency conversion

- USD = EUR amount ÷ 1.08, and USD = GBP amount ÷ 1.27.
- This **deviates from the briefing**, which says EUR→USD is 1.08 and GBP→USD is
  1.27 (that is, multiply). The billed amounts show local amounts were produced
  by multiplying the USD list price by those rates: a $49 seat appears as about
  EUR 52.9 or GBP 62.2. We assume the briefing is wrong.

### Duplicate invoices

- Exact duplicate rows are dropped (82 rows).
- Where one invoice ID has records with different statuses, the most final
  status wins: refunded > void > paid > failed > pending. This settles 16 real
  conflicts. The data has no timestamp or source column to show which record is
  newer.

### Active subscriptions (for MRR)

A subscription is the latest paid invoice for a customer account (customer name
plus `account_id`) that isn't marked churned, whatever the invoice's age. If
records for an account disagree on churn, the latest invoice's value applies.

### Dates

The rule applies to `signup_date` and `invoice_date`.

| Format | Read as |
| --- | --- |
| `2024-01-05`, `2024/01/05` | year, month, day |
| `Jan 5 2024` | month, day, year |
| `01/05/2024` (slashes) | month/day/year |
| `05-01-2024` (dashes) | day-month-year |

The slash and dash rules come from the data: values that can only be read one way
all follow them.

### Questions and answers

- "In 2024" and similar periods refer to the invoice date.
- Every answer also returns the query that produced it.
- An unclear question gets a short follow-up instead of a guess.
- Conversion rates default to 1.08 and 1.27; a question can state other rates.
- Out of scope: editing the data file, charts, forecasting, sign-in and a web
  interface.

The full requirements and acceptance criteria are in
[`specs/spec.md`](specs/spec.md).

## To do

- Have the currency conversion rule in the briefing reviewed.
- Check the invoices dated in the future with the data provider.

## Future improvements

- Provide an option to give the app an input file with a new data set, to clean
  and query instead of the file in `data/`. Today this is only possible for a
  newer export with the same columns, by setting `CLOUDNOVA_DATA_FILE`.
- Support data files other than the CloudNova invoice ledger.
- Ask the data provider to include a stable customer ID, in addition to or
  instead of the customer name.
- Ask the data provider why one account ID appears under several customer names.

## Getting started

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) installed.
On Windows: `winget install astral-sh.uv`.

`uv sync` installs everything else into a `.venv` folder in the project,
including Python 3.13 if you don't have it:

| Dependency | Used for |
| --- | --- |
| `duckdb` | Storing the cleaned data and running SQL queries |
| `anthropic` | Calling the Claude model |
| `pytest` (development only) | Running the tests |

DuckDB is a Python package that runs inside the app, so there is no separate
database or server to install. Exact versions are locked in `uv.lock`.

Answering questions will also need Claude API access (`ant auth login` or an
`ANTHROPIC_API_KEY` environment variable). Installing and testing don't.

```sh
uv sync          # install
uv run pytest    # run the tests
uv run cloudnova-chat    # start the chat, from the project folder
```

Settings are read from environment variables:

| Variable | Default |
| --- | --- |
| `CLOUDNOVA_DATA_FILE` | `data/cloudnova_invoices.csv` |
| `CLOUDNOVA_MODEL` | `claude-opus-5-5` |
| `CLOUDNOVA_LOG_FILE` | `logs/requests.jsonl` |

Every request sent to the model is written to the log file, which isn't
committed. If a request is declined by the model's safety checks, Anthropic may
retry it on another Claude model.

In the chat, type a question, follow up as needed, and type `exit` to leave.
Each answer shows the result, how it was worked out, any caveats and the SQL
query used.

### Running a returned query yourself

```sh
uv run cloudnova-chat --save-db
```

This saves the cleaned data and business measures to
`data/cloudnova_clean.duckdb` (beside the data file), without calling Claude.
The file contains customer data and isn't committed. Run it again after the CSV
changes. To run a query against it, replace the SQL below:

```sh
uv run python -c "import duckdb; print(duckdb.connect('data/cloudnova_clean.duckdb', read_only=True).sql('SELECT count(*) FROM invoices').fetchall())"
```

The DuckDB command-line tool can open the file too.
