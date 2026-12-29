import csv
import io
import os
import sqlite3
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from labqc import patients, planner, store
from labqc.demo import FIX, TESTS, demo_csv, demo_patients
from labqc.review import DEFAULT_RULES, all_problems, compare_analyzers, review
from labqc.rules import RULES, parse_rules

MAX_UPLOAD = 5 * 1024 * 1024
FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "dist"

app = FastAPI(title="Lab QC Planner")


@cache
def _demo_folder() -> TemporaryDirectory:
    folder = TemporaryDirectory(prefix="labqc-")
    conn = store.connect(Path(folder.name) / "demo.db")
    store.save_results(conn, store.read_csv(demo_csv()))
    store.add_fix(conn, **FIX)
    conn.close()
    return folder


def database() -> Iterator[sqlite3.Connection]:
    """One connection per request, so requests at the same time cannot mix up their changes.

    With no LABQC_DB set, the app starts with made-up results that are gone when it stops."""
    path = os.environ.get("LABQC_DB") or Path(_demo_folder().name) / "demo.db"
    conn = store.connect(path)
    try:
        yield conn
    finally:
        conn.close()


Database = Annotated[sqlite3.Connection, Depends(database)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Initials = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]


class Fix(BaseModel):
    analyzer: str = ""
    measured_at: str
    cause: Text
    action: Text
    initials: Initials


class Target(BaseModel):
    analyzer: str = ""
    level: int
    lot: str
    mean: float
    sd: float


@app.get("/api/tests")
def list_tests(conn: Database) -> dict:
    tests = store.test_names(conn)
    return {
        "tests": tests,
        "analyzers": {test: store.analyzers(conn, test) for test in tests},
        "rules": RULES,
        "default_rules": DEFAULT_RULES,
        "demo": not os.environ.get("LABQC_DB"),
    }


@app.get("/api/tests/{test}/runs")
def test_runs(
    conn: Database, test: str, analyzer: str = "", rules: str = "/".join(DEFAULT_RULES)
) -> dict:
    try:
        found = review(conn, test, parse_rules(rules), analyzer)
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None
    if not found["runs"]:
        raise HTTPException(404, f"No results for {test}")
    return found


@app.get("/api/tests/{test}/analyzers")
def test_analyzers(conn: Database, test: str) -> list[dict]:
    """How steady each analyzer is, and how far they are apart."""
    return compare_analyzers(conn, test)


@app.post("/api/tests/{test}/fixes", status_code=201)
def add_fix(conn: Database, test: str, fix: Fix) -> dict:
    """Write down what was wrong with a run and what was done about it."""
    if all(r["measured_at"] != fix.measured_at for r in store.results(conn, test, fix.analyzer)):
        raise HTTPException(404, f"{test} has no run at {fix.measured_at}")
    try:
        store.add_fix(conn, test, **fix.model_dump())
    except store.AlreadyFixed as problem:
        raise HTTPException(409, str(problem)) from None
    return fix.model_dump()


@app.put("/api/tests/{test}/targets")
def set_target(conn: Database, test: str, target: Target) -> dict:
    try:
        store.set_target(conn, test, **target.model_dump())
    except ValueError as problem:
        raise HTTPException(422, f"{problem}"[:1].upper() + f"{problem}"[1:] + ".") from None
    return target.model_dump()


@app.delete("/api/tests/{test}/targets", status_code=204)
def clear_target(conn: Database, test: str, level: int, lot: str, analyzer: str = "") -> None:
    store.clear_target(conn, test, level, lot, analyzer)


def _read_upload(file: UploadFile) -> str:
    content = file.file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "The file is larger than 5 MB")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "The file is not a UTF-8 CSV") from None


@app.post("/api/results")
def upload(conn: Database, file: UploadFile) -> dict:
    text = _read_upload(file)
    try:
        rows = store.read_csv(text)
        return {"rows": len(rows), "added": store.save_results(conn, rows)}
    except store.ImportProblem as problem:
        raise HTTPException(422, str(problem)) from None


@app.get("/api/plan")
def make_plan(
    allowable: float = Query(gt=0, le=100, description="Allowable total error, percent"),
    cv: float = Query(gt=0, le=100),
    bias: float = Query(0, ge=-100, le=100),
    patients: int = Query(100, ge=1, le=planner.LARGEST_RUN),
) -> dict:
    try:
        return planner.plan(allowable, bias, cv, patients).as_dict()
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None


@app.get("/api/power")
def power() -> dict:
    """The chance that each option rejects a run, by size of shift."""
    table = planner.power_table()
    keep = ("rules", "controls", "rejects")
    return {
        "shifts": table["shifts"],
        "options": [{k: option[k] for k in keep} for option in table["options"]],
    }


@app.get("/api/patients")
def demo_watch(test: str, error: float) -> dict:
    """Compare averages on made-up patient results."""
    if test not in TESTS:
        raise HTTPException(404, f"There are no made-up patient results for {test}")
    return _watch(demo_patients(test), error)


@app.post("/api/patients")
def watch_upload(file: UploadFile, error: float) -> dict:
    """Compare averages on a lab's own results. The file is read once and not saved."""
    text = _read_upload(file)
    try:
        values = patients.read_values(text)
    except store.ImportProblem as problem:
        raise HTTPException(422, str(problem)) from None
    return _watch(values, error)


def _watch(values, error: float) -> dict:
    try:
        return patients.watch(values, error).as_dict()
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None


@app.get("/api/example.csv")
def example_csv() -> Response:
    """The made-up results, to show what an upload looks like."""
    return _csv_file("example.csv", demo_csv())


@app.get("/api/monthly.csv")
def monthly_csv(conn: Database) -> Response:
    return _csv_file("monthly.csv", _as_csv(store.monthly_summary(conn)))


@app.get("/api/problems.csv")
def problems_csv(conn: Database) -> Response:
    return _csv_file("problems.csv", _as_csv(all_problems(conn)))


def _as_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return out.getvalue()


def _csv_file(name: str, text: str) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(text, media_type="text/csv", headers=headers)


# Last, so it does not cover the API routes.
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
