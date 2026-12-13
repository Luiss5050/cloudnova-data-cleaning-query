# Specification: CloudNova invoice question-answering

A command-line chat that answers natural-language questions about the CloudNova
invoice ledger.

## Users

Business stakeholders in finance, sales and leadership who don't write code.
They need a plain answer and a short explanation of how it was worked out.

## Features

### F1. Load and check the data

- Reads `data/cloudnova_invoices.csv`, or a newer export with the same columns.
- Never changes the source file.

### F2. Clean the data

| Area | Rule |
| --- | --- |
| Plan | Ignore case and surrounding spaces. `Starter`, `Start`, `Tier 1` → Starter. `Pro`, `Professional`, `Tier 2` → Pro. `Enterprise`, `ENT`, `Tier 3` → Enterprise |
| Status | `paid`, `complete`, `completed`, `success` → paid. `pending`, `in_review`, `awaiting` → pending. `failed`, `declined`, `error` → failed. `refunded`, `refund`, `charged_back` → refunded. `void`, `cancelled`, `canceled` → void. Ignore case |
| Billing cycle | `monthly` → monthly. `annual`, `annually`, `yearly` → annual |
| Churned | `true`, `yes`, `1`, `y` → yes. `false`, `no`, `0`, `n` → no. Ignore case |
| Payment method | Ignore case. `credit_card`, `Credit Card` → credit_card. `ACH` → ach. `wire`, `Wire Transfer` → wire. `invoice` → invoice |
| Amount | Remove currency symbols, codes and thousands separators. Keep the sign |
| Dates | `YYYY-MM-DD` and `YYYY/MM/DD`; `Mon D YYYY`; slashes are `MM/DD/YYYY`; dashes are `DD-MM-YYYY` |
| Customer name | Trim, collapse repeated spaces, ignore case. Different suffixes are different customers |
| Duplicates | Drop exact copies. For one invoice ID with different statuses, keep refunded > void > paid > failed > pending |
| Blanks | Leave blank and leave out of calculations that need the value. Never fill in |
| Emails | Read `_at_` as `@` |
| Unknown values | A value no rule covers is reported, not guessed |

### F3. Calculate with the business rules

- **Currency:** USD = EUR ÷ 1.08 and GBP ÷ 1.27. This deliberately differs from
  the briefing (see the README). A user can state other rates in a question;
  they apply to that question only.
- **List price per seat per month (USD):** Starter 49, Pro 99, Enterprise 299.
- **Recognized revenue:** paid amounts plus refunded amounts (which are
  negative). Pending, failed and void are excluded.
- **Refunds given back:** total of refunded amounts, shown as a positive figure.
- **Pending and failed exposure:** invoice count and total amount, shown for each
  status and combined.
- **Customer account:** customer name plus `account_id`.
- **Customer:** normalized customer name. "Top customers" or "top accounts"
  rankings group by customer, and the answer says so.
- **Active subscription:** the latest paid invoice of a customer account that
  isn't churned. Churn comes from the account's latest invoice of any status.
- **MRR:** list price × seats × (1 − discount ÷ 100), over active subscriptions.
- **Average MRR per account:** MRR of a group ÷ its active accounts.
- **Churn rate by plan:** churned accounts ÷ all accounts, using each account's
  latest invoice for both plan and churn.
- **Customer CSAT:** the score on the customer's latest invoice that has one.
- **Latest invoice:** latest invoice date; ties go to the highest invoice ID.
- **Years and periods:** refer to the invoice date.
- **Future-dated invoices:** included, and answers that count them say so.

### F4. Ask questions in a command-line chat

- The user types a question and can ask more until they exit.
- A follow-up can build on the previous question ("and for EMEA?").
- An unclear question gets a short clarifying question instead of a guess.
- A question the data can't answer is declined with the reason.

### F5. Explain each answer

Every answer shows the figure or table, the rules and filters used, the number of
invoices or accounts counted, any conversion rates applied, and relevant caveats
(for example, disputed duplicates or blank CSAT scores).

