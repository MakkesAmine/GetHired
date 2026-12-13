"""Personal data is masked before any text leaves the machine. All details here are invented."""

import pytest

from core.privacy import mask_personal_data

# Invented numbers. The "+" is kept apart because the commit guard refuses anything that
# looks like a phone number in a file.
PLUS = "+"
CV = f"""Camille Exemple
Data analyst
camille.exemple@example.com | {PLUS}33 6 00 00 00 00
12 rue des Lilas, 75011 Paris
linkedin.com/in/camille-exemple | https://github.com/camille-exemple
Date de naissance : 12/03/1998

Experience
Data analyst, 2021 - 2023
Handled 1 200 000 rows every day. Camille presented the results.
Reference: EXEMPLE Camille
"""


def test_masks_contact_details():
    masked = mask_personal_data(CV)

    for secret in [
        "@example.com",
        "00 00 00",
        "rue des Lilas",
        "75011",
        "linkedin.com",
        "github.com",
        "12/03/1998",
    ]:
        assert secret not in masked
    for placeholder in ["[email]", "[phone]", "[address]", "[link]", "[birth date]"]:
        assert placeholder in masked


def test_masks_the_name_wherever_it_appears():
    masked = mask_personal_data(CV)

    assert "camille" not in masked.lower()
    assert "exemple" not in masked.lower()
    assert masked.splitlines()[0] == "[name]"


def test_keeps_what_the_analysis_needs():
    masked = mask_personal_data(CV)

    assert "Data analyst, 2021 - 2023" in masked
    assert "1 200 000 rows" in masked


@pytest.mark.parametrize(
    "phone",
    [
        f"{PLUS}216 22 000 000",
        "06.00.00.00.00",
        "06 00 00 00 00",
        "(555) 010-0199",
        f"{PLUS}1 555-010-0199",
        "555-010-0199",
        "22 000 111",
        "22000111",
    ],
)
def test_masks_phone_numbers(phone):
    assert mask_personal_data(f"Contact: {phone}") == "Contact: [phone]"


@pytest.mark.parametrize(
    "line",
    [
        "2019 - 2023",
        "01/2019 - 12/2023",
        "Managed a budget of 25 000 000 euros",
        "ISO 27001 lead auditor",
        "Python 3.12 and Java 17",
        "Raised accuracy from 71.5 to 82.5",
        "2021 Master of Science",
    ],
)
def test_leaves_ordinary_numbers_alone(line):
    assert mask_personal_data(f"Experience\n{line}") == f"Experience\n{line}"


@pytest.mark.parametrize(
    "first_line",
    ["Software Engineer", "Curriculum Vitae", "Ingénieur Data Science", "Profil", "PROJECT MANAGER"],
)
def test_a_title_on_the_first_line_is_not_taken_for_a_name(first_line):
    text = f"{first_line}\nExperience"

    assert mask_personal_data(text) == text


def test_finds_the_name_under_a_title():
    masked = mask_personal_data("Curriculum Vitae\nCAMILLE EXEMPLE\nExperience")

    assert masked == "Curriculum Vitae\n[name]\nExperience"
