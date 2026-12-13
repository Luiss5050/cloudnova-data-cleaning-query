"""AC4: every variant listed in spec F2."""

import datetime as dt
from decimal import Decimal

import pytest

from cloudnova_query.cloudnova import cleaning


@pytest.mark.parametrize(
    "parse, expected, variants",
    [
        (cleaning.plan, "Starter", ["Starter", " starter ", "STARTER", "Start", "Tier 1"]),
        (cleaning.plan, "Pro", ["Pro", "PRO", "Pro ", "Professional", "Tier 2"]),
        (cleaning.plan, "Enterprise", ["Enterprise", "ENT", "enterprise ", "Tier 3"]),
        (cleaning.status, "paid", ["paid", "Paid", "PAID", "Complete", "completed", "success"]),
        (cleaning.status, "pending", ["pending", "Pending", "PENDING", "in_review", "awaiting"]),
        (cleaning.status, "failed", ["failed", "Failed", "declined", "error"]),
        (cleaning.status, "refunded", ["refunded", "Refunded", "REFUND", "charged_back"]),
        (cleaning.status, "void", ["void", "Void", "cancelled", "canceled"]),
        (cleaning.billing_cycle, "monthly", ["monthly", "Monthly"]),
        (cleaning.billing_cycle, "annual", ["annual", "Annual", "annually", "yearly"]),
        (cleaning.churned, True, ["true", "TRUE", "Yes", "1", "Y"]),
        (cleaning.churned, False, ["false", "FALSE", "No", "0", "N"]),
        (cleaning.payment_method, "credit_card", ["credit_card", "Credit Card"]),
        (cleaning.payment_method, "ach", ["ACH", "ach"]),
        (cleaning.payment_method, "wire", ["wire", "Wire Transfer"]),
        (cleaning.payment_method, "invoice", ["invoice"]),
    ],
)
def test_variants(parse, expected, variants):
    assert [parse(variant) for variant in variants] == [expected] * len(variants)


@pytest.mark.parametrize(
    "value",
    ["2024-01-05", "2024/01/05", "Jan 5 2024", "01/05/2024", "05-01-2024"],
)
def test_dates(value):
    assert cleaning.date(value) == dt.date(2024, 1, 5)


@pytest.mark.parametrize(
    "value, currency, expected",
    [
        ("4900.00", "USD", "4900.00"),
        ("$4,900.00", "USD", "4900.00"),
        ("31432", "GBP", "31432"),
        ("1,200.00 EUR", "EUR", "1200.00"),
        ("€529.20", "EUR", "529.20"),
        ("£-4,900.00", "GBP", "-4900.00"),
        ("$-4,900.00", "USD", "-4900.00"),
        ("-49.00", "USD", "-49.00"),
    ],
)
def test_amounts(value, currency, expected):
    assert cleaning.amount(value, currency) == Decimal(expected)


def test_email():
    assert cleaning.email("billing_at_example.com") == "billing@example.com"


@pytest.mark.parametrize(
    "parse",
    [
        cleaning.plan,
        cleaning.status,
        cleaning.billing_cycle,
        cleaning.churned,
        cleaning.amount,
        cleaning.date,
        cleaning.integer,
        cleaning.email,
    ],
)
def test_blank_stays_blank(parse):
    assert parse("  ") is None


@pytest.mark.parametrize(
    "parse, value",
    [
        (cleaning.plan, "Gold"),
        (cleaning.status, "disputed"),
        (cleaning.amount, "1,5"),
        (cleaning.amount, "about 40"),
        (cleaning.date, "13/01/2024"),
        (cleaning.date, "2024-02-30"),
        (cleaning.date, "Foo 5 2024"),
        (cleaning.integer, "ten"),
    ],
)
def test_unknown_values_are_refused(parse, value):
    with pytest.raises(ValueError):
        parse(value)


def test_amount_contradicting_the_row_currency_is_refused():
    with pytest.raises(ValueError):
        cleaning.amount("$10.00", "EUR")
