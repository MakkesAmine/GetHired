"""The French job offers: only the columns we need, copies removed, split by date.

The raw files also hold contact names, e-mails and phone numbers. They are never read.

The text of 600,000 offers takes several gigabytes, so the files are read a few thousand rows at a
time: `load_offers` keeps a light card per offer, and `add_texts` fetches the text of the offers
that are actually used.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

# The first letter of the ROME job code gives the sector.
SECTORS = {
    "A": "Agriculture and animal care",
    "B": "Arts and crafts",
    "C": "Banking, insurance, real estate",
    "D": "Sales and retail",
    "E": "Communication and media",
    "F": "Construction",
    "G": "Hospitality and tourism",
    "H": "Industry",
    "I": "Installation and maintenance",
    "J": "Health",
    "K": "Personal and community services",
    "L": "Performing arts",
    "M": "Business support and IT",
    "N": "Transport and logistics",
}

_COLUMNS = {
    "intitule": "title",
    "description": "description",
    "romeCode": "rome_code",
    "dateCreation": "created_at",
}
_PERSONAL_PREFIXES = ("contact", "agence", "entreprise")
_ROWS_AT_A_TIME = 20_000


def _read_in_pieces(folder: Path, columns: list[str]) -> Iterator[tuple[np.ndarray, pd.DataFrame]]:
    """The raw files piece by piece, each with the position of its rows in the whole data set."""
    files = sorted(Path(folder).glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet file in {folder}: run exploration/download.py first")
    first = 0
    for file in files:
        for batch in pq.ParquetFile(file).iter_batches(_ROWS_AT_A_TIME, columns=columns):
            yield np.arange(first, first + batch.num_rows), batch.to_pandas()
            first += batch.num_rows


def load_offers(folder: Path, extra_columns: Sequence[str] = ()) -> pd.DataFrame:
    """A card per offer with a known sector, without its text.

    Columns: row, rome_code, created_at, sector, fingerprint (the same for two copies), then the
    extra columns asked for.
    """
    for column in extra_columns:
        if column.startswith(_PERSONAL_PREFIXES):
            raise ValueError(f"{column} holds personal or company data and is never loaded")
    pieces = []
    for rows, piece in _read_in_pieces(folder, [*_COLUMNS, *extra_columns]):
        piece = piece.rename(columns=_COLUMNS).assign(row=rows)
        piece["sector"] = piece.rome_code.fillna("").str[:1]
        piece = piece[piece.sector.isin(list(SECTORS))]
        texts = zip(piece.title.fillna(""), piece.description.fillna(""))
        piece = piece.assign(fingerprint=[_fingerprint(title, text) for title, text in texts])
        pieces.append(
            piece[["row", "rome_code", "created_at", "sector", "fingerprint", *extra_columns]]
        )
    return pd.concat(pieces, ignore_index=True)


def add_texts(folder: Path, *frames: pd.DataFrame) -> list[pd.DataFrame]:
    """The same offers with their title and description, reading the files once for all frames."""
    wanted = np.unique(np.concatenate([frame.row.to_numpy() for frame in frames]))
    found = []
    for rows, piece in _read_in_pieces(folder, ["intitule", "description"]):
        keep = np.isin(rows, wanted)
        if keep.any():
            found.append(piece[keep].set_axis(rows[keep]))
    texts = pd.concat(found).rename(columns=_COLUMNS).fillna("")
    return [
        frame.assign(
            # `.array` keeps the compact storage; converting to Python strings doubles memory.
            title=texts.title.loc[frame.row].array,
            description=texts.description.loc[frame.row].array,
        )
        for frame in frames
    ]


def dedup_key(title: str, description: str) -> str:
    """The same key for two offers that differ only by case, punctuation or numbers."""
    text = re.sub(r"\d+", "0", f"{title} {description}".lower())
    return re.sub(r"[\W_]+", " ", text).strip()


def _fingerprint(title: str, description: str) -> int:
    """The deduplication key as a 64-bit number, much smaller than the text itself."""
    digest = hashlib.sha1(dedup_key(title, description).encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def drop_duplicate_offers(offers: pd.DataFrame) -> pd.DataFrame:
    """Keep only the oldest offer of each group of copies."""
    ordered = offers.sort_values("created_at", kind="stable")
    return ordered[~ordered.fingerprint.duplicated()].reset_index(drop=True)


def split_by_date(
    offers: pd.DataFrame, test_share: float = 0.2
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Older offers to learn from, newer ones to test on: nothing from the future leaks back."""
    ordered = offers.sort_values("created_at", kind="stable")
    cutoff = ordered.created_at.iloc[int(len(ordered) * (1 - test_share))]
    older = ordered[ordered.created_at < cutoff]
    newer = ordered[ordered.created_at >= cutoff]
    return older.reset_index(drop=True), newer.reset_index(drop=True)


def experience_years(label: str | None) -> float | None:
    """Years of experience asked for: 0 for beginners, None when the offer does not say."""
    if not isinstance(label, str):
        return None
    if label.startswith("Débutant"):
        return 0.0
    match = re.match(r"\s*(\d+)\s*(An|Mois)", label)
    if not match:
        return None
    number = float(match.group(1))
    return number if match.group(2) == "An" else number / 12
