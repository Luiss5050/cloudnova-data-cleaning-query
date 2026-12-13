"""Reference answers to the six example questions, for reviewing the app.

This deliberately imports nothing from the app and doesn't use DuckDB: it applies
the rules in specs/spec.md again, in plain Python, straight from the CSV.

    uv run python scripts/reference_results.py

The report is written to data/, which isn't committed, because it names customers.
"""

import csv
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SOURCE = DATA / "cloudnova_invoices.csv"
REPORT = DATA / "reference_results.md"

PLAN = {
    "starter": "Starter", "start": "Starter", "tier 1": "Starter",
    "pro": "Pro", "professional": "Pro", "tier 2": "Pro",
    "enterprise": "Enterprise", "ent": "Enterprise", "tier 3": "Enterprise",
}
STATUS = {
    "paid": "paid", "complete": "paid", "completed": "paid", "success": "paid",
    "pending": "pending", "in_review": "pending", "awaiting": "pending",
    "failed": "failed", "declined": "failed", "error": "failed",
    "refunded": "refunded", "refund": "refunded", "charged_back": "refunded",
    "void": "void", "cancelled": "void", "canceled": "void",
}
FINALITY = {"pending": 1, "failed": 2, "paid": 3, "void": 4, "refunded": 5}
RATE = {"USD": Decimal(1), "EUR": Decimal("1.08"), "GBP": Decimal("1.27")}
PRICE = {"Starter": 49, "Pro": 99, "Enterprise": 299}
DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%b %d %Y", "%m/%d/%Y", "%d-%m-%Y")


def read_date(value):
    for layout in DATE_FORMATS:
        try:
            return datetime.strptime(value.strip(), layout).date()
        except ValueError:
            pass
    raise ValueError(f"Unreadable date: {value!r}")


