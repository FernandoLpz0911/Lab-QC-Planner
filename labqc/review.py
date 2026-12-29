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


def review(conn: sqlite3.Connection, test: str, rules=DEFAULT_RULES, analyzer: str = "") -> dict:
    """Every run of a test on one analyzer, the rules it breaks, and the problems that adds up to.

    Earlier runs stop counting when a control gets a new lot, and after a run that someone wrote
    down a fix for. Results are only judged once their lot has a target.
    """
    rows = store.results(conn, test, analyzer)
    fixes = store.fixes(conn, test, analyzer)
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
        "analyzer": analyzer,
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
    """One flat row per problem, for all tests and analyzers."""
    out = []
    for test, analyzer in store.pairs(conn):
        for p in review(conn, test, rules, analyzer)["problems"]:
            fix = p["fix"] or {}
            out.append(
                {
                    "test": test,
                    "analyzer": analyzer,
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


def compare_analyzers(conn: sqlite3.Connection, test: str) -> list[dict]:
    """The spread of each level on each analyzer, and how far the analyzers are apart.

    Only results from the same lot can be compared, because every lot has its own true value. So
    this uses the newest lot that at least two analyzers measured.
    """
    rows = {name: store.results(conn, test, name) for name in store.analyzers(conn, test)}
    out = [
        {"analyzer": name, **level, "lot": None, "lot_mean": None, "difference": None}
        for name, found in rows.items()
        for level in levels(test, found)
    ]
    for level in {entry["level"] for entry in out}:
        lot, means = _shared_lot(rows, level)
        middle = sum(means.values()) / len(means) if means else 0
        for entry in out:
            if entry["level"] == level and entry["analyzer"] in means and middle > 0:
                mean = means[entry["analyzer"]]
                entry |= {
                    "lot": lot,
                    "lot_mean": round(mean, 3),
                    "difference": round(100 * (mean - middle) / middle, 2),
                }
    return sorted(out, key=lambda entry: entry["level"])


def _shared_lot(rows: dict[str, list[dict]], level: int) -> tuple[str, dict[str, float]]:
    """The newest lot of a level on two or more analyzers, and its mean on each of them."""
    values: dict[str, dict[str, list[float]]] = {}
    last: dict[str, str] = {}
    for name, found in rows.items():
        for row in found:
            if row["level"] == level:
                lot = row["lot"]
                values.setdefault(lot, {}).setdefault(name, []).append(row["value"])
                last[lot] = max(last.get(lot, ""), row["measured_at"])
    shared = [lot for lot, by_name in values.items() if len(by_name) > 1]
    if not shared:
        return "", {}
    newest = max(shared, key=lambda lot: last[lot])
    return newest, {name: sum(v) / len(v) for name, v in values[newest].items()}
