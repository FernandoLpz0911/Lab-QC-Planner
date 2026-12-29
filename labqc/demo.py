"""Made-up control results with known problems, for trying the app and for the tests."""

import csv
import io
from datetime import datetime, timedelta

import numpy as np

DAYS = 120
START = datetime(2026, 1, 5, 7, 30)

# Test name: target mean of each level, and the CV in percent.
TESTS = {
    "Creatinine": ((1.0, 5.0), 2.5),
    "Glucose": ((95.0, 250.0), 1.3),
    "Potassium": ((4.0, 6.5), 1.1),
    "Sodium": ((120.0, 150.0), 0.6),
}
OUTLIER = ("Glucose", 60)  # one bad control on one day
SHIFT = ("Potassium", range(75, 83), 2.4)  # both levels move up by 2.4 SD
NOISE = ("Creatinine", range(90, 101), 2.5)  # the spread grows 2.5 times
NEW_LOT = ("Glucose", 80)  # a new lot of control material, with a slightly different mean

# A second analyzer that runs one of the tests, reads a little higher and is less steady.
MAIN = "Main"
BACKUP = ("Backup", "Potassium", 1.015, 1.5)

FIX = {
    "analyzer": MAIN,
    "test": OUTLIER[0],
    "measured_at": (START + timedelta(days=OUTLIER[1])).isoformat(" ", "minutes"),
    "cause": "The control vial was left out of the fridge",
    "action": "Opened a new vial and ran both controls again",
    "initials": "AB",
}


def demo_csv(seed: int = 7) -> str:
    rng = np.random.default_rng(seed)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["test", "analyzer", "level", "lot", "measured_at", "value"])
    for test, (means, cv) in TESTS.items():
        for day in range(DAYS):
            when = (START + timedelta(days=day)).isoformat(" ", "minutes")
            z = rng.standard_normal(len(means))
            if (test, day) == OUTLIER:
                z[0] = 4.6
            if test == SHIFT[0] and day in SHIFT[1]:
                z += SHIFT[2]
            if test == NOISE[0] and day in NOISE[1]:
                z *= NOISE[2]
            new_lot = test == NEW_LOT[0] and day >= NEW_LOT[1]
            for level, mean in enumerate(means, start=1):
                target = mean * (1.02 if new_lot else 1)
                value = target * (1 + z[level - 1] * cv / 100)
                digits = 2 if mean < 20 else 1
                lot = "B" if new_lot else "A"
                writer.writerow([test, MAIN, level, lot, when, f"{value:.{digits}f}"])
    name, test, offset, cv = BACKUP
    for day in range(DAYS):
        when = (START + timedelta(days=day, hours=1)).isoformat(" ", "minutes")
        for level, mean in enumerate(TESTS[test][0], start=1):
            value = mean * offset * (1 + rng.standard_normal() * cv / 100)
            writer.writerow([test, name, level, "A", when, f"{value:.2f}"])
    return out.getvalue()


PATIENT_RESULTS = 6000


def demo_patients(test: str, seed: int = 7) -> np.ndarray:
    """Made-up patient results: a healthy group plus, for some tests, sick patients far above it."""
    rng = np.random.default_rng([seed, list(TESTS).index(test)])
    n = PATIENT_RESULTS
    if test == "Sodium":
        return rng.normal(139.5, 2.6, n).round(0)
    if test == "Potassium":
        return rng.normal(4.2, 0.4, n).round(1)
    middle, spread, sick, digits = {
        "Creatinine": (0.9, 0.25, 0.04, 2),
        "Glucose": (98, 0.2, 0.08, 0),
    }[test]
    values = middle * np.exp(rng.normal(0, spread, n))
    values = np.where(rng.random(n) < sick, values * rng.uniform(1.5, 4, n), values)
    return values.round(digits)
