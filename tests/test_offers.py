"""Reading job offers: safe columns only, duplicates removed, split by date."""

import pandas as pd
import pytest

from ml import offers as O


def row(**changes):
    base = {
        "intitule": "Cuisinier",
        "description": "Préparer les plats du service.",
        "romeCode": "G1602",
        "dateCreation": "2026-03-01T10:00:00.000Z",
        "contact.courriel": "someone" + "@" + "example.com",
    }
    return {**base, **changes}


def write_offers(folder, rows, name="train-00000.parquet"):
    pd.DataFrame(rows).to_parquet(folder / name)
    return folder


def test_loads_a_light_card_per_offer_without_its_text(tmp_path):
    offers = O.load_offers(write_offers(tmp_path, [row()]))
    assert list(offers.columns) == ["row", "rome_code", "created_at", "sector", "fingerprint"]
    assert offers.loc[0, "sector"] == "G"


def test_adds_the_text_of_the_chosen_offers_only(tmp_path):
    write_offers(tmp_path, [row(intitule="Cuisinier"), row(intitule="Serveur")])
    write_offers(
        tmp_path, [row(intitule="Maçon"), row(intitule="Infirmier")], name="train-00001.parquet"
    )
    offers = O.load_offers(tmp_path)
    first, second = O.add_texts(tmp_path, offers.iloc[[3, 0]], offers.iloc[[2]])
    assert first.title.tolist() == ["Infirmier", "Cuisinier"]
    assert second.title.tolist() == ["Maçon"]
    assert second.description.tolist() == ["Préparer les plats du service."]


def test_the_text_still_matches_after_offers_are_dropped(tmp_path):
    folder = write_offers(tmp_path, [row(romeCode="Z1234"), row(description="Le bon texte")])
    (offers,) = O.add_texts(folder, O.load_offers(folder))
    assert offers.description.tolist() == ["Le bon texte"]


@pytest.mark.parametrize(
    "column", ["contact.courriel", "contact.nom", "agence.telephone", "entreprise.nom"]
)
def test_refuses_to_load_personal_columns(tmp_path, column):
    with pytest.raises(ValueError, match="personal"):
        O.load_offers(write_offers(tmp_path, [row()]), extra_columns=[column])


def test_loads_extra_columns_under_their_own_name(tmp_path):
    folder = write_offers(tmp_path, [row(**{"salaire.libelle": "Annuel de 30000.0 Euros"})])
    offers = O.load_offers(folder, extra_columns=["salaire.libelle"])
    assert offers.loc[0, "salaire.libelle"] == "Annuel de 30000.0 Euros"


@pytest.mark.parametrize("code", ["", None, "Z1234"])
def test_drops_offers_without_a_known_sector(tmp_path, code):
    offers = O.load_offers(write_offers(tmp_path, [row(), row(romeCode=code)]))
    assert len(offers) == 1


def test_there_are_fourteen_sectors():
    assert sorted(O.SECTORS) == list("ABCDEFGHIJKLMN")


def test_dedup_key_ignores_case_punctuation_and_numbers():
    assert O.dedup_key("Dev", "Réf 123 : poste.") == O.dedup_key("DEV", "réf 456   poste")


def test_dedup_key_keeps_different_offers_apart():
    plates = "Préparer les plats."
    assert O.dedup_key("Cuisinier", plates) != O.dedup_key("Serveur", plates)


def test_empty_title_and_description_do_not_crash(tmp_path):
    folder = write_offers(tmp_path, [row(intitule=None, description=None)])
    offers = O.load_offers(folder)
    assert len(O.drop_duplicate_offers(offers)) == 1
    (texted,) = O.add_texts(folder, offers)
    assert texted.title.tolist() == [""]
    assert texted.description.tolist() == [""]


def test_keeps_the_oldest_of_two_duplicates(tmp_path):
    rows = [
        row(dateCreation="2026-05-01T00:00:00.000Z", description="Poste 2"),
        row(dateCreation="2026-02-01T00:00:00.000Z", description="Poste 1"),
    ]
    kept = O.drop_duplicate_offers(O.load_offers(write_offers(tmp_path, rows)))
    assert len(kept) == 1
    assert kept.iloc[0]["created_at"].startswith("2026-02")


@pytest.mark.parametrize(
    ("label", "years"),
    [
        ("Débutant accepté", 0.0),
        ("3 An(s)", 3.0),
        ("6 Mois", 0.5),
        ("2 An(s) - sur poste similaire", 2.0),
        ("Expérience exigée", None),
        ("", None),
        (None, None),
        (float("nan"), None),
    ],
)
def test_reads_the_required_years_of_experience(label, years):
    assert O.experience_years(label) == years


def test_split_by_date_puts_the_newest_offers_in_the_test_set(tmp_path):
    rows = [
        row(dateCreation=f"2026-0{month}-01T00:00:00.000Z", description=f"offre {chr(96 + month)}")
        for month in range(1, 7)
    ]
    train, test = O.split_by_date(O.load_offers(write_offers(tmp_path, rows)), test_share=0.33)
    assert (len(train), len(test)) == (4, 2)
    assert train["created_at"].max() < test["created_at"].min()
