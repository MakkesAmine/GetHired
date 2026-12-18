"""Writes the slim list of skills the quiz reads (descriptions in English and French), once:

    uv run python training/build_catalog.py

From the ESCO file of data/raw/esco (about 19 MB) to models/skill-index/catalog.jsonl (a third of
that), which the deployed server reads: it has the models, not the raw data.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.quiz.skills import CATALOG_FILE, ESCO_FILE, write_catalog

count = write_catalog(ESCO_FILE, CATALOG_FILE)
print(f"{count} skills -> {CATALOG_FILE.relative_to(ROOT)} ({CATALOG_FILE.stat().st_size / 1e6:.1f} MB)")
