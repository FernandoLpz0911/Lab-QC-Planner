"""Watching a test with the average of recent patient results.

Controls are only measured a few times a day. Patient results arrive all the time, and when a
machine drifts their average moves too. This tries several ways to average them on a lab's own
past results and says how many results pass before an error of a given size is noticed.

Limits are set on the first half of the results and everything else is measured on the second
half. Sources are in docs/design.md.
"""

import csv
import io
from dataclasses import asdict, dataclass
from math import isfinite

import numpy as np

from labqc.store import ImportProblem

WINDOWS = (5, 10, 25, 50, 100)
# Share of results left out at each end, so a few very sick patients don't move the average.
CUTS = (0.0, 0.01, 0.05)
MAX_FALSE_ALARMS = 1.0  # per 1,000 results
MIN_RESULTS = 1000
STARTS = 200  # places in the second half where an error is started
HORIZON = 1000  # an error not noticed after this many results counts as missed
# Lab results are rounded, so many land exactly on a limit. This keeps floating point error from
# putting them on the wrong side.
MARGIN = 1e-9


@dataclass(frozen=True)
class Option:
    window: int
    cut: float
    low: float  # alarm when the average goes below this
    high: float
    false_alarms: float  # per 1,000 results
    until_high: int | None  # median results until results that are too high are noticed
    until_low: int | None
    good_enough: bool


@dataclass(frozen=True)
class Watch:
    results: int
    mean: float
    error: float  # size of the error to notice, in percent
    options: list[Option]
    best: Option | None

    def as_dict(self) -> dict:
        return asdict(self)


def read_values(text: str) -> np.ndarray:
    """The `value` column of a CSV, in file order. Other columns are ignored and never kept."""
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    names = {(name or "").strip().lower(): name for name in reader.fieldnames or []}
    if "value" not in names:
        raise ImportProblem("Missing columns: value")
    values = []
    for raw in reader:
        try:
            value = float(raw[names["value"]] or "")
        except ValueError:
            value = float("nan")
        if not isfinite(value):
            raise ImportProblem(f"Line {reader.line_num}: value must be a number")
        values.append(value)
    return np.array(values)


def averages(values: np.ndarray, window: int) -> np.ndarray:
    """The average of each `window` results in a row."""
    total = np.cumsum(np.concatenate([[0.0], values]))
    return (total[window:] - total[:-window]) / window


def outside(recent: np.ndarray, limits: tuple[float, float]) -> np.ndarray:
    margin = MARGIN * limits[1]
    return (recent < limits[0] - margin) | (recent > limits[1] + margin)


def results_until_alarm(
    values: np.ndarray, start: int, factor: float, window: int, keep: tuple, limits: tuple
) -> int | None:
    """Results reported, from `start` on, before the average leaves its limits.

    Every result from `start` on is multiplied by `factor`. Results outside `keep` are left out of
    the average, but they still count as reported.
    """
    before = values[:start]
    before = before[(before >= keep[0]) & (before <= keep[1])][-(window - 1) :]
    after = values[start : start + HORIZON] * factor
    kept = np.flatnonzero((after >= keep[0]) & (after <= keep[1]))
    recent = averages(np.concatenate([before, after[kept]]), window)
    alarm = np.flatnonzero(outside(recent, limits))
    return int(kept[alarm[0]]) + 1 if alarm.size else None


def _median_until_alarm(values: np.ndarray, factor: float, window: int, keep, limits) -> int | None:
    """None when at least half of the errors are never noticed.

    An alarm that would have come at the same time without the error does not count.
    """
    first = len(values) // 4  # leaves enough earlier results to fill the longest window
    starts = np.linspace(first, len(values) - len(values) // 4, STARTS, dtype=int)
    counts = []
    for start in starts:
        found = results_until_alarm(values, start, factor, window, keep, limits)
        anyway = results_until_alarm(values, start, 1, window, keep, limits)
        noticed = found is not None and (anyway is None or found < anyway)
        counts.append(found if noticed else np.inf)
    middle = float(np.median(counts))
    return int(np.ceil(middle)) if isfinite(middle) else None


def watch(values: np.ndarray, error: float) -> Watch:
    """Compare every way of averaging for noticing results that are `error` percent off."""
    if len(values) < MIN_RESULTS:
        raise ValueError(f"This needs at least {MIN_RESULTS:,} patient results.")
    if not 0 < error < 100:
        raise ValueError("The error to notice must be between 0 and 100 percent.")
    if values.min() < 0 or values.max() == values.min():
        raise ValueError("Patient results must be 0 or more and not all the same.")
    past, later = np.array_split(values, 2)
    options = []
    for cut in CUTS:
        keep = (0.0, np.inf)
        if cut:
            lowest, highest = np.quantile(past, [cut, 1 - cut]).tolist()
            keep = lowest * (1 - MARGIN), highest * (1 + MARGIN)
        past_kept, later_kept = (
            half[(half >= keep[0]) & (half <= keep[1])] for half in (past, later)
        )
        for window in WINDOWS:
            seen = averages(past_kept, window)
            limits = float(seen.min()), float(seen.max())
            recent = averages(later_kept, window)
            out = outside(recent, limits)
            # Several alarms in a row are one alarm.
            alarms = int(out[0]) + int((out[1:] & ~out[:-1]).sum())
            rate = 1000 * alarms / len(later)
            high, low = (
                _median_until_alarm(later, 1 + sign * error / 100, window, keep, limits)
                for sign in (1, -1)
            )
            options.append(
                Option(
                    window=window,
                    cut=cut,
                    low=round(limits[0], 3),
                    high=round(limits[1], 3),
                    false_alarms=round(rate, 2),
                    until_high=high,
                    until_low=low,
                    good_enough=rate <= MAX_FALSE_ALARMS and None not in (high, low),
                )
            )
    enough = [o for o in options if o.good_enough]
    best = min(enough, key=lambda o: (max(o.until_high, o.until_low), o.window), default=None)
    return Watch(len(values), round(float(values.mean()), 3), error, options, best)
