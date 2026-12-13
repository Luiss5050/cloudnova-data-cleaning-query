# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

A command-line chat that answers business users' questions about a messy invoice ledger: Claude writes DuckDB SQL, the app runs it locally and returns the answer with the query.

## Commands

```sh
uv sync                                  # install
uv run pytest                            # all tests (no API access needed)
uv run pytest tests/test_measures.py     # one file
uv run pytest -k test_mrr                # tests matching a name
uv run cloudnova-chat                    # the chat, from the project folder
uv run cloudnova-chat --save-db          # save cleaned data to data/cloudnova_clean.duckdb
uv run python scripts/reference_results.py   # expected answers, written to data/
uv run python scripts/acceptance.py q3 ac15  # live checks; no arguments runs all
uv run python evals/run.py refunds           # pass/fail eval cases; no arguments runs all
```

No linter or formatter is configured. Run Python through `uv run`.

The chat, `scripts/acceptance.py` and `evals/run.py` call the Claude API and are billed to the user (`ant auth login` or `ANTHROPIC_API_KEY`), so ask before running them.

## Architecture

One question flows: `chat/main.py` → `qa/assistant.py` → `qa/model.py` (Claude returns `query`, `clarify` or `decline` as structured JSON) → `qa/safety.py` (runs each SQL statement) → `cloudnova/caveats.py` + `chat/display.py`.

Data is rebuilt in memory on every start: `cloudnova/loader.py` reads the CSV, cleans each value (`cleaning.py`), removes duplicates, fills the `invoices` table and adds the views and table macros in `measures.py`.

`cloudnova/` holds everything specific to this ledger; `qa/` is meant to stay generic so other files can be supported later.

A business rule usually lives in several places that must agree:

- `cloudnova/measures.py` (or `cleaning.py`): the implementation. Money measures are table macros so that a stated conversion rate shows up in the returned SQL.
- `cloudnova/description.py`: the system prompt, which is all the model knows about tables, columns and rules. A test checks that measure columns are named there.
- `cloudnova/caveats.py`: notes the app adds itself. It finds rates and measures by matching names in the SQL, and flags rows by column names the prompt asks the model to use (`disputed_count`, `future_dated_count`). A new money macro must be added to its pattern.
- `scripts/reference_results.py`: a second, independent implementation used to check answers. Keep it free of imports from the app and of DuckDB.
- `evals/`: cases (`cases.json`) and pass rules (`graders.py`). Expected figures come from the reference script through `scripts/acceptance.py`, so no customer names are committed.
- `specs/spec.md`: the agreed rules and acceptance criteria (`AC` numbers in code and tests refer to it).

## Constraints

- **Privacy:** the model receives no data rows, query results or database error messages (errors can quote values). Every request is logged before it is sent.
- **Query safety:** only a single `SELECT` runs, on a connection locked against file and network access. `lock_down` can't be undone, and `Assistant` calls it, so load a fresh connection for each `Assistant`.
- **Conversion:** USD = local amount **÷** rate. This deliberately contradicts the source briefing; the README explains why. Don't "fix" it.
- **Data:** `data/` holds the ledger and business briefing and is never committed, nor are saved databases, logs or acceptance reports. Unit tests use made-up rows; `tests/test_sample_data.py` is skipped when the real file is absent.
- The model and file paths are settings (`config.py`, `CLOUDNOVA_*` environment variables).
