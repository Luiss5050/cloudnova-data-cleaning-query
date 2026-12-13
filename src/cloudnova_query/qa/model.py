"""Ask Claude for a query, a clarifying question or a reason to decline.

Only text built by the app and typed by the user is ever sent. Every request is
written to a log file first, so that this can be checked (AC18).
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import anthropic

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["query", "clarify", "decline"]},
        "message": {"type": "string"},
        "queries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "sql": {"type": "string"}},
                "required": ["title", "sql"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["kind", "message", "queries"],
    "additionalProperties": False,
}

# Models that accept server-side refusal fallbacks.
FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2")


class ModelError(Exception):
    """No usable reply. The message is meant for the user."""


@dataclass(frozen=True)
class Query:
    title: str
    sql: str


@dataclass(frozen=True)
class Reply:
    kind: str
    message: str
    queries: tuple[Query, ...] = ()

    def as_text(self) -> str:
        """The reply as sent back to the model as conversation history."""
        queries = [{"title": q.title, "sql": q.sql} for q in self.queries]
        return json.dumps({"kind": self.kind, "message": self.message, "queries": queries})


def parse_reply(text: str) -> Reply:
    try:
        data = json.loads(text)
        reply = Reply(
            data["kind"],
            data["message"],
            tuple(Query(q["title"], q["sql"]) for q in data["queries"]),
        )
    except (ValueError, KeyError, TypeError) as error:
        raise ModelError("The model's reply couldn't be read.") from error
    if reply.kind not in ("query", "clarify", "decline"):
        raise ModelError("The model's reply couldn't be read.")
    if reply.kind == "query" and not reply.queries:
        raise ModelError("The model didn't write a query.")
    if reply.kind != "query":
        # Clarifying questions and declined questions show no query.
        return Reply(reply.kind, reply.message)
    return reply


class ClaudeModel:
    def __init__(self, model: str, log_file: Path, client: anthropic.Anthropic | None = None):
        self.model = model
        self.log_file = log_file
        self._client = client

    def request(self, system: str, messages: list[dict]) -> dict:
        request = {
            "model": self.model,
            "max_tokens": 16000,
            "system": [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ],
            "messages": messages,
            "output_config": {
                "effort": "medium",
                "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
            },
        }
        if self.model in FALLBACK_MODELS:
            request["betas"] = ["server-side-fallback-2026-07-01"]
            request["fallbacks"] = "default"
        return request

    def __call__(self, system: str, messages: list[dict]) -> Reply:
        request = self.request(system, messages)
        self._log(request)
        try:
            self._client = self._client or anthropic.Anthropic()
            response = self._client.beta.messages.create(**request)
        except anthropic.AuthenticationError as error:
            raise ModelError(
                "Claude API access was refused. Sign in with `ant auth login` or set "
                "ANTHROPIC_API_KEY."
            ) from error
        except anthropic.APIConnectionError as error:
            raise ModelError("Claude couldn't be reached. Check your connection.") from error
        except anthropic.APIStatusError as error:
            raise ModelError(f"Claude returned an error ({error.status_code}).") from error
        except (anthropic.AnthropicError, TypeError) as error:
            # The SDK raises these when it finds no credentials at all.
            raise ModelError(
                "Claude API access isn't set up. Sign in with `ant auth login` or set "
                "ANTHROPIC_API_KEY."
            ) from error

        if response.stop_reason == "refusal":
            return Reply("decline", "The model declined to answer this question.")
        if response.stop_reason != "end_turn":
            raise ModelError("The model's reply was cut off.")
        return parse_reply("".join(b.text for b in response.content if b.type == "text"))

    def _log(self, request: dict) -> None:
        entry = {"time": datetime.now(timezone.utc).isoformat(), "request": request}
        try:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_file, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as error:
            # Nothing is sent that can't be checked afterwards.
            raise ModelError(f"Can't write the request log: {error}") from error
