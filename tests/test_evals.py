"""The eval graders must fail wrong answers, not only pass right ones."""

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from cloudnova_query.qa.assistant import Answer
from cloudnova_query.qa.safety import QueryResult

EVALS = Path(__file__).parents[1] / "evals"
sys.path.insert(0, str(EVALS))

from graders import CHECKS, grade  # noqa: E402


def answer(columns, *rows):
    return Answer("query", "m", (("t", QueryResult("sql", columns, list(rows), False)),))


def money(text):
    return Decimal(text)


def test_values():
    given = answer(["revenue", "invoice_count"], (money("100.40"), 3))
    assert grade("values", given, [money("100")]) == []
    assert grade("values", given, [money("102")])
    assert grade("values", given, [4])


def test_top_row_must_be_first():
    rows = [("APAC", money("10")), ("NA", money("9"))]
    expected = ["APAC", money("10")]
    assert grade("top_row", answer(["region", "avg"], *rows), expected) == []
    assert grade("top_row", answer(["region", "avg"], *reversed(rows)), expected)


@pytest.mark.parametrize(
    "columns, rows",
    [
        (["plan", "rate"], [("Starter", money("18.41")), ("Enterprise", money("21.39"))]),
        (["enterprise_rate", "starter_rate"], [(money("21.39"), money("18.41"))]),
    ],
)
def test_churn_ties_each_rate_to_its_plan(columns, rows):
    assert grade("churn", answer(columns, *rows), [money("21.39"), money("18.41")]) == []
    swapped = [money("18.41"), money("21.39")]
    assert len(grade("churn", answer(columns, *rows), swapped)) == 2


def test_ranking_order_and_length():
    expected = ["A Co", money("20"), "B Co", money("10")]
    a, b = ("A Co", money("20")), ("B Co", money("10"))
    assert grade("ranking", answer(["customer", "revenue"], a, b), expected) == []
    for rows in ([b, a], [a], [a, b, ("C Co", money("5"))]):
        assert grade("ranking", answer(["customer", "revenue"], *rows), expected)


def test_pending_failed_needs_each_status_and_the_total():
    expected = [3, money("60"), 2, money("20"), 1, money("40")]
    columns = ["status", "n", "usd"]
    rows = [("pending", 2, money("20")), ("failed", 1, money("40")), ("both", 3, money("60"))]
    assert grade("pending_failed", answer(columns, *rows), expected) == []
    assert grade("pending_failed", answer(columns, *rows[:2]), expected) == [
        "wrong or missing combined figures"
    ]


def test_reply_kind():
    assert grade("decline", Answer("decline", "no"), []) == []
    assert grade("clarify", Answer("decline", "no"), [])
    assert grade("values", Answer("error", "boom"), [1]) == ["expected a query reply, got error: boom"]


def test_every_case_is_usable():
    cases = json.loads((EVALS / "cases.json").read_text(encoding="utf-8"))
    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        if case["check"] in CHECKS:
            assert case["reference"] in {f"q{n}" for n in range(1, 7)}
        else:
            assert case["check"] in ("decline", "clarify")
