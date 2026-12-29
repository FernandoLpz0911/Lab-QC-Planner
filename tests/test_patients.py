import numpy as np
import pytest

from labqc.demo import TESTS, demo_patients
from labqc.patients import averages, read_values, results_until_alarm, watch
from labqc.store import ImportProblem

EVERYTHING = (0.0, np.inf)


def test_averages():
    assert averages(np.array([1.0, 2, 3, 4]), 2).tolist() == [1.5, 2.5, 3.5]
    assert averages(np.array([1.0]), 5).size == 0


@pytest.mark.parametrize("window", [5, 10, 25])
@pytest.mark.parametrize("factor", [1.1, 0.9])
def test_alarm_comes_when_the_math_says(window, factor):
    """With steady results, k of them at 10% off move the average by k/window of that 10%."""
    values = np.full(300, 100.0)
    limits = (95.9, 104.1)
    expected = next(k for k in range(1, window + 1) if 10 * k / window > 4.1)
    assert results_until_alarm(values, 100, factor, window, EVERYTHING, limits) == expected


def test_left_out_results_still_count_as_reported():
    values = np.tile([100.0, 500.0], 150)
    found = results_until_alarm(values, 100, 1.1, 5, (0, 200), (95, 105))
    assert found == 5  # results 1, 3 and 5 were averaged


def test_an_error_too_small_for_the_limits_is_never_noticed():
    assert results_until_alarm(np.full(300, 100.0), 100, 1.01, 5, EVERYTHING, (95, 105)) is None


@pytest.mark.parametrize("test", TESTS)
def test_false_alarms_are_not_counted_as_noticing(test):
    """An error of almost nothing cannot be noticed, however many false alarms there are."""
    found = watch(demo_patients(test), 1e-9)
    assert all(o.until_high is None and o.until_low is None for o in found.options)


@pytest.mark.parametrize("test", TESTS)
def test_best_option_follows_the_stated_rules(test):
    found = watch(demo_patients(test), 10)
    enough = [o for o in found.options if o.good_enough]
    assert all(o.false_alarms <= 1 and o.until_high and o.until_low for o in enough)
    slowest = [max(o.until_high, o.until_low) for o in enough]
    assert max(found.best.until_high, found.best.until_low) == min(slowest)


def test_bigger_errors_are_noticed_sooner():
    values = demo_patients("Potassium")
    small, large = watch(values, 5), watch(values, 15)
    for a, b in zip(small.options, large.options, strict=True):
        if a.cut == 0 and a.until_high:
            assert b.until_high <= a.until_high


@pytest.mark.parametrize(
    ("values", "error"),
    [
        (np.ones(10), 5),
        (np.full(1000, 4.0), 5),
        (np.linspace(-1, 1, 1000), 5),
        (np.linspace(1, 2, 1000), 0),
        (np.linspace(1, 2, 1000), float("nan")),
    ],
)
def test_unusable_input_is_refused(values, error):
    with pytest.raises(ValueError):
        watch(values, error)


def test_only_the_value_column_is_read():
    assert read_values("name,Value\nA,4.1\nB,3.9\n").tolist() == [4.1, 3.9]


@pytest.mark.parametrize("text", ["", "result\n4\n", "value\n4\nhigh\n", "value\nnan\n"])
def test_bad_patient_files_are_refused(text):
    with pytest.raises(ImportProblem):
        read_values(text)
