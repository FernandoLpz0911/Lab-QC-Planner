"""Put stored results together into runs and check them."""

import sqlite3
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from itertools import groupby
from math import sqrt

from labqc import store
from labqc.planner import allowable_error
from labqc.rules import check_run, likely_cause

RUN_LENGTH = timedelta(minutes=30)
DEFAULT_RULES = ("1-3s", "2-2s", "R-4s", "4-1s", "10x")


def split_runs(rows: Iterable[dict]) -> Iterator[list[dict]]:
    """Group results into runs. Analyzers often write each level a few minutes apart, so a run
    is every level measured within 30 minutes. A level that comes back starts a new run."""
    run: list[dict] = []
    start = None
    for row in rows:
        when = datetime.fromisoformat(row["measured_at"])
        if run and (when - start > RUN_LENGTH or row["level"] in {r["level"] for r in run}):
            yield run
            run = []
        if not run:
            start = when
        run.append(row)
    if run:
        yield run


def review(conn: sqlite3.Connection, test: str, rules=DEFAULT_RULES) -> dict:
    """Every run of a test with the rules it breaks.

    A new lot of either control starts a new
    history. Results are only judged once their lot has a target.
    """
    runs = []
    history: list[dict[int, float]] = []
    lots: dict[int, str] = {}
    for group in split_runs(store.results(conn, test)):
        controls = []
        z = {}
        for row in sorted(group, key=lambda r: r["level"]):
            if lots.get(row["level"], row["lot"]) != row["lot"]:
                history = []
            lots[row["level"]] = row["lot"]
            score = None if row["mean"] is None else (row["value"] - row["mean"]) / row["sd"]
            if score is not None:
                z[row["level"]] = score
            controls.append(
                {
                    "level": row["level"],
                    "lot": row["lot"],
                    "value": row["value"],
                    "z": None if score is None else round(score, 2),
                }
            )
        violations = check_run(z, history, rules)
        history = [] if violations else [*history[-9:], z]
        runs.append(
            {
                "measured_at": group[0]["measured_at"],
                "controls": controls,
                "broken": [{"rule": v.rule, "levels": list(v.levels)} for v in violations],
                "cause": likely_cause(violations),
            }
        )
    return {"test": test, "rules": list(rules), "levels": levels(conn, test), "runs": runs}


def levels(conn: sqlite3.Connection, test: str) -> list[dict]:
    """The spread of each control level, taken over all lots around each lot's own mean.

    Rejected runs are included. Leaving them out would make the test look steadier than it is.
    """
    out = []
    rows = sorted(store.results(conn, test), key=lambda r: r["level"])
    for level, group in groupby(rows, key=lambda r: r["level"]):
        by_lot: dict[str, list[float]] = {}
        for row in group:
            by_lot.setdefault(row["lot"], []).append(row["value"])
        values = [v for lot in by_lot.values() for v in lot]
        average = sum(values) / len(values)
        squares = sum((v - sum(lot) / len(lot)) ** 2 for lot in by_lot.values() for v in lot)
        freedom = len(values) - len(by_lot)
        cv = 100 * sqrt(squares / freedom) / average if freedom > 0 and average > 0 else None
        allowable = allowable_error(test, average)
        out.append(
            {
                "level": level,
                "mean": round(average, 3),
                "cv": None if cv is None else round(cv, 2),
                "allowable": None if allowable is None else round(allowable, 2),
            }
        )
    return out
