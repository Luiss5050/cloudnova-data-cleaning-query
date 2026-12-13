"""AC1, AC2, AC3 and AC6 on the real sample file, which isn't committed."""

import hashlib
from pathlib import Path

import pytest

from cloudnova_query.cloudnova.loader import load
from cloudnova_query.config import DEFAULT_DATA_FILE

SAMPLE = Path(__file__).parents[1] / DEFAULT_DATA_FILE

pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="sample file not present")


@pytest.fixture(scope="module")
def loaded():
    before = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    connection, report = load(SAMPLE)
    return connection, report, before


def test_counts(loaded):
    connection, report, _ = loaded
    assert (report.rows_read, report.exact_copies_dropped, report.invoices) == (5125, 82, 5000)
    assert connection.execute(
        "SELECT count(*), count(DISTINCT invoice_id) FROM invoices"
    ).fetchone() == (5000, 5000)


def test_status_conflicts(loaded):
    connection, report, _ = loaded
    assert len(report.status_conflicts) == 16
    assert report.other_conflicts == []
    assert connection.execute(
        "SELECT count(*) FROM invoices WHERE status_conflict"
    ).fetchone() == (16,)


def test_nothing_is_unknown(loaded):
    _, report, _ = loaded
    assert report.unknown_values == []


@pytest.mark.parametrize(
    "source",
    [
        "invoices_usd()",
        "recognized_revenue()",
        "refunds()",
        "pending_and_failed()",
        "customer_revenue()",
        "accounts",
        "active_subscriptions",
        "customer_csat",
    ],
)
def test_every_measure_runs(loaded, source):
    connection, _, _ = loaded
    assert connection.execute(f"SELECT count(*) FROM {source}").fetchone()[0] > 0


def test_source_file_is_unchanged(loaded):
    _, _, before = loaded
    assert hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == before
