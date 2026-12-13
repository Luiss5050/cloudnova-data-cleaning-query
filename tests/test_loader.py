"""Loading, duplicates and storage, using made-up rows."""

import csv
from decimal import Decimal

import pytest

from cloudnova_query.cloudnova.loader import PARSERS, DataFileError, load

ROW = {
    "invoice_id": "T-1",
    "account_id": "A-1",
    "account_name": "Example Co",
    "contact_email": "billing_at_example.com",
    "region": "EMEA",
    "industry": "",
    "plan": "Tier 2",
    "billing_cycle": "yearly",
    "seats": "2",
    "currency": "EUR",
    "amount": "1,234.50 EUR",
    "discount_pct": "0",
    "status": "Complete",
    "payment_method": "",
    "signup_date": "Jan 5 2024",
    "invoice_date": "05-02-2024",
    "churned": "N",
    "csat_score": "",
    "support_tickets": "0",
}


def write(path, rows, columns=tuple(PARSERS)):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def row(**changes):
    return {**ROW, **changes}


def test_row_is_cleaned_and_stored(tmp_path):
    connection, report = load(write(tmp_path / "ledger.csv", [ROW]))
    stored = connection.execute(
        "SELECT customer_name, plan, amount, status, contact_email, industry, "
        "invoice_date::VARCHAR, churned FROM invoices"
    ).fetchone()
    assert stored == (
        "Example Co", "Pro", Decimal("1234.50"), "paid", "billing@example.com", None,
        "2024-02-05", False,
    )
    assert report.unknown_values == []


def test_exact_copies_are_dropped(tmp_path):
    _, report = load(write(tmp_path / "ledger.csv", [ROW, ROW, ROW]))
    assert (report.rows_read, report.exact_copies_dropped, report.invoices) == (3, 2, 1)


@pytest.mark.parametrize(
    "first, second, winner",
    [
        ("paid", "refunded", "refunded"),
        ("void", "paid", "void"),
        ("pending", "paid", "paid"),
        ("paid", "failed", "paid"),
        ("failed", "pending", "failed"),
        ("refunded", "void", "refunded"),
    ],
)
def test_most_final_status_wins(tmp_path, first, second, winner):
    path = write(tmp_path / "ledger.csv", [row(status=first), row(status=second)])
    connection, report = load(path)
    assert connection.execute("SELECT status, status_conflict FROM invoices").fetchall() == [
        (winner, True)
    ]
    assert report.status_conflicts == ["T-1"]


def test_same_status_spelled_differently_is_not_a_conflict(tmp_path):
    path = write(tmp_path / "ledger.csv", [row(status="paid"), row(status="success")])
    _, report = load(path)
    assert (report.invoices, report.status_conflicts, report.other_conflicts) == (1, [], [])


def test_differences_beyond_status_are_reported(tmp_path):
    path = write(tmp_path / "ledger.csv", [ROW, row(amount="99.00")])
    _, report = load(path)
    assert report.other_conflicts == ["T-1"]


def test_names_differing_only_in_case_or_spaces_are_one_customer(tmp_path):
    rows = [ROW, row(invoice_id="T-2", account_name=" EXAMPLE   co ")]
    connection, _ = load(write(tmp_path / "ledger.csv", rows))
    assert connection.execute("SELECT DISTINCT customer_name FROM invoices").fetchall() == [
        ("Example Co",)
    ]


def test_unknown_value_is_reported_not_guessed(tmp_path):
    connection, report = load(write(tmp_path / "ledger.csv", [row(plan="Gold")]))
    assert connection.execute("SELECT plan FROM invoices").fetchone() == (None,)
    assert [(u.line, u.column, u.value) for u in report.unknown_values] == [(2, "plan", "Gold")]


@pytest.mark.parametrize(
    "columns, named",
    [
        ([c for c in PARSERS if c != "seats"], "seats"),
        ([*PARSERS, "notes"], "notes"),
    ],
)
def test_wrong_columns_are_rejected_by_name(tmp_path, columns, named):
    path = write(tmp_path / "ledger.csv", [ROW], columns)
    with pytest.raises(DataFileError, match=named):
        load(path)


def test_missing_file(tmp_path):
    with pytest.raises(DataFileError, match="Can't read"):
        load(tmp_path / "absent.csv")


def test_source_file_is_unchanged(tmp_path):
    path = write(tmp_path / "ledger.csv", [ROW])
    before = path.read_bytes()
    load(path)
    assert path.read_bytes() == before
