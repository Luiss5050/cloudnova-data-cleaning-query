"""Notes the app adds to an answer itself, without relying on the model (spec F5)."""

import re

from cloudnova_query.cloudnova.measures import EUR_RATE, GBP_RATE
from cloudnova_query.qa.safety import MAX_ROWS, QueryResult

_MONEY_CALL = re.compile(
    r"\b(?:invoices_usd|recognized_revenue|refunds|pending_and_failed|customer_revenue)"
    r"\s*\(([^()]*)\)",
    re.IGNORECASE,
)


def _rates(sql: str) -> list[str]:
    applied = []
    for arguments in _MONEY_CALL.findall(sql):
        stated = {
            name.lower(): value
            for name, value in re.findall(r"(eur_rate|gbp_rate)\s*:=\s*([\d.]+)", arguments, re.I)
        }
        text = (
            f"EUR {stated.get('eur_rate', EUR_RATE)}, GBP {stated.get('gbp_rate', GBP_RATE)}"
        )
        if text not in applied:
            applied.append(text)
    return applied


def _flagged(result: QueryResult, column: str) -> bool:
    names = [name.lower() for name in result.columns]
    return column in names and any(row[names.index(column)] for row in result.rows)


def notes(results: list[QueryResult]) -> list[str]:
    found = []
    rates = list(dict.fromkeys(rate for result in results for rate in _rates(result.sql)))
    if rates:
        found.append(f"Conversion to USD (local amount divided by rate): {'; '.join(rates)}.")
    if any("active_subscriptions" in result.sql.lower() for result in results):
        found.append(
            "An active subscription is the latest paid invoice of a customer account that "
            "isn't churned, however old. MRR uses list price, seats and discount."
        )
    if any(_flagged(result, "disputed_count") for result in results):
        found.append(
            "Includes invoices whose source records disagreed about the status; the most "
            "final status was used."
        )
    if any(_flagged(result, "future_dated_count") for result in results):
        found.append("Includes invoices dated in the future.")
    if any(
        "csat_score" in result.columns
        and any(row[result.columns.index("csat_score")] is None for row in result.rows)
        for result in results
    ):
        found.append("A blank CSAT score means none has been given.")
    if any(result.truncated for result in results):
        found.append(f"Only the first {MAX_ROWS} rows of a long result are shown.")
    return found
