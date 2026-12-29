import csv
import io
import os
from functools import cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from labqc import planner, store
from labqc.demo import demo_csv
from labqc.review import DEFAULT_RULES, review
from labqc.rules import RULES, parse_rules

MAX_UPLOAD = 5 * 1024 * 1024
FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "dist"

app = FastAPI(title="Lab QC Planner")


@cache
def database():
    """The results database. With no LABQC_DB set, the app starts with made-up results that are
    gone when it stops."""
    path = os.environ.get("LABQC_DB")
    if path:
        return store.connect(path)
    conn = store.connect(":memory:")
    store.save_results(conn, store.read_csv(demo_csv()))
    return conn


@app.get("/api/tests")
def list_tests() -> dict:
    return {
        "tests": store.test_names(database()),
        "rules": RULES,
        "default_rules": DEFAULT_RULES,
        "demo": "LABQC_DB" not in os.environ,
    }


@app.get("/api/tests/{test}/runs")
def test_runs(test: str, rules: str = "/".join(DEFAULT_RULES)) -> dict:
    try:
        found = review(database(), test, parse_rules(rules))
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None
    if not found["runs"]:
        raise HTTPException(404, f"No results for {test}")
    return found


@app.post("/api/results")
async def upload(file: UploadFile) -> dict:
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "The file is larger than 5 MB")
    try:
        rows = store.read_csv(content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise HTTPException(422, "The file is not a UTF-8 CSV") from None
    except store.ImportProblem as problem:
        raise HTTPException(422, str(problem)) from None
    return {"rows": len(rows), "added": store.save_results(database(), rows)}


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


@app.get("/api/monthly.csv")
def monthly_csv() -> Response:
    rows = store.monthly_summary(database())
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="monthly.csv"'},
    )


# Last, so it does not cover the API routes.
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
