"""Turn one raw CSV value into a clean one (spec F2).

Each function returns None for a blank value and raises ValueError for a value
no rule covers, so that it can be reported instead of guessed.
"""

import datetime as dt
import re
from decimal import Decimal


def _lookup(groups: dict) -> dict:
    return {variant: canonical for canonical, variants in groups.items() for variant in variants}


PLANS = _lookup({
    "Starter": ("starter", "start", "tier 1"),
    "Pro": ("pro", "professional", "tier 2"),
    "Enterprise": ("enterprise", "ent", "tier 3"),
})
STATUSES = _lookup({
    "paid": ("paid", "complete", "completed", "success"),
    "pending": ("pending", "in_review", "awaiting"),
    "failed": ("failed", "declined", "error"),
    "refunded": ("refunded", "refund", "charged_back"),
    "void": ("void", "cancelled", "canceled"),
})
BILLING_CYCLES = _lookup({"monthly": ("monthly",), "annual": ("annual", "annually", "yearly")})
CHURNED = _lookup({True: ("true", "yes", "1", "y"), False: ("false", "no", "0", "n")})
PAYMENT_METHODS = _lookup({
    "credit_card": ("credit_card", "credit card"),
    "ach": ("ach",),
    "wire": ("wire", "wire transfer"),
    "invoice": ("invoice",),
})
REGIONS = _lookup({region: (region.lower(),) for region in ("NA", "EMEA", "APAC", "LATAM")})
CURRENCIES = _lookup({code: (code.lower(),) for code in ("USD", "EUR", "GBP")})

CURRENCY_MARKERS = {"$": "USD", "€": "EUR", "£": "GBP", "USD": "USD", "EUR": "EUR", "GBP": "GBP"}
_MARKER = re.compile(r"\$|€|£|USD|EUR|GBP", re.IGNORECASE)
_NUMBER = re.compile(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?")

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DATE_PATTERNS = (
    re.compile(r"(?P<year>\d{4})([-/])(?P<month>\d{2})\2(?P<day>\d{2})"),
    re.compile(r"(?P<month>[A-Za-z]{3}) (?P<day>\d{1,2}) (?P<year>\d{4})"),
    re.compile(r"(?P<month>\d{2})/(?P<day>\d{2})/(?P<year>\d{4})"),
    re.compile(r"(?P<day>\d{2})-(?P<month>\d{2})-(?P<year>\d{4})"),
)


def text(value: str) -> str | None:
    """Trim and collapse repeated spaces."""
    return " ".join(value.split()) or None


def _mapped(value: str, mapping: dict):
    cleaned = text(value)
    if cleaned is None:
        return None
    try:
        return mapping[cleaned.lower()]
    except KeyError:
        raise ValueError(value) from None


def plan(value):
    return _mapped(value, PLANS)


def status(value):
    return _mapped(value, STATUSES)


def billing_cycle(value):
    return _mapped(value, BILLING_CYCLES)


def churned(value):
    return _mapped(value, CHURNED)


def payment_method(value):
    return _mapped(value, PAYMENT_METHODS)


def region(value):
    return _mapped(value, REGIONS)


def currency(value):
    return _mapped(value, CURRENCIES)


def amount(value: str, row_currency: str | None = None) -> Decimal | None:
    """Parse an amount, keeping the sign.

    A symbol or code that contradicts the row's currency is not accepted.
    """
    cleaned = value.strip()
    if not cleaned:
        return None
    markers = {CURRENCY_MARKERS[marker.upper()] for marker in _MARKER.findall(cleaned)}
    if row_currency and markers - {row_currency}:
        raise ValueError(value)
    number = _MARKER.sub("", cleaned).strip()
    if not _NUMBER.fullmatch(number):
        raise ValueError(value)
    return Decimal(number.replace(",", ""))


def date(value: str) -> dt.date | None:
    """YYYY-MM-DD, YYYY/MM/DD, Mon D YYYY, MM/DD/YYYY or DD-MM-YYYY."""
    cleaned = text(value)
    if cleaned is None:
        return None
    for pattern in _DATE_PATTERNS:
        match = pattern.fullmatch(cleaned)
        if match:
            month = match["month"].lower()
            number = int(month) if month.isdigit() else MONTHS.index(month) + 1
            return dt.date(int(match["year"]), number, int(match["day"]))
    raise ValueError(value)


def integer(value: str, low: int = 0, high: int = 1_000_000) -> int | None:
    cleaned = value.strip()
    if not cleaned:
        return None
    number = int(cleaned)
    if not low <= number <= high:
        raise ValueError(value)
    return number


def email(value: str) -> str | None:
    cleaned = text(value)
    return cleaned.replace("_at_", "@") if cleaned else None
