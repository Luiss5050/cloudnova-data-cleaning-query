"""Turn an answer into the text shown in the terminal."""

from decimal import Decimal

from cloudnova_query.qa.assistant import Answer
from cloudnova_query.qa.safety import QueryResult


def value_text(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    # Whole numbers are left alone, so that years don't turn into "2,024".
    if isinstance(value, (Decimal, float)):
        return f"{value:,.2f}"
    return str(value)


def table(result: QueryResult) -> str:
    if not result.rows:
        return "No matching records."
    cells = [[value_text(value) for value in row] for row in result.rows]
    widths = [
        max(len(name), *(len(row[i]) for row in cells)) for i, name in enumerate(result.columns)
    ]
    numeric = [
        all(isinstance(row[i], (int, float, Decimal, type(None))) for row in result.rows)
        for i in range(len(result.columns))
    ]

    def line(values):
        return "  ".join(
            text.rjust(width) if right else text.ljust(width)
            for text, width, right in zip(values, widths, numeric)
        ).rstrip()

    rule = "  ".join("-" * width for width in widths)
    return "\n".join([line(result.columns), rule, *(line(row) for row in cells)])


def render(answer: Answer, notes: list[str]) -> str:
    if answer.kind == "error":
        return f"Sorry, that didn't work. {answer.message}"
    if answer.kind != "query":
        return answer.message

    parts = [f"{title}\n\n{table(result)}" for title, result in answer.results]
    parts.append(f"How this was worked out\n{answer.message}")
    if notes:
        parts.append("Notes\n" + "\n".join(f"- {note}" for note in notes))
    heading = "Query used" if len(answer.results) == 1 else "Queries used, in order"
    queries = "\n\n".join(f"{result.sql.strip().rstrip(';')};" for _, result in answer.results)
    parts.append(f"{heading}\n{queries}")
    return "\n\n".join(parts)
