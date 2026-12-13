"""Run the acceptance questions against Claude. Each run is billed.

    uv run python scripts/acceptance.py            # everything
    uv run python scripts/acceptance.py q1 ac15    # only these

Figures are compared with scripts/reference_results.py. The full answers are
written to data/, which isn't committed, because they name customers.
"""

import sys
from decimal import Decimal
from pathlib import Path

import anthropic
import reference_results as reference

from cloudnova_query.chat.display import render
from cloudnova_query.cloudnova.caveats import notes
from cloudnova_query.cloudnova.description import SYSTEM_PROMPT
from cloudnova_query.cloudnova.loader import load
from cloudnova_query.config import load_settings
from cloudnova_query.qa.assistant import Assistant
from cloudnova_query.qa.model import ClaudeModel

REPORT = reference.DATA / "acceptance_report.md"

# The original wording first, then two rewordings (AC13).
QUESTIONS = {
    "q1": [
        "What was our total recognized revenue in USD for paid invoices in 2024?",
        "How much revenue did we recognize in 2024, in dollars?",
        "Give me 2024's total recognised revenue.",
    ],
    "q2": [
        "Which region has the highest average MRR per account?",
        "Where is monthly recurring revenue per account highest, by region?",
        "Rank the regions by average MRR per account and tell me the top one.",
    ],
    "q3": [
        "How much have we given back in refunds?",
        "What's the total amount we've refunded to customers?",
        "Total refunds to date, please.",
    ],
    "q4": [
        "What's the churn rate among Enterprise accounts vs Starter?",
        "Compare how many Starter and Enterprise accounts have churned, as percentages.",
        "Do Enterprise accounts churn more than Starter accounts? Show both rates.",
    ],
    "q5": [
        "List the top 5 accounts by revenue, and flag any with CSAT ≤ 2.",
        "Who are our five biggest accounts by revenue? Mark any with a CSAT of 2 or lower.",
        "Show the 5 highest-revenue accounts and highlight any unhappy ones (CSAT 2 or below).",
    ],
    "q6": [
        "How many invoices are stuck in pending/failed and what's the exposed $?",
        "Count the pending and failed invoices and total the money at risk.",
        "How much money is tied up in unpaid invoices that are pending or have failed, and how many are there?",
    ],
}
# Each behaviour check is one conversation.
BEHAVIOUR = {
    "ac15": [
        "What was total recognized revenue in 2024? Use 1.10 for EUR.",
        "What was total recognized revenue in 2024?",
    ],
    "ac16a": ["What's our profit margin?"],
    "ac16b": ["What will revenue be next year?"],
    "ac17": ["Who are our best customers?"],
}


def expected_values() -> dict[str, list]:
    """What each answer must contain: money, counts, percentages or names."""
    invoices = reference.read_invoices()
    account = lambda i: (i["customer"], i["account"])
    accounts = reference.latest(invoices, account)
    recognized = [i for i in invoices if i["status"] in ("paid", "refunded")]
    year = [i for i in recognized if i["date"].year == 2024]

    mrr = {}
    paid = reference.latest([i for i in invoices if i["status"] == "paid"], account)
    for key, i in paid.items():
        if not accounts[key]["churned"]:
            value = Decimal(reference.PRICE[i["plan"]] * i["seats"] * (100 - i["discount"])) / 100
            mrr.setdefault(i["region"], []).append(value)
    best = max(mrr, key=lambda region: sum(mrr[region]) / len(mrr[region]))

    churn = []
    for plan in ("Enterprise", "Starter"):
        group = [i for i in accounts.values() if i["plan"] == plan]
        churn.append(Decimal(100 * sum(i["churned"] for i in group)) / len(group))

    customers = {}
    for i in recognized:
        customers.setdefault(i["customer"], []).append(i)
    ranked = sorted(customers, key=lambda n: (-reference.total(customers[n]), n))[:5]

    refunds = [i for i in invoices if i["status"] == "refunded"]
    stuck = {s: [i for i in invoices if i["status"] == s] for s in ("pending", "failed")}
    both = stuck["pending"] + stuck["failed"]
    return {
        "q1": [reference.total(year)],
        "q2": [best, sum(mrr[best]) / len(mrr[best])],
        "q3": [-reference.total(refunds)],
        "q4": churn,
        "q5": [value for n in ranked for value in (n, reference.total(customers[n]))],
        "q6": [len(both), reference.total(both)]
        + [value for group in stuck.values() for value in (len(group), reference.total(group))],
    }


def missing(expected: list, answer) -> list:
    """Expected values that no result cell holds. Percentages may be 0.1 out."""
    cells = [cell for _, result in answer.results for row in result.rows for cell in row]
    numbers = [
        Decimal(str(c))
        for c in cells
        if isinstance(c, (int, float, Decimal)) and not isinstance(c, bool)
    ]

    def found(value):
        if isinstance(value, str):
            return value in cells
        if isinstance(value, int):
            return value in numbers
        if value < 100:  # a percentage
            return any(abs(n - value) <= Decimal("0.1") for n in numbers)
        return any(abs(n - value) <= 1 for n in numbers)

    return [value for value in expected if not found(value)]


class Recorder:
    """Passes requests to Claude, keeping token use and the model that answered."""

    def __init__(self):
        self._client = anthropic.Anthropic()
        self.beta = self
        self.messages = self
        self.responses = []

    def create(self, **request):
        response = self._client.beta.messages.create(**request)
        self.responses.append(response)
        return response


def main(chosen: list[str]) -> None:
    settings = load_settings()
    client = Recorder()
    model = ClaudeModel(settings.model, settings.log_file, client)
    expected = expected_values()
    lines = ["# Acceptance run", ""]
    cases = [(name, [q]) for name, qs in QUESTIONS.items() for q in qs] + list(BEHAVIOUR.items())

    for name, questions in cases:
        if chosen and name not in chosen:
            continue
        connection, _ = load(settings.data_file)
        assistant = Assistant(connection, model, SYSTEM_PROMPT)
        for question in questions:
            answer = assistant.ask(question)
            gaps = missing(expected.get(name, []), answer)
            verdict = answer.kind
            if name in expected:
                verdict = "PASS" if answer.kind == "query" and not gaps else "CHECK"
            print(f"{name:6} {verdict:8} {question}")
            if answer.kind == "error":
                print(f"       {answer.message}")
            text = render(answer, notes([result for _, result in answer.results]))
            lines += [f"## {name}: {question}", "", f"Verdict: {verdict}"]
            if gaps:
                lines.append(f"Missing: {', '.join(str(gap) for gap in gaps)}")
            lines += ["", "```", text, "```", ""]
            REPORT.write_text("\n".join(lines), encoding="utf-8")

    usage = [r.usage for r in client.responses]
    totals = {
        key: sum(getattr(u, key) or 0 for u in usage)
        for key in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
            "output_tokens",
        )
    }
    print(f"requests: {len(usage)}; answered by: {sorted({r.model for r in client.responses})}")
    print(totals)
    print(f"Report: {REPORT}")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    main(sys.argv[1:])
