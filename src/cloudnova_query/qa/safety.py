"""Run model-written queries without letting them change or reach anything (AC20).

Two independent barriers: the database has outside access switched off and its
configuration locked, and only a single SELECT statement is ever executed.
"""

import threading
from dataclasses import dataclass

import duckdb

MAX_ROWS = 200
TIMEOUT_SECONDS = 30.0


class QueryError(Exception):
    """A query was refused or failed."""


@dataclass(frozen=True)
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[tuple]
    truncated: bool


def lock_down(connection: duckdb.DuckDBPyConnection) -> None:
    """Cut off files and the network. It can't be undone on this connection."""
    connection.execute("SET enable_external_access = false")
    connection.execute("SET lock_configuration = true")


def run_query(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    max_rows: int = MAX_ROWS,
    timeout: float = TIMEOUT_SECONDS,
) -> QueryResult:
    try:
        statements = connection.extract_statements(sql)
    except duckdb.Error as error:
        raise QueryError(f"The query isn't valid SQL: {error}") from error
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise QueryError("Only a single SELECT query is allowed.")

    timer = threading.Timer(timeout, connection.interrupt)
    timer.start()
    try:
        cursor = connection.execute(statements[0])
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchmany(max_rows + 1)
    except duckdb.Error as error:
        raise QueryError(f"The query failed: {error}") from error
    finally:
        timer.cancel()
    return QueryResult(sql, columns, rows[:max_rows], len(rows) > max_rows)
