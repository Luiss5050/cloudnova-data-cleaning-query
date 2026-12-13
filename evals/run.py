"""Run the eval cases against Claude and report pass or fail. Each run is billed.

    uv run python evals/run.py                        # every case once
    uv run python evals/run.py refunds ambiguous      # only these
    uv run python evals/run.py --repeat 3             # each case three times

Exits 0 if everything passed, 1 if anything failed. Full answers are written to
data/eval_report.md, which isn't committed, because they name customers.
"""

import argparse
import json
import sys
from pathlib import Path

from graders import grade

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from acceptance import Recorder, expected_values  # noqa: E402

from cloudnova_query.chat.display import render  # noqa: E402
from cloudnova_query.cloudnova.caveats import notes  # noqa: E402
from cloudnova_query.cloudnova.description import SYSTEM_PROMPT  # noqa: E402
from cloudnova_query.cloudnova.loader import load  # noqa: E402
from cloudnova_query.config import load_settings  # noqa: E402
from cloudnova_query.qa.assistant import Assistant  # noqa: E402
from cloudnova_query.qa.model import ClaudeModel  # noqa: E402

CASES = Path(__file__).with_name("cases.json")


def main(argv: list[str] | None = None) -> int:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description="Run the eval cases (billed).")
    parser.add_argument("ids", nargs="*", help=f"cases to run: {', '.join(c['id'] for c in cases)}")
    parser.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    options = parser.parse_args(argv)
    unknown = set(options.ids) - {case["id"] for case in cases}
    if unknown or options.repeat < 1:
        parser.error(f"unknown case(s): {', '.join(unknown)}" if unknown else "--repeat must be 1+")

    settings = load_settings()
    report_path = settings.data_file.with_name("eval_report.md")
    expected = expected_values()
    client = Recorder()
    model = ClaudeModel(settings.model, settings.log_file, client)
    report = [f"# Eval run ({settings.model})", ""]
    passed = total = 0

    for case in cases:
        if options.ids and case["id"] not in options.ids:
            continue
        for _ in range(options.repeat):
            connection, _report = load(settings.data_file)
            answer = Assistant(connection, model, SYSTEM_PROMPT).ask(case["question"])
            failures = grade(case["check"], answer, expected.get(case.get("reference"), []))
            total += 1
            passed += not failures
            verdict = "FAIL" if failures else "PASS"
            print(f"{verdict}  {case['id']}")
            for failure in failures:
                print(f"      {failure}")
            text = render(answer, notes([result for _, result in answer.results]))
            report += [f"## {verdict} {case['id']}: {case['question']}", ""]
            report += [f"- {failure}" for failure in failures]
            report += ["", "```", text, "```", ""]
            report_path.write_text("\n".join(report), encoding="utf-8")

    print(f"\n{passed}/{total} passed with {settings.model}. Answers: {report_path}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
