import csv
import io

import pytest
from fastapi.testclient import TestClient

from labqc import api, cli, store
from labqc.demo import NOISE, OUTLIER, SHIFT, demo_csv, demo_patients
from labqc.review import review

HEADER = "test,level,lot,measured_at,value\n"


@pytest.fixture
def conn():
    return store.connect(":memory:")


@pytest.fixture
def demo(conn):
    store.save_results(conn, store.read_csv(demo_csv()))
    return conn


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("LABQC_DB", str(tmp_path / "qc.db"))
    api.database.cache_clear()
    yield TestClient(api.app)
    api.database.cache_clear()


def rejected_days(conn, test):
    return {i for i, run in enumerate(review(conn, test)["runs"]) if run["broken"]}


def test_importing_twice_adds_nothing(conn):
    rows = store.read_csv(demo_csv())
    assert store.save_results(conn, rows) == len(rows) == 960
    assert store.save_results(conn, rows) == 0


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("test,level\nGlucose,1\n", "Missing columns: lot, measured_at, value"),
        (HEADER + "Glucose,1,A,yesterday,95\n", "Line 2: 'yesterday' is not a date"),
        (HEADER + "Glucose,1,A,2026-01-05,95\nGlucose,1,A,2026-01-06,high\n", "Line 3: level and"),
        (HEADER + "Glucose,1,A,2026-01-05,nan\n", "Line 2: value must"),
        (HEADER + ",1,A,2026-01-05,95\n", "Line 2: the test name"),
    ],
)
def test_bad_files_name_the_line(text, message):
    with pytest.raises(store.ImportProblem, match=message):
        store.read_csv(text)


def test_columns_can_be_in_any_order_and_case():
    rows = store.read_csv("\ufeffValue,Test,LEVEL,lot,measured_at\n95,Glucose,1,A,2026-01-05\n")
    assert rows == [
        {
            "test": "Glucose",
            "level": 1,
            "lot": "A",
            "measured_at": "2026-01-05 00:00",
            "value": 95.0,
        }
    ]


@pytest.mark.parametrize("second", ["Glucose,1,A,2026-01-05,99\n", "Glucose,1,B,2026-01-05,95\n"])
def test_two_different_results_at_one_time_are_refused(conn, second):
    first = "Glucose,1,A,2026-01-05,95\n"
    with pytest.raises(store.ImportProblem, match="two different results at 2026-01-05 00:00"):
        store.save_results(conn, store.read_csv(HEADER + first + second))
    assert store.test_names(conn) == []


def test_levels_a_few_minutes_apart_are_one_run(conn):
    for level in (1, 2):
        store.set_target(conn, "Glucose", level, "A", 100, 1)
    rows = [("2", "07:30", 102.5), ("1", "07:41", 97.5), ("1", "07:55", 100), ("2", "08:40", 100)]
    text = "".join(f"Glucose,{level},A,2026-01-05 {t},{v}\n" for level, t, v in rows)
    store.save_results(conn, store.read_csv(HEADER + text))
    first, repeat, later = review(conn, "Glucose")["runs"]
    assert [c["level"] for c in first["controls"]] == [1, 2]
    assert first["broken"] == [{"rule": "R-4s", "levels": [1, 2]}]
    assert (repeat["measured_at"], later["measured_at"]) == ("2026-01-05 07:55", "2026-01-05 08:40")


def test_no_target_until_a_lot_has_20_results(conn):
    lines = [f"Glucose,1,A,2026-01-{day:02} 08:00,{90 + day % 3}\n" for day in range(1, 21)]
    store.save_results(conn, store.read_csv(HEADER + "".join(lines[:19])))
    assert review(conn, "Glucose")["runs"][0]["controls"][0]["z"] is None
    store.save_results(conn, store.read_csv(HEADER + lines[19]))
    assert review(conn, "Glucose")["runs"][0]["controls"][0]["z"] is not None


def test_a_target_given_by_the_lab_is_kept(conn):
    store.set_target(conn, "Glucose", 1, "A", 100, 2)
    store.save_results(conn, store.read_csv(HEADER + "Glucose,1,A,2026-01-05,107\n"))
    run = review(conn, "Glucose")["runs"][0]
    assert run["controls"][0]["z"] == 3.5
    assert run["broken"] == [{"rule": "1-3s", "levels": [1]}]


def test_the_demo_problems_are_found(demo):
    assert OUTLIER[1] in rejected_days(demo, "Glucose")
    assert min(rejected_days(demo, "Potassium") & set(SHIFT[1])) == SHIFT[1][0]
    assert len(rejected_days(demo, "Creatinine") & set(NOISE[1])) >= 5
    assert len(rejected_days(demo, "Sodium")) <= 4


def test_a_new_lot_starts_a_new_history(conn):
    for lot in "AB":
        store.set_target(conn, "Glucose", 1, lot, 100, 1)
    text = HEADER + "Glucose,1,A,2026-01-05,102.5\nGlucose,1,B,2026-01-06,102.5\n"
    store.save_results(conn, store.read_csv(text))
    assert not any(run["broken"] for run in review(conn, "Glucose")["runs"])


