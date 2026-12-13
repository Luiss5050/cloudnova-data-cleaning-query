# Architecture

How data gets from the raw ledger export to an answer.

```mermaid
flowchart TB
    csv[("data/cloudnova_invoices.csv<br/>raw ledger export, read only")]
    briefing["Business briefing<br/>pricing, revenue and status rules"]

    subgraph load["1. Load and clean (at every start)"]
        direction TB
        columns["Check columns<br/>loader.py"]
        clean["Clean each value<br/>cleaning.py"]
        dedupe["Drop exact copies,<br/>resolve disputed statuses<br/>loader.py"]
        columns --> clean --> dedupe
    end

    subgraph store["2. Store (DuckDB)"]
        direction TB
        table[("invoices table")]
        measures["Views and table macros<br/>revenue, refunds, MRR, churn, CSAT<br/>measures.py"]
        table --> measures
    end

    saved[("data/cloudnova_clean.duckdb<br/>only with --save-db")]

    subgraph ask["3. Question and answer"]
        direction TB
        user(["Business user"])
        chat["Command-line chat<br/>chat/main.py"]
        assistant["Keep the conversation<br/>qa/assistant.py"]
        model["Build and log the request<br/>qa/model.py"]
        safety["Run a single SELECT,<br/>files and network locked<br/>qa/safety.py"]
        output["Result, explanation, notes and SQL<br/>caveats.py, chat/display.py"]

        user -- question --> chat
        chat --> assistant
        assistant --> model
        assistant -- SQL --> safety
        safety -- rows --> output
        output -- answer --> user
    end

    claude{{"Claude API<br/>hosted model"}}
    log[("logs/requests.jsonl")]
    prompt["Column descriptions and rules<br/>description.py"]

    csv --> columns
    briefing -. "rules written into the code" .-> clean
    briefing -.-> measures
    briefing -.-> prompt
    dedupe --> table
    measures -- "--save-db" --> saved
    safety <--> measures

    prompt --> model
    model -- "request: rules, questions,<br/>earlier replies" --> claude
    claude -- "query, clarify or decline" --> model
    model --> log
    model -- reply --> assistant
    assistant -- "clarify, decline or error" --> output
```

## Stages

1. **Load and clean.** The CSV is checked and cleaned in Python. It is never
   changed.
2. **Store.** The cleaned invoices go into an in-memory DuckDB table, and the
   business measures are defined on top of it.
3. **Question and answer.** Claude turns a question into SQL, which runs on your
   computer. Every answer includes the SQL.

## Boundaries

- Only the request to the Claude API leaves your computer. It contains no data
  rows, query results or database errors, but it does contain what the user
  typed.
- The business briefing isn't read by the app. Its rules, with the agreed
  changes listed in the [README](../README.md), are written into the code.

## Checking the answers

Separate from the running app:

```mermaid
flowchart LR
    csv[("Raw CSV")] --> reference["scripts/reference_results.py<br/>independent calculation"]
    reference --> graders["Expected figures"]
    app["Live answers from the app"] --> check{"Match?"}
    graders --> check
    check --> result["evals/run.py: PASS or FAIL<br/>scripts/acceptance.py: PASS or CHECK"]
```
