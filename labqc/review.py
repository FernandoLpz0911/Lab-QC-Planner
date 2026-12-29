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
    """Every run of a test with the rules it breaks, and the problems those runs add up to.

    Earlier runs stop counting when a control gets a new lot, and after a run that someone wrote
    down a fix for. Results are only judged once their lot has a target.
    """
    rows = store.results(conn, test)
    fixes = store.fixes(conn, test)
    runs, problems = [], []
    problem: dict | None = None
    history: list[dict[int, float]] = []
    lots: dict[int, str] = {}
    for group in split_runs(rows):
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
        run = {
            "measured_at": group[0]["measured_at"],
            "controls": controls,
            "broken": [{"rule": v.rule, "levels": list(v.levels)} for v in violations],
        }
        runs.append(run)

        fix = next((fixes[r["measured_at"]] for r in group if r["measured_at"] in fixes), None)
        if violations or fix:
            if problem is None:
                problem = {"first": run, "runs": 0, "violations": []}
                problems.append(problem)
            problem["runs"] += 1
            problem["last"] = run["measured_at"]
            problem["violations"] += violations
            problem["fix"] = fix
        # A run that passes or a fix ends the problem. The next bad run is a new one.
        if fix or not violations:
            problem = None
        history = [] if fix else [*history[-9:], z]
    return {
        "test": test,
        "rules": list(rules),
        "levels": levels(test, rows),
        "lots": _lots(rows),
        "runs": runs,
        "problems": [_describe(p, rules) for p in problems],
    }


def _describe(problem: dict, rules: Iterable[str]) -> dict:
    violations = problem.pop("violations")
    broken = {v.rule for v in violations}
    return {
        **problem,
        "rules": [rule for rule in rules if rule in broken],
        "cause": likely_cause(violations),
    }


def _lots(rows: Iterable[dict]) -> list[dict]:
    """Each lot of control material with its target, newest first within a level."""
    lots: dict[tuple, dict] = {}
    for row in rows:
        lot = lots.setdefault(
            (row["level"], row["lot"]),
            {k: row[k] for k in ("level", "lot", "mean", "sd")}
            | {"assigned": bool(row["assigned"]), "results": 0},
        )
        lot["results"] += 1
        lot["last"] = row["measured_at"]
    newest = sorted(lots.values(), key=lambda lot: lot["last"], reverse=True)
    return sorted(newest, key=lambda lot: lot["level"])


def all_problems(conn: sqlite3.Connection, rules=DEFAULT_RULES) -> list[dict]:
    """One flat row per problem, for all tests."""
    out = []
    for test in store.test_names(conn):
        for p in review(conn, test, rules)["problems"]:
            fix = p["fix"] or {}
            out.append(
                {
                    "test": test,
                    "first_run": p["first"]["measured_at"],
                    "last_run": p["last"],
                    "runs": p["runs"],
                    "rules": " ".join(p["rules"]),
                    "likely_error": p["cause"],
                    "status": "closed" if fix else "open",
                    **{k: fix.get(k, "") for k in ("cause", "action", "initials", "fixed_at")},
                }
            )
    return out


def levels(test: str, rows: Iterable[dict]) -> list[dict]:
    """The spread of each control level, taken over all lots around each lot's own mean.

    Rejected runs are included. Leaving them out would make the test look steadier than it is.
    """
    out = []
    rows = sorted(rows, key=lambda r: r["level"])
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
