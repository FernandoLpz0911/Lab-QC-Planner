"""Rebuild labqc/data/power.json. Takes about a minute."""

import json
from pathlib import Path

import numpy as np

from labqc.simulate import build_table

OUT = Path(__file__).resolve().parent.parent / "labqc" / "data" / "power.json"

if __name__ == "__main__":
    table = build_table(np.arange(0, 6.01, 0.1), np.arange(1, 6.01, 0.2), labs=50_000, seed=2026)
    OUT.write_text(json.dumps(table, separators=(",", ":")) + "\n")
    print(f"wrote {OUT}")
