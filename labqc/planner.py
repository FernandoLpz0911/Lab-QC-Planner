"""Compare rule sets for one test and say which is enough."""

import json
from dataclasses import asdict, dataclass
from functools import cache
from math import erf, sqrt
from pathlib import Path

import numpy as np

DATA = Path(__file__).parent / "data"
MAX_FALSE_REJECTS = 0.05
MIN_DETECTION = 0.90
Z_ONE_SIDED_5_PERCENT = 1.65
LARGEST_RUN = 1000  # past this the model says little, so longer runs are shown as 1000


@dataclass(frozen=True)
class Option:
    rules: str
    controls: int
    false_rejects: float  # chance that a good run is rejected
    detection: float  # chance that the critical shift is caught by the first run after it
    spread_detection: float  # the same for the critical spread; shown, but not required
    largest_run: int  # most patients between control runs
    fails: tuple[str, ...]  # what is wrong with it: "false alarms", "shift" or "patients"
    good_enough: bool


@dataclass(frozen=True)
class Plan:
    sigma: float
    critical_shift: float  # in SD
    critical_spread: float  # how many times larger the SD gets
    patients: int
    options: list[Option]
    best: Option | None

    def as_dict(self) -> dict:
        return asdict(self)


@cache
def power_table() -> dict:
    return json.loads((DATA / "power.json").read_text())


@cache
def limits() -> dict:
    return json.loads((DATA / "limits.json").read_text())


def allowable_error(test: str, mean: float) -> float | None:
    """The CLIA limit for a test at this level, in percent. The wider of the two limits counts."""
    limit = {name.lower(): v for name, v in limits()["tests"].items()}.get(test.lower())
    if limit is None or mean <= 0:
        return None
    return max(limit.get("percent", 0), 100 * limit.get("units", 0) / mean)


def beyond(x: np.ndarray | float) -> np.ndarray:
    """Chance that a standard normal value is above x."""
    return np.vectorize(lambda v: 0.5 * (1 - erf(v / sqrt(2))), otypes=[float])(x)


def sigma_metric(allowable: float, bias: float, cv: float) -> float:
    """How many SDs fit between the test's average error and the allowable error."""
    if cv <= 0:
        raise ValueError("The CV must be more than 0.")
    if allowable <= abs(bias):
        raise ValueError("The bias alone uses up the allowable error.")
    return (allowable - abs(bias)) / cv


def extra_bad_results(sigma: float, shifts: np.ndarray) -> np.ndarray:
    """How much a shift raises the share of patient results outside the allowable error."""
    return beyond(sigma - shifts) + beyond(sigma + shifts) - 2 * beyond(sigma)


def largest_run(sigma: float, shifts: np.ndarray, brackets: np.ndarray) -> int:
    """Most patients between control runs that keep the expected number of wrong results that
    stay reported at 1 or less, for the worst size of shift."""
    worst = float(np.max(extra_bad_results(sigma, shifts) * brackets))
    if worst <= 1 / LARGEST_RUN:
        return LARGEST_RUN
    return int(1 / worst)


def plan(allowable: float, bias: float, cv: float, patients: int) -> Plan:
    """Compare every option for a test. All three errors are in percent."""
    if patients < 1:
        raise ValueError("Patients per run must be at least 1.")
    sigma = sigma_metric(allowable, bias, cv)
    critical = max(0.0, sigma - Z_ONE_SIDED_5_PERCENT)
    spread = max(1.0, sigma / Z_ONE_SIDED_5_PERCENT)
    table = power_table()
    shifts = np.array(table["shifts"])
    options = []
    for entry in table["options"]:
        false_rejects = entry["rejects"][0]
        detection = float(np.interp(critical, shifts, entry["rejects"]))
        run = largest_run(sigma, shifts, np.array(entry["brackets"]))
        checks = {
            "false alarms": false_rejects <= MAX_FALSE_REJECTS,
            "shift": detection >= MIN_DETECTION,
            "patients": run >= patients,
        }
        fails = tuple(name for name, passed in checks.items() if not passed)
        options.append(
            Option(
                rules=entry["rules"],
                controls=entry["controls"],
                false_rejects=false_rejects,
                detection=round(detection, 4),
                spread_detection=round(
                    float(np.interp(spread, table["spreads"], entry["spread_rejects"])), 4
                ),
                largest_run=run,
                fails=fails,
                good_enough=not fails,
            )
        )
    # Fewest controls first, because each one costs reagent, then fewest false alarms.
    enough = [o for o in options if o.good_enough]
    best = min(enough, key=lambda o: (o.controls, o.false_rejects)) if enough else None
    return Plan(round(sigma, 2), round(critical, 2), round(spread, 2), patients, options, best)
