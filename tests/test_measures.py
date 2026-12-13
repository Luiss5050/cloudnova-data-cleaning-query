"""Every F3 rule, on made-up invoices with answers worked out by hand."""

import datetime as dt
from decimal import Decimal

import pytest

from cloudnova_query.cloudnova.loader import TABLE_COLUMNS, store
from cloudnova_query.cloudnova.measures import define_measures

BASE = {
    "account_id": "A-1",
    "customer_name": "Example Co",
    "region": "EMEA",
    "plan": "Pro",
    "currency": "USD",
    "amount": Decimal("100"),
    "discount_pct": 0,
    "seats": 1,
    "status": "paid",
    "invoice_date": dt.date(2024, 1, 1),
    "churned": False,
}


def database(*changes):
    invoices = [
        {
            **dict.fromkeys(TABLE_COLUMNS),
            **BASE,
            "invoice_id": f"T-{number}",
            **change,
        }
        for number, change in enumerate(changes, start=1)
    ]
    connection = store(invoices)
    define_measures(connection)
    return connection


def one(connection, query):
    return connection.execute(query).fetchone()


def money(value):
    return pytest.approx(Decimal(value), abs=Decimal("0.00001"))


def test_currency_is_divided_by_the_rate():
    connection = database(
        {"currency": "USD", "amount": Decimal("49")},
        {"currency": "EUR", "amount": Decimal("52.92")},
        {"currency": "GBP", "amount": Decimal("62.23")},
    )
    assert connection.execute(
        "SELECT amount_usd FROM invoices_usd() ORDER BY invoice_id"
    ).fetchall() == [(Decimal("49"),)] * 3


def test_other_rates_apply_to_that_query_only():
    connection = database({"currency": "EUR", "amount": Decimal("110")})
    assert one(connection, "SELECT amount_usd FROM invoices_usd(eur_rate := 1.10)") == (100,)
    assert one(connection, "SELECT amount_usd FROM recognized_revenue(eur_rate := 1.10)") == (100,)
    assert one(connection, "SELECT amount_usd FROM invoices_usd()")[0] == money("101.851852")


def test_recognized_revenue_nets_refunds_and_excludes_the_rest():
    connection = database(
        {"status": "paid", "amount": Decimal("500")},
        {"status": "refunded", "amount": Decimal("-200")},
        {"status": "pending"},
        {"status": "failed"},
        {"status": "void"},
    )
    assert one(connection, "SELECT sum(amount_usd) FROM recognized_revenue()") == (300,)


def test_refunds_are_shown_as_positive():
    connection = database(
        {"status": "refunded", "amount": Decimal("-200")},
        {"status": "refunded", "amount": Decimal("-108"), "currency": "EUR"},
        {"status": "paid"},
    )
    assert one(connection, "SELECT sum(refunded_usd) FROM refunds()") == (300,)


def test_pending_and_failed_exposure():
    connection = database(
        {"status": "pending", "amount": Decimal("10")},
        {"status": "pending", "amount": Decimal("20")},
        {"status": "failed", "amount": Decimal("40")},
        {"status": "void"},
        {"status": "paid"},
    )
    assert connection.execute(
        "SELECT status, count(*), sum(exposed_usd) FROM pending_and_failed() "
        "GROUP BY status ORDER BY status"
    ).fetchall() == [("failed", 1, 40), ("pending", 2, 30)]


def test_an_account_is_customer_name_plus_account_id():
    connection = database(
        {},
        {"invoice_date": dt.date(2024, 2, 1)},
        {"account_id": "A-2"},
        {"customer_name": "Other Co"},
    )
    assert one(connection, "SELECT count(*) FROM accounts") == (3,)


def test_latest_invoice_ties_go_to_the_highest_id():
    connection = database({"plan": "Starter"}, {"plan": "Enterprise"})
    assert one(connection, "SELECT plan, latest_invoice_id FROM accounts") == ("Enterprise", "T-2")