def read_invoices():
    with open(SOURCE, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    unique = {tuple(row.items()): row for row in rows}.values()

    spelling = {}
    chosen = {}
    for row in unique:
        amount = row["amount"]
        for marker in ("$", "€", "£", "USD", "EUR", "GBP", ",", " "):
            amount = amount.replace(marker, "")
        name = " ".join(row["account_name"].split())
        csat = row["csat_score"].strip()
        invoice = {
            "id": row["invoice_id"].strip(),
            "customer": spelling.setdefault(name.lower(), name),
            "account": row["account_id"].strip(),
            "region": row["region"].strip().upper(),
            "plan": PLAN[row["plan"].strip().lower()],
            "status": STATUS[row["status"].strip().lower()],
            "usd": Decimal(amount) / RATE[row["currency"].strip().upper()],
            "seats": int(row["seats"]),
            "discount": int(row["discount_pct"]),
            "date": read_date(row["invoice_date"]),
            "churned": row["churned"].strip().lower() in ("true", "yes", "1", "y"),
            "csat": int(csat) if csat else None,
        }
        held = chosen.get(invoice["id"])
        if held is None or FINALITY[invoice["status"]] > FINALITY[held["status"]]:
            chosen[invoice["id"]] = invoice
    return list(chosen.values())


def latest(invoices, key):
    """The latest invoice for each key; a tie on date goes to the highest ID."""
    result = {}
    for invoice in sorted(invoices, key=lambda item: (item["date"], item["id"])):
        result[key(invoice)] = invoice
    return result


def money(value):
    return f"USD {value.quantize(Decimal('0.01'), ROUND_HALF_UP):,}"


def total(invoices):
    return sum((invoice["usd"] for invoice in invoices), Decimal(0))


def report(invoices):
    account = lambda invoice: (invoice["customer"], invoice["account"])
    accounts = latest(invoices, account)
    recognized = [i for i in invoices if i["status"] in ("paid", "refunded")]
    lines = ["# Reference results", "", "Calculated from the rules in `specs/spec.md`.", ""]

    def section(title, rule, body):
        lines.extend([f"## {title}", "", f"Rule: {rule}", "", *body, ""])

    year = [i for i in recognized if i["date"].year == 2024]
    paid = [i for i in year if i["status"] == "paid"]
    refunded = [i for i in year if i["status"] == "refunded"]
    section(
        "1. Total recognized revenue in USD for 2024",
        "paid plus refunded (negative) invoices dated 2024.",
        [
            f"**{money(total(year))}**",
            "",
            f"- Paid: {len(paid):,} invoices, {money(total(paid))}",
            f"- Refunded: {len(refunded):,} invoices, {money(total(refunded))}",
        ],
    )

    mrr = defaultdict(list)
    for key, invoice in latest([i for i in invoices if i["status"] == "paid"], account).items():
        if not accounts[key]["churned"]:
            value = Decimal(PRICE[invoice["plan"]] * invoice["seats"] * (100 - invoice["discount"])) / 100
            mrr[invoice["region"]].append(value)
    averages = sorted(
        ((sum(values) / len(values), region, values) for region, values in mrr.items()),
        reverse=True,
    )
    section(
        "2. Region with the highest average MRR per account",
        "latest paid invoice of each account that isn't churned; region from that invoice.",
        [f"**{averages[0][1]}**", "", "| Region | Active accounts | MRR | Average |", "| --- | --- | --- | --- |"]
        + [
            f"| {region} | {len(values):,} | {money(sum(values))} | {money(average)} |"
            for average, region, values in averages
        ],
    )

    refunds = [i for i in invoices if i["status"] == "refunded"]
    section(
        "3. Total given back in refunds",
        "all refunded invoices, shown as a positive figure.",
        [f"**{money(-total(refunds))}** across {len(refunds):,} invoices"],
    )

    body = ["| Plan | Accounts | Churned | Churn rate |", "| --- | --- | --- | --- |"]
    for plan in ("Enterprise", "Starter"):
        group = [i for i in accounts.values() if i["plan"] == plan]
        lost = sum(i["churned"] for i in group)
        body.append(f"| {plan} | {len(group):,} | {lost:,} | {100 * lost / len(group):.2f}% |")
    section(
        "4. Churn rate, Enterprise vs Starter",
        "churned accounts over all accounts; plan and churn from each account's latest invoice.",
        body,
    )

    by_customer = defaultdict(list)
    for invoice in recognized:
        by_customer[invoice["customer"]].append(invoice)
    scores = latest([i for i in invoices if i["csat"] is not None], lambda i: i["customer"])
    ranked = sorted(by_customer, key=lambda name: (-total(by_customer[name]), name))
    body = ["| Rank | Customer | Revenue | Latest CSAT | CSAT ≤ 2 |", "| --- | --- | --- | --- | --- |"]
    for rank, name in enumerate(ranked[:5], start=1):
        score = scores[name]["csat"] if name in scores else None
        flag = "**yes**" if score is not None and score <= 2 else "no"
        body.append(f"| {rank} | {name} | {money(total(by_customer[name]))} | {score or 'none'} | {flag} |")
    body += ["", f"Sixth place, for comparison: {money(total(by_customer[ranked[5]]))}"]
    section(
        "5. Top 5 customers by revenue",
        "all-time recognized revenue by customer name; CSAT from the latest invoice that has one.",
        body,
    )

    body = ["| Status | Invoices | Amount |", "| --- | --- | --- |"]
    stuck = []
    for status in ("pending", "failed"):
        group = [i for i in invoices if i["status"] == status]
        stuck += group
        body.append(f"| {status} | {len(group):,} | {money(total(group))} |")
    body.append(f"| **both** | **{len(stuck):,}** | **{money(total(stuck))}** |")
    section("6. Pending and failed invoices", "all invoices with either status.", body)

    return "\n".join(lines)


if __name__ == "__main__":
    text = report(read_invoices())
    REPORT.write_text(text, encoding="utf-8")
    print(f"Written to {REPORT}")
