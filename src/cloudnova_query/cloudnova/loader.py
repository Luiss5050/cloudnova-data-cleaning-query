"""Read the invoice ledger, clean it and store it in DuckDB (spec F1 and F2).

The source file is only ever opened for reading.
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from cloudnova_query.cloudnova import cleaning
from cloudnova_query.cloudnova.measures import define_measures

# Highest first: the most final status wins.
STATUS_PRECEDENCE = ("refunded", "void", "paid", "failed", "pending")

# Source column -> how to clean it. `amount` also needs the row's currency.
PARSERS = {
    "invoice_id": cleaning.text,
    "account_id": cleaning.text,
    "account_name": cleaning.text,
    "contact_email": cleaning.email,
    "region": cleaning.region,
    "industry": cleaning.text,
    "plan": cleaning.plan,
    "billing_cycle": cleaning.billing_cycle,
    "seats": cleaning.integer,
    "currency": cleaning.currency,
    "amount": cleaning.amount,
    "discount_pct": lambda value: cleaning.integer(value, 0, 100),
    "status": cleaning.status,
    "payment_method": cleaning.payment_method,
    "signup_date": cleaning.date,
    "invoice_date": cleaning.date,
    "churned": cleaning.churned,
    "csat_score": lambda value: cleaning.integer(value, 1, 5),
    "support_tickets": cleaning.integer,
}

# Table column -> DuckDB type. `account_name` is stored as `customer_name`.
TABLE_COLUMNS = {
    "invoice_id": "VARCHAR",
    "account_id": "VARCHAR",
    "customer_name": "VARCHAR",
    "contact_email": "VARCHAR",
    "region": "VARCHAR",
    "industry": "VARCHAR",
    "plan": "VARCHAR",
    "billing_cycle": "VARCHAR",
    "seats": "INTEGER",
    "currency": "VARCHAR",
    "amount": "DECIMAL(14,2)",
    "discount_pct": "INTEGER",
    "status": "VARCHAR",
    "payment_method": "VARCHAR",
    "signup_date": "DATE",
    "invoice_date": "DATE",
    "churned": "BOOLEAN",
    "csat_score": "INTEGER",
    "support_tickets": "INTEGER",
    "status_conflict": "BOOLEAN",
}


class DataFileError(Exception):
    """The file can't be used. The message is meant for the user."""


@dataclass(frozen=True)
class UnknownValue:
    line: int
    column: str
    value: str


@dataclass
class LoadReport:
    rows_read: int = 0
    exact_copies_dropped: int = 0
    invoices: int = 0
    status_conflicts: list[str] = field(default_factory=list)
    # Invoice IDs whose records differ in more than status: no rule covers these.
    other_conflicts: list[str] = field(default_factory=list)
    unknown_values: list[UnknownValue] = field(default_factory=list)


def read_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    """Return (line number, raw row) pairs after checking the columns."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, [])
            _check_columns(header)
            rows = []
            for values in reader:
                if not values:
                    continue
                if len(values) != len(header):
                    raise DataFileError(
                        f"Line {reader.line_num} has {len(values)} values; expected {len(header)}."
                    )
                rows.append((reader.line_num, dict(zip(header, values))))
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise DataFileError(f"Can't read {path}: {error}") from error
    return rows


def _check_columns(header: list[str]) -> None:
    missing = [name for name in PARSERS if name not in header]
    extra = [name for name in header if name not in PARSERS]
    repeated = sorted({name for name in header if header.count(name) > 1})
    problems = [
        f"{label} column(s): {', '.join(repr(name) for name in names)}"
        for label, names in (("missing", missing), ("unexpected", extra), ("repeated", repeated))
        if names
    ]
    if problems:
        raise DataFileError(f"The file doesn't match the invoice ledger: {'; '.join(problems)}.")


def clean_row(line: int, raw: dict[str, str], unknown: list[UnknownValue]) -> dict:
    clean = {}
    # `currency` comes before `amount` in PARSERS, so it is already cleaned.
    for column, parse in PARSERS.items():
        try:
            if column == "amount":
                clean[column] = parse(raw[column], clean["currency"])
            else:
                clean[column] = parse(raw[column])
        except ValueError:
            clean[column] = None
            unknown.append(UnknownValue(line, column, raw[column]))
    clean["customer_name"] = clean.pop("account_name")
    return clean


def clean_rows(rows: list[tuple[int, dict[str, str]]]) -> tuple[list[dict], LoadReport]:
    report = LoadReport(rows_read=len(rows))
    seen = set()
    spellings: dict[str, str] = {}
    by_id: dict[object, list[dict]] = {}

    for line, raw in rows:
        key = tuple(raw[column] for column in PARSERS)
        if key in seen:
            report.exact_copies_dropped += 1
            continue
        seen.add(key)

        clean = clean_row(line, raw, report.unknown_values)
        name = clean["customer_name"]
        if name:
            # Names that differ only in case share the first spelling seen.
            clean["customer_name"] = spellings.setdefault(name.casefold(), name)
        if clean["invoice_id"] is None:
            report.unknown_values.append(UnknownValue(line, "invoice_id", raw["invoice_id"]))
        # A row without an ID can't be matched to any other row.
        by_id.setdefault(clean["invoice_id"] or ("line", line), []).append(clean)

    invoices = []
    for invoice_id, records in by_id.items():
        winner = min(records, key=_precedence)
        conflict = len({record["status"] for record in records}) > 1
        if conflict:
            report.status_conflicts.append(invoice_id)
        rest = {tuple(v for k, v in record.items() if k != "status") for record in records}
        if len(rest) > 1:
            report.other_conflicts.append(invoice_id)
        invoices.append({**winner, "status_conflict": conflict})

    report.invoices = len(invoices)
    return invoices, report


def _precedence(record: dict) -> int:
    status = record["status"]
    return STATUS_PRECEDENCE.index(status) if status else len(STATUS_PRECEDENCE)


def store(invoices: list[dict], database: str = ":memory:") -> duckdb.DuckDBPyConnection:
    """Put the cleaned invoices in an `invoices` table, in memory unless told otherwise."""
    connection = duckdb.connect(database)
    columns = ", ".join(f"{name} {kind}" for name, kind in TABLE_COLUMNS.items())
    connection.execute(f"CREATE TABLE invoices ({columns})")
    one_row = f"({', '.join('?' * len(TABLE_COLUMNS))})"
    for start in range(0, len(invoices), 500):
        batch = invoices[start : start + 500]
        connection.execute(
            f"INSERT INTO invoices VALUES {', '.join([one_row] * len(batch))}",
            [invoice[name] for invoice in batch for name in TABLE_COLUMNS],
        )
    return connection


def load(path: Path) -> tuple[duckdb.DuckDBPyConnection, LoadReport]:
    invoices, report = clean_rows(read_rows(path))
    connection = store(invoices)
    define_measures(connection)
    return connection, report


def save(path: Path, target: Path) -> LoadReport:
    """Write the cleaned data and the measures to a database file (spec AC14a).

    The file holds customer data, so keep it out of the repository.
    """
    invoices, report = clean_rows(read_rows(path))
    # Built beside the target, so that a failure leaves any earlier copy intact.
    partial = target.with_name(target.name + ".partial")
    try:
        partial.unlink(missing_ok=True)
        connection = store(invoices, str(partial))
        try:
            define_measures(connection)
        finally:
            connection.close()
        partial.replace(target)
    except (OSError, duckdb.Error) as error:
        raise DataFileError(f"Can't save {target}: {error}") from error
    return report
