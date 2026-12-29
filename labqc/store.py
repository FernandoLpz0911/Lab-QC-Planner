"""Reading control results from CSV files and keeping them in SQLite."""

import csv
import io
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from math import isfinite
from pathlib import Path
from statistics import mean, stdev

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()
COLUMNS = ("test", "level", "lot", "measured_at", "value")
BASELINE_RESULTS = 20


class ImportProblem(ValueError):
    """Something in the file is wrong. The message names the line."""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def read_csv(text: str) -> list[dict]:
    """Parse and check every row before anything is saved, so a bad file changes nothing."""
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    names = {(name or "").strip().lower(): name for name in reader.fieldnames or []}
    missing = [c for c in COLUMNS if c not in names]
    if missing:
        raise ImportProblem(f"Missing columns: {', '.join(missing)}")
    rows = []
    for raw in reader:
        row = {c: (raw[names[c]] or "").strip() for c in COLUMNS}
        try:
            rows.append(_parse_row(row))
        except ValueError as problem:
            raise ImportProblem(f"Line {reader.line_num}: {problem}") from None
    return rows


def _parse_row(row: dict[str, str]) -> dict:
    if not row["test"]:
        raise ValueError("the test name is empty")
    try:
        when = datetime.fromisoformat(row["measured_at"])
    except ValueError:
        raise ValueError(f"'{row['measured_at']}' is not a date like 2026-03-01 08:00") from None
    try:
        level, value = int(row["level"]), float(row["value"])
    except ValueError:
        raise ValueError("level and value must be numbers") from None
    if not isfinite(value):
        raise ValueError("value must be a number")
    measured_at = when.replace(tzinfo=None).isoformat(" ", "minutes")
    return {**row, "level": level, "value": value, "measured_at": measured_at}


def save_results(conn: sqlite3.Connection, rows: Sequence[dict]) -> int:
    """Save results and set targets for lots that now have enough of them.

    Importing the same file twice changes nothing. Returns how many rows were new. If a level
    has two different results at one time, nothing is saved, because one would be lost.
    """
    before = conn.total_changes
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO control_result VALUES "
            "(:test, :level, :lot, :measured_at, :value)",
            rows,
        )
        added = conn.total_changes - before
        for row in rows:
            saved = conn.execute(
                "SELECT lot, value FROM control_result "
                "WHERE test = :test AND level = :level AND measured_at = :measured_at",
                row,
            ).fetchone()
            if tuple(saved) != (row["lot"], row["value"]):
                raise ImportProblem(
                    f"{row['test']} level {row['level']} has two different results at "
                    f"{row['measured_at']}. Nothing was saved."
                )
        _set_missing_targets(conn)
    return added


def set_target(
    conn: sqlite3.Connection, test: str, level: int, lot: str, target_mean: float, sd: float
) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO target VALUES (?, ?, ?, ?, ?)",
            (test, level, lot, target_mean, sd),
        )


def _set_missing_targets(conn: sqlite3.Connection) -> None:
    lots = conn.execute(
        "SELECT DISTINCT test, level, lot FROM control_result "
        "EXCEPT SELECT test, level, lot FROM target"
    ).fetchall()
    for lot in lots:
        first = [
            r["value"]
            for r in conn.execute(
                "SELECT value FROM control_result WHERE test = ? AND level = ? AND lot = ? "
                "ORDER BY measured_at LIMIT ?",
                (*lot, BASELINE_RESULTS),
            )
        ]
        if len(first) == BASELINE_RESULTS and stdev(first) > 0:
            conn.execute(
                "INSERT INTO target VALUES (?, ?, ?, ?, ?)", (*lot, mean(first), stdev(first))
            )


def test_names(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT test FROM control_result ORDER BY 1")]


def results(conn: sqlite3.Connection, test: str) -> list[dict]:
    """Every result of a test with its target, oldest first."""
    return [
        dict(r)
        for r in conn.execute(
            "SELECT r.*, t.mean, t.sd FROM control_result AS r "
            "LEFT JOIN target AS t USING (test, level, lot) "
            "WHERE test = ? ORDER BY measured_at, level",
            (test,),
        )
    ]


def monthly_summary(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute("SELECT * FROM monthly_summary ORDER BY test, level, month, lot")
    ]
