"""The chat, with a stand-in model: what an answer shows, errors and exit."""

import datetime as dt
from decimal import Decimal

import duckdb
from cloudnova_query.chat.display import value_text
from cloudnova_query.chat.main import chat, load_summary, main
from cloudnova_query.cloudnova.description import SYSTEM_PROMPT
from cloudnova_query.cloudnova.loader import LoadReport, UnknownValue, load
from cloudnova_query.qa.assistant import Assistant
from cloudnova_query.qa.model import ModelError, Query, Reply
from test_loader import ROW, write
from test_measures import database
from test_qa import StandIn


def run(lines, *replies, rows=({},)):
    """Type the lines into a chat and return everything it wrote."""
    typed = iter(lines)
    written = []

    def read(_prompt):
        try:
            return next(typed)
        except StopIteration:
            raise EOFError from None

    assistant = Assistant(database(*rows), StandIn(*replies), SYSTEM_PROMPT)
    chat(assistant, read, written.append)
    return "\n".join(written)


def query(*sql):
    return Reply("query", "Refunds are netted off.", tuple(Query("Revenue", s) for s in sql))


REVENUE = (
    "SELECT round(sum(amount_usd), 2) AS revenue_usd, count(*) AS invoice_count, "
    "count(*) FILTER (WHERE status_conflict) AS disputed_count, "
    "count(*) FILTER (WHERE is_future_dated) AS future_dated_count "
    "FROM recognized_revenue()"
)


def test_answer_shows_figures_explanation_counts_rates_caveats_and_query():
    rows = (
        {"amount": Decimal("1500"), "status_conflict": True},
        {"invoice_date": dt.date(2999, 1, 1), "status_conflict": False},
    )
    output = run(["Revenue?"], query(REVENUE), rows=rows)
    for expected in (
        "1,600.00",
        "invoice_count",
        "How this was worked out\nRefunds are netted off.",
        "EUR 1.08, GBP 1.27",
        "disagreed about the status",
        "dated in the future",
        f"Query used\n{REVENUE};",
    ):
        assert expected in output


def test_stated_rate_is_shown_and_the_next_answer_uses_the_default():
    stated = REVENUE.replace("recognized_revenue()", "recognized_revenue(eur_rate := 1.10)")
    output = run(
        ["At 1.10?", "Again?"],
        query(stated),
        query(REVENUE),
        rows=({"currency": "EUR", "amount": Decimal("110")},),
    )
    first, second = output.split("Query used", 1)
    assert "100.00" in first and "EUR 1.10, GBP 1.27" in first
    assert "101.85" in second and "EUR 1.08, GBP 1.27" in second


def test_mrr_answer_states_what_active_means_and_no_rates():
    output = run(["MRR?"], query("SELECT sum(mrr_usd) AS mrr_usd FROM active_subscriptions"))
    assert "An active subscription is" in output
    assert "Conversion to USD" not in output


def test_several_queries_are_shown_in_order():
    output = run(["Two?"], query("SELECT 1 AS a", "SELECT 2 AS b;"))
    assert "Queries used, in order\nSELECT 1 AS a;\n\nSELECT 2 AS b;" in output


def test_clarifying_and_declined_replies_show_no_query():
    output = run(
        ["Best customers?", "Profit?"],
        Reply("clarify", "Best by revenue or by CSAT?"),
        Reply("decline", "The data has no costs."),
    )
    assert "Best by revenue or by CSAT?" in output and "no costs" in output
    assert "Query" not in output


def test_chat_stays_open_after_failures():
    output = run(
        ["one", "two", "three", "four"],
        ModelError("Claude couldn't be reached."),
        query("DROP TABLE invoices"),
        RuntimeError("secret detail"),
        query("SELECT 41 + 1 AS answer"),
    )
    assert "couldn't be reached" in output
    assert "Only a single SELECT" in output
    assert "Unexpected problem (RuntimeError)" in output and "secret detail" not in output
    assert "42" in output


def test_exit_words_and_blank_lines():
    # No replies are queued, so reaching the model would fail.
    assert run(["", "   ", "EXIT", "never asked"]) == ""


def test_values():
    assert [value_text(v) for v in (None, True, 2024, Decimal("1234.5"), 0.5, "x")] == [
        "-", "yes", "2024", "1,234.50", "0.50", "x",
    ]


def test_unknown_values_are_reported_at_start():
    summary = load_summary(LoadReport(unknown_values=[UnknownValue(3, "plan", "Gold")]))
    assert "line 3, plan: 'Gold'" in summary


def test_unusable_file_ends_with_a_message(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLOUDNOVA_DATA_FILE", str(tmp_path / "absent.csv"))
    assert main([]) == 1
    assert "Can't read" in capsys.readouterr().err


def test_saved_database_gives_the_same_figures(tmp_path, monkeypatch, capsys):
    """AC14a: a returned query can be run again on the cleaned data."""
    source = write(tmp_path / "ledger.csv", [ROW, ROW])
    monkeypatch.setenv("CLOUDNOVA_DATA_FILE", str(source))
    before = source.read_bytes()
    assert main(["--save-db"]) == 0
    assert main(["--save-db"]) == 0  # saving again replaces the earlier file
    assert "customer data" in capsys.readouterr().out

    in_memory, _ = load(source)
    saved = duckdb.connect(str(tmp_path / "cloudnova_clean.duckdb"), read_only=True)
    for sql in (REVENUE, "SELECT sum(mrr_usd) FROM active_subscriptions"):
        assert saved.execute(sql).fetchall() == in_memory.execute(sql).fetchall()
    saved.close()
    assert source.read_bytes() == before
    assert not list(tmp_path.glob("*.partial"))
