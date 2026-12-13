"""Answer one question at a time, remembering the conversation.

Query results and database errors are never added to the conversation, because
they can contain data.
"""

from collections.abc import Callable
from dataclasses import dataclass

import duckdb

from cloudnova_query.qa.model import ModelError, Reply
from cloudnova_query.qa.safety import QueryError, QueryResult, lock_down, run_query


@dataclass(frozen=True)
class Answer:
    kind: str  # "query", "clarify", "decline" or "error"
    message: str
    results: tuple[tuple[str, QueryResult], ...] = ()


class Assistant:
    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        model: Callable[[str, list[dict]], Reply],
        system: str,
    ):
        lock_down(connection)
        self._connection = connection
        self._model = model
        self._system = system
        self._history: list[dict] = []

    def ask(self, question: str) -> Answer:
        messages = [*self._history, {"role": "user", "content": question}]
        try:
            reply = self._model(self._system, messages)
            results = tuple(
                (query.title, run_query(self._connection, query.sql)) for query in reply.queries
            )
        except (ModelError, QueryError) as error:
            return Answer("error", str(error))
        self._history = [*messages, {"role": "assistant", "content": reply.as_text()}]
        return Answer(reply.kind, reply.message, results)
