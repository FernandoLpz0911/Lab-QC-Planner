"""Reading results and targets from CSV files and keeping them in SQLite."""

import csv
import io
import sqlite3
from collections.abc import Callable, Sequence
from datetime import datetime
from math import isfinite
from pathlib import Path
from statistics import mean, stdev

MIGRATIONS = [p.read_text() for p in sorted((Path(__file__).parent / "migrations").glob("*.sql"))]
COLUMNS = ("test", "level", "lot", "measured_at", "value")
TARGET_COLUMNS = ("test", "level", "lot", "mean", "sd")
OPTIONAL = "analyzer"  # labs with one analyzer can leave this column out
BASELINE_RESULTS = 20


class AlreadyFixed(ValueError):
    """Someone already wrote down what they did about this run."""


class ImportProblem(ValueError):
    """Something in the file is wrong. The message names the line."""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Run the migrations this database has not had yet."""

    def version() -> int:
        return conn.execute("PRAGMA user_version").fetchone()[0]

    if version() == len(MIGRATIONS):
        return
    with conn:
        # Two programs can open a new database at once, so check again after locking it.
        conn.execute("BEGIN IMMEDIATE")
        for number, script in enumerate(MIGRATIONS[version() :], start=version() + 1):
            for statement in script.split(";"):
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {number}")


def read_csv(text: str) -> list[dict]:
    return _read_rows(text, COLUMNS, _parse_result)


def read_targets(text: str) -> list[dict]:
    return _read_rows(text, TARGET_COLUMNS, _parse_target)


def _read_rows(text: str, columns: Sequence[str], parse: Callable[[dict], dict]) -> list[dict]:
    """Parse and check every row before anything is saved, so a bad file changes nothing."""
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    names = {(name or "").strip().lower(): name for name in reader.fieldnames or []}
    missing = [c for c in columns if c not in names]
    if missing:
        raise ImportProblem(f"Missing columns: {', '.join(missing)}")
    rows = []
    for raw in reader:
        row = {c: (raw[names[c]] or "").strip() for c in columns}
        row[OPTIONAL] = (raw[names[OPTIONAL]] or "").strip() if OPTIONAL in names else ""
        try:
            if not row["test"]:
                raise ValueError("the test name is empty")
            rows.append(parse(row))
        except ValueError as problem:
            raise ImportProblem(f"Line {reader.line_num}: {problem}") from None
    return rows


def _parse_result(row: dict[str, str]) -> dict:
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


def _parse_target(row: dict[str, str]) -> dict:
    try:
        target = {**row, "level": int(row["level"])}
        target |= {"mean": float(row["mean"]), "sd": float(row["sd"])}
    except ValueError:
        raise ValueError("level, mean and sd must be numbers") from None
    _check_target(target["mean"], target["sd"])
    return target


def _check_target(target_mean: float, sd: float) -> None:
    if not (isfinite(target_mean) and isfinite(sd) and sd > 0):
        raise ValueError("the mean must be a number and the SD must be more than 0")


def save_results(conn: sqlite3.Connection, rows: Sequence[dict]) -> int:
    """Save results and set targets for lots that now have enough of them.

    Importing the same file twice changes nothing. Returns how many rows were new. If a level
    has two different results at one time, nothing is saved, because one would be lost.
    """
    before = conn.total_changes
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO control_result VALUES "
            "(:test, :analyzer, :level, :lot, :measured_at, :value)",
            rows,
        )
        added = conn.total_changes - before
        for row in rows:
            saved = conn.execute(
                "SELECT lot, value FROM control_result "
                "WHERE test = :test AND analyzer = :analyzer AND level = :level "
                "AND measured_at = :measured_at",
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
    conn: sqlite3.Connection,
    test: str,
    level: int,
    lot: str,
    mean: float,
    sd: float,
    analyzer: str = "",
) -> None:
    _check_target(mean, sd)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO target VALUES (?, ?, ?, ?, ?, ?, 1)",
            (test, analyzer, level, lot, mean, sd),
        )


def clear_target(
    conn: sqlite3.Connection, test: str, level: int, lot: str, analyzer: str = ""
) -> None:
    """Forget a target the lab gave and go back to the lot's first 20 results."""
    with conn:
        conn.execute(
            "DELETE FROM target WHERE test = ? AND analyzer = ? AND level = ? AND lot = ?",
            (test, analyzer, level, lot),
        )
        _set_missing_targets(conn)


def _set_missing_targets(conn: sqlite3.Connection) -> None:
    lots = conn.execute(
        "SELECT DISTINCT test, analyzer, level, lot FROM control_result "
        "EXCEPT SELECT test, analyzer, level, lot FROM target"
    ).fetchall()
    for lot in lots:
        first = [
            r["value"]
            for r in conn.execute(
                "SELECT value FROM control_result "
                "WHERE test = ? AND analyzer = ? AND level = ? AND lot = ? "
                "ORDER BY measured_at LIMIT ?",
                (*lot, BASELINE_RESULTS),
            )
        ]
        if len(first) == BASELINE_RESULTS and stdev(first) > 0:
            conn.execute(
                "INSERT INTO target VALUES (?, ?, ?, ?, ?, ?, 0)", (*lot, mean(first), stdev(first))
            )


def test_names(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT test FROM control_result ORDER BY 1")]


def analyzers(conn: sqlite3.Connection, test: str) -> list[str]:
    """The analyzers that run a test, first added first."""
    rows = conn.execute(
        "SELECT analyzer FROM control_result WHERE test = ? GROUP BY analyzer ORDER BY min(rowid)",
        (test,),
    )
    return [r[0] for r in rows]


def pairs(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Every test with every analyzer that runs it."""
    return [(test, analyzer) for test in test_names(conn) for analyzer in analyzers(conn, test)]


def results(conn: sqlite3.Connection, test: str, analyzer: str = "") -> list[dict]:
    """Every result of a test on one analyzer with its target, oldest first."""
    return [
        dict(r)
        for r in conn.execute(
            "SELECT r.*, t.mean, t.sd, t.assigned FROM control_result AS r "
            "LEFT JOIN target AS t USING (test, analyzer, level, lot) "
            "WHERE test = ? AND analyzer = ? ORDER BY measured_at, level",
            (test, analyzer),
        )
    ]


def add_fix(
    conn: sqlite3.Connection,
    test: str,
    measured_at: str,
    cause: str,
    action: str,
    initials: str,
    analyzer: str = "",
) -> None:
    now = datetime.now().isoformat(" ", "minutes")
    try:
        with conn:
            conn.execute(
                "INSERT INTO fix VALUES (?, ?, ?, ?, ?, ?, ?)",
                (test, analyzer, measured_at, cause, action, initials, now),
            )
    except sqlite3.IntegrityError:
        raise AlreadyFixed("Someone already wrote down what they did about this run.") from None


def fixes(conn: sqlite3.Connection, test: str, analyzer: str = "") -> dict[str, dict]:
    """What was done about each run, by the time of the run."""
    rows = conn.execute(
        "SELECT measured_at, cause, action, initials, fixed_at FROM fix "
        "WHERE test = ? AND analyzer = ?",
        (test, analyzer),
    )
    return {r["measured_at"]: dict(r) for r in rows}


def monthly_summary(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM monthly_summary ORDER BY test, analyzer, level, month, lot"
        )
    ]