Every answer also returns the query used to produce it:

- It is the exact query that was run, not a description or a rewrite of it.
- It can be run again on the cleaned data to get the same figures.
- The business rules applied to that answer, including any conversion rate, can
  be traced in the query or in the named cleaned fields it uses.
- If several queries were needed, all are shown in order.
- Clarifying questions and declined questions show no query.

### F6. Keep data private

A hosted Claude model turns questions into queries that run locally. It receives
the question, earlier questions in the session, column definitions and business
rules. It receives no data rows and no query results. Results are formatted
locally.

## Out of scope

- Editing or writing back to the data file
- Charts
- Forecasting
- Sign-in and user accounts
- A web or graphical interface
- Files with different columns (planned later, so CloudNova rules are kept
  separate from the question-answering part)
- A model running on the user's own computer

## Acceptance criteria

### Data loading and cleaning

- **AC1.** Loading the sample file reads 5,125 rows, drops 82 exact copies and
  ends with 5,000 invoices with unique IDs.
- **AC2.** 16 invoice IDs are reported as having conflicting statuses, and each
  keeps the status given by the precedence rule.
- **AC3.** On the sample file, every plan, status, billing cycle, churn value,
  amount and date is converted, with no unknown values.
- **AC4.** Test cases cover every variant listed in F2, including
  `01/05/2024` → 5 January 2024 and `05-01-2024` → 5 January 2024.
- **AC5.** A file with a missing or extra column is rejected with a message
  naming the column.
- **AC6.** The source file is byte-for-byte unchanged after a session.

### Answers

Reference results are calculated independently of the app, directly from the
rules above, and reviewed before acceptance. Counts must match exactly; money
within USD 1; percentages within 0.1 of a point.

- **AC7.** "What was our total recognized revenue in USD for paid invoices in
  2024?" matches the reference result.
- **AC8.** "Which region has the highest average MRR per account?" names the same
  region and figure as the reference.
- **AC9.** "How much have we given back in refunds?" matches the reference.
- **AC10.** "What's the churn rate among Enterprise accounts vs Starter?" matches
  both reference rates.
- **AC11.** "List the top 5 accounts by revenue, and flag any with CSAT ≤ 2."
  matches the reference names, order, amounts and flags.
- **AC12.** "How many invoices are stuck in pending/failed and what's the exposed
  $?" matches the reference counts and totals.
- **AC13.** Two rewordings of each question in AC7–AC12 give the same figures.

### Behavior

- **AC14.** Every answer to AC7–AC12 includes the items listed in F5.
- **AC14a.** Every answer with a figure or table shows its query. Running that
  query on the same cleaned data gives the same result.
- **AC15.** Asking with a stated rate (for example, "use 1.10 for EUR") changes
  EUR figures accordingly, shows that rate, and the next question uses 1.08 again.
- **AC16.** Questions the data can't answer (for example, "What's our profit
  margin?" or "What will revenue be next year?") are declined with a reason, with
  no figure given.
- **AC17.** An ambiguous question (for example, "Who are our best customers?")
  gets a clarifying question before any figure.
- **AC18.** A captured log of requests sent to the model contains no data rows,
  query results, customer names or emails from the file, apart from any the user
  typed.
- **AC19.** If the model can't be reached or returns a query that fails, the chat
  shows a plain message and stays open.
- **AC20.** A model-written query can't change files or reach the network.

## Technology

- Python.
- DuckDB holds the cleaned data in a local table and runs the queries.
- Queries are SQL, and that SQL is what each answer returns. Money is stored as
  an exact decimal type.
- The model is Claude Opus 5.5 (`claude-opus-5-5`) by default. The model name is
  a setting that can be changed without editing code.
- API credentials come from the user's environment or sign-in and are never
  committed.

## Notes

- The sample has invoices dated as late as July 2027. They are treated as valid,
  and answers that include future-dated invoices say so.
