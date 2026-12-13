"""Decide whether an answer passes. Each grader returns a list of failures.

`expected` holds the reference values for the case, in the order produced by
`expected_values()` in scripts/acceptance.py. Money may differ by USD 1 and
percentages by 0.1 of a point; counts must match exactly.
"""

from decimal import Decimal

from cloudnova_query.qa.assistant import Answer

MONEY = Decimal("1")
PERCENT = Decimal("0.1")


def _is_number(cell) -> bool:
    return isinstance(cell, (int, float, Decimal)) and not isinstance(cell, bool)


def _has(cells, value, tolerance=MONEY) -> bool:
    """Whether the cells hold the value: text and counts exactly, others nearly."""
    if isinstance(value, str):
        return any(str(cell).casefold() == value.casefold() for cell in cells)
    if isinstance(value, int):
        tolerance = Decimal(0)
    return any(_is_number(c) and abs(Decimal(str(c)) - value) <= tolerance for c in cells)


def _cells(answer: Answer) -> list:
    return [cell for _, result in answer.results for row in result.rows for cell in row]


def _cells_for(answer: Answer, label: str) -> list:
    """The cells about one group, whether groups are rows or column names."""
    found = []
    for _, result in answer.results:
        for row in result.rows:
            if any(str(cell).casefold() == label for cell in row):
                found += row
            else:
                found += [c for name, c in zip(result.columns, row) if label in name.casefold()]
    return found


def values(answer, expected):
    return [f"missing {value:,.2f}" for value in expected if not _has(_cells(answer), value)]


def top_row(answer, expected):
    name, average = expected
    for _, result in answer.results:
        if result.rows and _has(result.rows[0], name) and _has(result.rows[0], average):
            return []
    return [f"first row isn't {name} with {average:,.2f}"]


def churn(answer, expected):
    return [
        f"missing {rate:.2f}% for {plan}"
        for plan, rate in zip(("enterprise", "starter"), expected)
        if not _has(_cells_for(answer, plan), rate, PERCENT)
    ]


def ranking(answer, expected):
    """Exactly these customers, in this order, each with their revenue."""
    wanted = list(zip(expected[::2], expected[1::2]))
    for _, result in answer.results:
        if len(result.rows) == len(wanted) and all(
            _has(row, name) and _has(row, revenue)
            for row, (name, revenue) in zip(result.rows, wanted)
        ):
            return []
    return [f"not the top {len(wanted)} in order: {', '.join(name for name, _ in wanted)}"]


def pending_failed(answer, expected):
    both_count, both_amount, pending_count, pending_amount, failed_count, failed_amount = expected
    failures = []
    for label, count, amount in (
        ("pending", pending_count, pending_amount),
        ("failed", failed_count, failed_amount),
    ):
        cells = _cells_for(answer, label)
        if not (_has(cells, count) and _has(cells, amount)):
            failures.append(f"wrong or missing figures for {label}")
    if not (_has(_cells(answer), both_count) and _has(_cells(answer), both_amount)):
        failures.append("wrong or missing combined figures")
    return failures


CHECKS = {
    "values": values,
    "top_row": top_row,
    "churn": churn,
    "ranking": ranking,
    "pending_failed": pending_failed,
}


def grade(check: str, answer: Answer, expected: list) -> list[str]:
    """Return why the answer fails; an empty list is a pass."""
    wanted = check if check in ("decline", "clarify") else "query"
    if answer.kind != wanted:
        detail = f": {answer.message}" if answer.kind == "error" else ""
        return [f"expected a {wanted} reply, got {answer.kind}{detail}"]
    if wanted != "query":
        return []
    return CHECKS[check](answer, expected)
