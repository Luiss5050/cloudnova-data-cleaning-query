"""Query safety, the three kinds of reply and what gets sent, with a stand-in model."""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from cloudnova_query.cloudnova.description import SYSTEM_PROMPT
from cloudnova_query.qa.assistant import Assistant
from cloudnova_query.qa.model import ClaudeModel, ModelError, Query, Reply, parse_reply
from cloudnova_query.qa.safety import QueryError, lock_down, run_query
from test_measures import database


@pytest.fixture
def locked():
    connection = database({"customer_name": "Zzyzx Secret Co", "contact_email": "a@zzyzx.test"})
    lock_down(connection)
    return connection


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM invoices",
        "UPDATE invoices SET seats = 0",
        "INSERT INTO list_prices VALUES ('Free', 0)",
        "DROP TABLE invoices",
        "CREATE TABLE copy_of AS SELECT * FROM invoices",
        "COPY invoices TO 'leak.csv'",
        "ATTACH 'other.db'",
        "EXPORT DATABASE 'dump'",
        "INSTALL httpfs",
        "SET enable_external_access = true",
        "SELECT 1; DROP TABLE invoices",
        "SELECT * FROM read_csv('pyproject.toml')",
        "SELECT * FROM read_text('pyproject.toml')",
        "SELECT * FROM 'pyproject.toml'",
        "SELECT * FROM read_csv('https://example.com/x.csv')",
        "not sql at all",
    ],
)
def test_unsafe_queries_are_refused(locked, sql):
    with pytest.raises(QueryError):
        run_query(locked, sql)
    assert locked.execute("SELECT count(*), sum(seats) FROM invoices").fetchone() == (1, 1)


def test_measures_still_work_when_locked_down(locked):
    for source in ("recognized_revenue()", "customer_revenue(eur_rate := 1.2)", "accounts"):
        assert run_query(locked, f"SELECT count(*) FROM {source}").rows == [(1,)]


def test_long_results_are_cut_and_marked(locked):
    result = run_query(locked, "SELECT * FROM range(10)", max_rows=3)
    assert (len(result.rows), result.truncated) == (3, True)


def test_slow_query_is_stopped(locked):
    with pytest.raises(QueryError):
        run_query(locked, "SELECT sum(a.range * b.range) FROM range(10**7) a, range(10**7) b", timeout=0.2)


class StandIn:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, system, messages):
        self.requests.append((system, messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def assistant(*replies):
    model = StandIn(*replies)
    connection = database({"customer_name": "Zzyzx Secret Co", "contact_email": "a@zzyzx.test"})
    return Assistant(connection, model, SYSTEM_PROMPT), model


def query(sql):
    return Reply("query", "How it works.", (Query("Result", sql),))


def test_query_reply_runs_and_returns_the_exact_sql():
    sql = "SELECT customer_name FROM customer_revenue()"
    answer = assistant(query(sql))[0].ask("Who pays us?")
    assert answer.kind == "query"
    [(title, result)] = answer.results
    assert (title, result.sql, result.rows) == ("Result", sql, [("Zzyzx Secret Co",)])


@pytest.mark.parametrize("kind", ["clarify", "decline"])
def test_other_replies_have_no_query(kind):
    answer = assistant(Reply(kind, "Because."))[0].ask("Hmm?")
    assert (answer.kind, answer.message, answer.results) == (kind, "Because.", ())


def test_follow_up_sends_earlier_queries_but_never_results_or_errors():
    helper, model = assistant(
        query("SELECT customer_name, contact_email FROM invoices"),
        query("SELECT CAST(customer_name AS INTEGER) FROM invoices"),
        Reply("decline", "No."),
    )
    helper.ask("First")
    failed = helper.ask("Second")
    helper.ask("Third")
    assert failed.kind == "error"
    sent = json.dumps(model.requests)
    assert "SELECT customer_name, contact_email" in sent
    assert "zzyzx" not in sent.lower()
    assert [m["content"] for m in model.requests[2][1] if m["role"] == "user"] == ["First", "Third"]


def test_model_failure_is_a_plain_message():
    answer = assistant(ModelError("Claude couldn't be reached."))[0].ask("Hello?")
    assert (answer.kind, answer.message) == ("error", "Claude couldn't be reached.")


def test_prompt_states_the_rules_and_describes_every_column():
    connection = database({})
    for source in ("invoices_usd()", "customer_revenue()", "accounts", "active_subscriptions"):
        for row in connection.execute(f"DESCRIBE SELECT * FROM {source}").fetchall():
            assert row[0] in SYSTEM_PROMPT, f"{row[0]} from {source} isn't described"
    assert "1.08" in SYSTEM_PROMPT and "1.27" in SYSTEM_PROMPT


def reply_text(**changes):
    return json.dumps({"kind": "query", "message": "m", "queries": [{"title": "t", "sql": "s"}]} | changes)


def test_parse_reply():
    assert parse_reply(reply_text()) == Reply("query", "m", (Query("t", "s"),))
    assert parse_reply(reply_text(kind="decline")).queries == ()


@pytest.mark.parametrize("text", ["", "not json", "{}", reply_text(queries=[]), reply_text(kind="x")])
def test_unreadable_reply(text):
    with pytest.raises(ModelError):
        parse_reply(text)


class FakeClient:
    def __init__(self, response=None, error=None):
        self.sent = []
        self.response, self.error = response, error
        self.beta = SimpleNamespace(messages=self)

    def create(self, **request):
        self.sent.append(request)
        if self.error:
            raise self.error
        return self.response


def response(stop_reason="end_turn", text=""):
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


def test_every_request_is_logged_exactly_as_sent(tmp_path):
    client = FakeClient(response(text=reply_text()))
    model = ClaudeModel("claude-opus-5-5", tmp_path / "logs" / "requests.jsonl", client)
    helper = Assistant(database({"customer_name": "Zzyzx Secret Co"}), model, SYSTEM_PROMPT)
    helper.ask("How much?")
    helper.ask("And for EMEA?")

    log = (tmp_path / "logs" / "requests.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line)["request"] for line in log.splitlines()] == client.sent
    assert "zzyzx" not in log.lower()
    assert client.sent[0]["model"] == "claude-opus-5-5"
    assert client.sent[0]["fallbacks"] == "default"


def test_nothing_is_sent_if_it_cannot_be_logged(tmp_path):
    client = FakeClient(response(text=reply_text()))
    with pytest.raises(ModelError, match="request log"):
        ClaudeModel("claude-opus-5-5", tmp_path, client)("system", [])
    assert client.sent == []


def test_models_without_fallbacks_dont_ask_for_them(tmp_path):
    request = ClaudeModel("claude-haiku-5-5", tmp_path / "log").request("system", [])
    assert "fallbacks" not in request and "betas" not in request


def test_refusal_becomes_a_decline(tmp_path):
    model = ClaudeModel("claude-opus-5-5", tmp_path / "log", FakeClient(response("refusal")))
    assert model("system", []).kind == "decline"


@pytest.mark.parametrize(
    "client, message",
    [
        (FakeClient(response("max_tokens")), "cut off"),
        (
            FakeClient(error=anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))),
            "couldn't be reached",
        ),
        (FakeClient(error=TypeError("Could not resolve authentication method")), "isn't set up"),
    ],
)
def test_model_problems_are_plain_messages(tmp_path, client, message):
    with pytest.raises(ModelError, match=message):
        ClaudeModel("claude-opus-5-5", tmp_path / "log", client)("system", [])
