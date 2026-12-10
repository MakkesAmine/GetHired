"""Turns the salary text of a French job offer into a yearly gross amount in euros.

Examples of labels: "Annuel de 30000.0 Euros à 36000.0 Euros",
"Mensuel de 2000.0 Euros sur 13.0 mois", "Horaire de 12.0 Euros".
"""

from __future__ import annotations

import re

HOURS_PER_MONTH = 151.67  # a French full-time month (35 hours a week)
LOWEST, HIGHEST = 15_000, 200_000  # outside this, the label is almost surely a typing error

_AMOUNT = r"(\d+(?:\.\d+)?(?:E\+?\d+)?)"
_LABEL = re.compile(
    rf"(Annuel|Mensuel|Horaire) de {_AMOUNT} Euros"
    rf"(?: à {_AMOUNT} Euros)?"
    r"(?: sur (\d+(?:\.\d+)?) mois)?"
)


def parse_salary(label: str | None) -> float | None:
    """Yearly gross salary (middle of the range), or None when the label cannot be trusted."""
    if not isinstance(label, str):
        return None
    match = _LABEL.fullmatch(label.strip())
    if not match:
        return None
    period, low, high, months_text = match.groups()
    months = float(months_text or 12)
    per_year = {"Annuel": 1.0, "Mensuel": months, "Horaire": HOURS_PER_MONTH * months}[period]
    bounds = [float(amount) * per_year for amount in (low, high or low)]
    if not all(LOWEST <= amount <= HIGHEST for amount in bounds):
        return None
    return sum(bounds) / 2
