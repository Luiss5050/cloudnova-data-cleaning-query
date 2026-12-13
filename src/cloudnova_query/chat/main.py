"""The command-line chat: `uv run cloudnova-chat`."""

import argparse
import sys
from collections.abc import Callable

from cloudnova_query.chat.display import render
from cloudnova_query.cloudnova.caveats import notes
from cloudnova_query.cloudnova.description import SYSTEM_PROMPT
from cloudnova_query.cloudnova.loader import DataFileError, LoadReport, load, save
from cloudnova_query.config import load_settings
from cloudnova_query.qa.assistant import Answer, Assistant
from cloudnova_query.qa.model import ClaudeModel

EXIT_WORDS = ("exit", "quit")
SAVED_NAME = "cloudnova_clean.duckdb"


def load_summary(report: LoadReport) -> str:
    lines = [
        f"Loaded {report.invoices:,} invoices from {report.rows_read:,} rows "
        f"({report.exact_copies_dropped:,} exact copies dropped, "
        f"{len(report.status_conflicts):,} with disputed status)."
    ]
    if report.unknown_values:
        lines.append(
            f"Warning: {len(report.unknown_values):,} value(s) aren't covered by any rule "
            "and were left blank:"
        )
        lines += [
            f"  line {u.line}, {u.column}: {u.value!r}" for u in report.unknown_values[:10]
        ]
    if report.other_conflicts:
        lines.append(
            f"Warning: {len(report.other_conflicts):,} invoice ID(s) have records that differ "
            "in more than status. One record of each was kept."
        )
    return "\n".join(lines)


def chat(
    assistant: Assistant,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> None:
    while True:
        try:
            question = read("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            write("")
            return
        if question.lower() in EXIT_WORDS:
            return
        if not question:
            continue
        try:
            answer = assistant.ask(question)
            text = render(answer, notes([result for _, result in answer.results]))
        except KeyboardInterrupt:
            text = "Question cancelled."
        except Exception as error:  # The chat stays open whatever goes wrong.
            text = render(Answer("error", f"Unexpected problem ({type(error).__name__})."), [])
        write(f"\n{text}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cloudnova-chat", description="Ask questions about the CloudNova invoices."
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help=f"save the cleaned data as {SAVED_NAME} beside the data file, then exit",
    )
    options = parser.parse_args(argv)
    # Some Windows terminals can't show every character, such as a customer's name.
    sys.stdout.reconfigure(errors="replace")
    settings = load_settings()
    try:
        if options.save_db:
            target = settings.data_file.with_name(SAVED_NAME)
            print(load_summary(save(settings.data_file, target)))
            print(f"Saved to {target}. It contains customer data.")
            return 0
        connection, report = load(settings.data_file)
    except DataFileError as error:
        print(error, file=sys.stderr)
        return 1
    print(load_summary(report))
    print("Ask a question about the invoices, or type 'exit' to leave.")
    model = ClaudeModel(settings.model, settings.log_file)
    chat(Assistant(connection, model, SYSTEM_PROMPT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
