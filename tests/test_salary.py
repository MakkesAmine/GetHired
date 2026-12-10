"""Turning the salary label of a French offer into a yearly gross amount in euros."""

import pytest

from ml.salary import parse_salary


@pytest.mark.parametrize(
    ("label", "yearly"),
    [
        ("Annuel de 30000.0 Euros à 36000.0 Euros", 33000),
        ("Annuel de 30000.0 Euros à 36000.0 Euros sur 13.0 mois", 33000),
        ("Mensuel de 2000.0 Euros sur 12.0 mois", 24000),
        ("Mensuel de 2000.0 Euros à 2200.0 Euros sur 13.0 mois", 27300),
        ("Mensuel de 2000.0 Euros", 24000),
        ("Horaire de 12.0 Euros sur 12.0 mois", 21840.48),
        ("Horaire de 12.0 Euros à 14.0 Euros", 23660.52),
        ("Annuel de 3.5E+4 Euros", 35000),
    ],
)
def test_reads_a_yearly_gross_salary(label, yearly):
    assert parse_salary(label) == pytest.approx(yearly, abs=0.01)


@pytest.mark.parametrize(
    "label",
    [
        "Cachet de 100.0 Euros",
        "Annuel de 12.0 Euros",
        "Annuel de 900000.0 Euros",
        "Annuel de 35.0 Euros à 40000.0 Euros",
        "Mensuel de 35000.0 Euros sur 12.0 mois",
        "À négocier",
        "",
        None,
        float("nan"),
    ],
)
def test_gives_no_salary_rather_than_a_wrong_one(label):
    assert parse_salary(label) is None