def test_mrr_uses_list_price_seats_and_discount_not_the_amount():
    connection = database(
        {"plan": "Starter", "seats": 10, "discount_pct": 10, "amount": Decimal("9999")},
        {"account_id": "A-2", "plan": "Pro", "seats": 3},
        {"account_id": "A-3", "plan": "Enterprise", "seats": 2, "discount_pct": 25},
    )
    assert connection.execute(
        "SELECT mrr_usd FROM active_subscriptions ORDER BY account_id"
    ).fetchall() == [(Decimal("441.00"),), (Decimal("297.00"),), (Decimal("448.50"),)]


def test_active_subscription_is_the_latest_paid_invoice():
    connection = database(
        {"seats": 1},
        {"seats": 5, "invoice_date": dt.date(2024, 2, 1)},
        {"seats": 9, "invoice_date": dt.date(2024, 3, 1), "status": "pending"},
    )
    assert connection.execute("SELECT seats, mrr_usd FROM active_subscriptions").fetchall() == [
        (5, Decimal("495.00"))
    ]


def test_churn_on_the_latest_invoice_of_any_status_ends_the_subscription():
    connection = database(
        {},
        {"invoice_date": dt.date(2024, 2, 1), "status": "void", "churned": True},
    )
    assert one(connection, "SELECT count(*) FROM active_subscriptions") == (0,)


def test_account_with_no_paid_invoice_is_not_active():
    connection = database({"status": "pending"})
    assert one(connection, "SELECT count(*) FROM active_subscriptions") == (0,)


def test_average_mrr_per_account():
    connection = database(
        {"seats": 1},
        {"account_id": "A-2", "seats": 3},
        {"account_id": "A-3", "seats": 100, "churned": True},
    )
    assert one(connection, "SELECT sum(mrr_usd) / count(*) FROM active_subscriptions") == (198,)


def test_churn_rate_uses_the_latest_plan_and_churn_value():
    connection = database(
        {"plan": "Starter", "churned": True},
        {"plan": "Enterprise", "churned": False, "invoice_date": dt.date(2024, 2, 1)},
        {"account_id": "A-2", "plan": "Enterprise", "churned": True},
    )
    assert connection.execute(
        "SELECT plan, avg(churned::INTEGER) FROM accounts GROUP BY plan"
    ).fetchall() == [("Enterprise", 0.5)]


def test_customer_csat_is_the_latest_one_given():
    connection = database(
        {"csat_score": 5},
        {"account_id": "A-2", "csat_score": 2, "invoice_date": dt.date(2024, 2, 1)},
        {"csat_score": None, "invoice_date": dt.date(2024, 3, 1)},
    )
    assert connection.execute(
        "SELECT customer_name, csat_score FROM customer_csat"
    ).fetchall() == [("Example Co", 2)]


def test_revenue_ranking_groups_accounts_by_customer():
    connection = database(
        {"amount": Decimal("60"), "csat_score": 2},
        {"account_id": "A-2", "amount": Decimal("60")},
        {"customer_name": "Other Co", "amount": Decimal("100")},
    )
    assert connection.execute(
        "SELECT customer_name, revenue_usd, invoice_count, csat_score "
        "FROM customer_revenue() ORDER BY revenue_usd DESC"
    ).fetchall() == [("Example Co", 120, 2, 2), ("Other Co", 100, 1, None)]


def test_years_refer_to_the_invoice_date():
    connection = database(
        {"signup_date": dt.date(2022, 5, 1)},
        {"invoice_date": dt.date(2025, 1, 1), "signup_date": dt.date(2024, 5, 1)},
    )
    assert one(
        connection,
        "SELECT count(*) FROM recognized_revenue() WHERE year(invoice_date) = 2024",
    ) == (1,)


def test_future_dated_invoices_are_included_and_marked():
    connection = database({}, {"invoice_date": dt.date(2999, 1, 1)})
    assert one(
        connection,
        "SELECT count(*), count(*) FILTER (WHERE is_future_dated) FROM recognized_revenue()",
    ) == (2, 1)