def test_monthly_summary_matches_values_worked_out_by_hand(conn):
    store.set_target(conn, "Glucose", 1, "A", 100, 2)
    values = {"2026-01-05": 100, "2026-01-06": 104, "2026-01-07": 108, "2026-02-01": 90}
    lines = [f"Glucose,1,A,{day},{value}\n" for day, value in values.items()]
    store.save_results(conn, store.read_csv(HEADER + "".join(lines)))
    january, february = store.monthly_summary(conn)
    assert (january["results"], january["mean"], january["drift_percent"]) == (3, 104, 4)
    assert january["cv_percent"] == 3.85  # SD 4 over mean 104
    assert (february["cv_percent"], february["drift_percent"]) == (None, -10)


def test_api_upload_and_review(client):
    assert client.get("/api/tests").json()["tests"] == []
    assert client.get("/api/tests/Glucose/runs").status_code == 404
    sent = client.post("/api/results", files={"file": ("qc.csv", demo_csv())})
    assert sent.json() == {"rows": 960, "added": 960}
    found = client.get("/api/tests/Potassium/runs", params={"rules": "1-3s"}).json()
    assert len(found["runs"]) == 120
    assert {b["rule"] for run in found["runs"] for b in run["broken"]} == {"1-3s"}
    assert client.get("/api/tests/Potassium/runs", params={"rules": "x"}).status_code == 422


def test_api_refuses_a_bad_upload(client):
    for content in (b"a,b\n1,2\n", b"\xff\xfe\x00"):
        assert client.post("/api/results", files={"file": ("x.csv", content)}).status_code == 422
    assert client.get("/api/tests").json()["tests"] == []


def test_api_refuses_two_results_at_one_time(client):
    text = HEADER + "Glucose,1,A,2026-01-05,95\nGlucose,1,A,2026-01-05,99\n"
    sent = client.post("/api/results", files={"file": ("x.csv", text)})
    assert sent.status_code == 422 and "Nothing was saved" in sent.json()["detail"]


def test_api_plan(client):
    good = client.get("/api/plan", params={"allowable": 10, "cv": 2, "bias": 2}).json()
    assert good["best"]["rules"] == "1-3s/2-2s/R-4s/4-1s"
    assert client.get("/api/plan", params={"allowable": 1, "cv": 2, "bias": 2}).status_code == 422
    assert client.get("/api/plan", params={"allowable": 10}).status_code == 422
    assert len(client.get("/api/power").json()["options"]) == 21


def test_api_monthly_report(client):
    assert client.get("/api/monthly.csv").text == ""
    client.post("/api/results", files={"file": ("qc.csv", demo_csv())})
    rows = list(csv.DictReader(io.StringIO(client.get("/api/monthly.csv").text)))
    assert sum(int(r["results"]) for r in rows) == 960


def test_the_app_starts_with_demo_results(monkeypatch):
    monkeypatch.delenv("LABQC_DB", raising=False)
    api.database.cache_clear()
    listed = TestClient(api.app).get("/api/tests").json()
    api.database.cache_clear()
    assert listed["demo"] and len(listed["tests"]) == 4


def test_command_line(tmp_path, capsys):
    path = tmp_path / "qc.csv"
    assert cli.main(["demo", str(path)]) == 0
    assert cli.main(["check", str(path)]) == 1
    assert "2026-03-06 07:30  Glucose  1-3s" in capsys.readouterr().out
    assert cli.main(["plan", "--allowable", "10", "--bias", "2", "--cv", "2"]) == 0
    assert "sigma 4.0" in capsys.readouterr().out
    assert cli.main(["plan", "--allowable", "3", "--cv", "1"]) == 0
    assert "No option is good enough" in capsys.readouterr().out
    assert cli.main(["check", str(tmp_path / "missing.csv")]) == 2


def test_check_passes_when_nothing_is_wrong(tmp_path):
    path = tmp_path / "ok.csv"
    path.write_text(HEADER + "Glucose,1,A,2026-01-05,95\n")
    assert cli.main(["check", str(path)]) == 0


def test_api_patient_averages(client):
    made_up = client.get("/api/patients", params={"test": "Sodium", "error": 3}).json()
    assert made_up["results"] == 6000 and len(made_up["options"]) == 15
    assert client.get("/api/patients", params={"test": "Iron", "error": 3}).status_code == 404

    def send(content, error=5):
        files = {"file": ("p.csv", content)}
        return client.post("/api/patients", params={"error": error}, files=files)

    lines = "value\n" + "\n".join(f"{4 + i % 7 / 10}" for i in range(1000))
    assert send(lines).json()["results"] == 1000
    assert send("value\n4\n").json()["detail"].startswith("This needs at least 1,000")
    assert send("value\nx\n").json()["detail"] == "Line 2: value must be a number"
    assert send(lines, error=0).status_code == 422
    assert client.get("/api/tests").json()["tests"] == []


def test_command_line_patient_averages(tmp_path, capsys):
    path = tmp_path / "patients.csv"
    path.write_text("value\n" + "\n".join(map(str, demo_patients("Creatinine"))))
    assert cli.main(["patients", str(path), "--error", "10"]) == 0
    assert "*" in capsys.readouterr().out
    assert cli.main(["patients", str(path), "--error", "0.5"]) == 0
    assert "No average is good enough" in capsys.readouterr().out
