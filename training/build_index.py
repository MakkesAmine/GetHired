"""Computes once the vector of every ESCO skill name, so the application only loads them.

    training/.venv/Scripts/python.exe training/build_index.py
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.extraction import SkillIndex, esco_entries
from core.models import MODELS, Embedder

started = time.time()
entries = esco_entries(ROOT / "data" / "raw" / "esco" / "skills.jsonl")
names = sum(len(entry["names"]) for entry in entries)
print(f"{len(entries)} skills, {names} names")
embedder = Embedder()
index = SkillIndex.build(entries, embedder.passages)
index.save(MODELS / "skill-index")
size = sum(file.stat().st_size for file in (MODELS / "skill-index").iterdir())
print(f"saved to models/skill-index: {size / 1e6:.0f} MB, in {time.time() - started:.0f} s")
