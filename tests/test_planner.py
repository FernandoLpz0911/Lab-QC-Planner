import pytest

from labqc.planner import LARGEST_RUN, allowable_error, plan, sigma_metric


def test_published_cholesterol_example():
    """Allowable error 10%, bias 2%, CV 2% must catch a shift of 2.35 SD."""
    result = plan(allowable=10, bias=2, cv=2, patients=100)
    assert (result.sigma, result.critical_shift) == (4.0, 2.35)
    assert result.critical_spread == 2.42


def test_a_poor_test_never_asks_for_a_smaller_spread():
    assert plan(allowable=1, bias=0, cv=1, patients=1).critical_spread == 1


def test_bias_counts_the_same_in_both_directions():
    assert sigma_metric(10, -2, 2) == sigma_metric(10, 2, 2) == 4


@pytest.mark.parametrize(("allowable", "bias", "cv"), [(5, 5, 1), (5, -6, 1), (5, 0, 0)])
def test_impossible_inputs_are_refused(allowable, bias, cv):
    with pytest.raises(ValueError):
        plan(allowable, bias, cv, 100)


def test_patients_must_be_positive():
    with pytest.raises(ValueError):
        plan(10, 0, 2, 0)


def test_longer_runs_never_make_a_plan_easier():
    short, long = (plan(9, 0, 2, n) for n in (20, 900))
    assert {(o.rules, o.controls) for o in long.options if o.good_enough} <= {
        (o.rules, o.controls) for o in short.options if o.good_enough
    }


def test_a_very_good_test_is_capped():
    assert max(o.largest_run for o in plan(20, 0, 1, 100).options) == LARGEST_RUN


def test_allowable_error_uses_the_wider_limit():
    assert allowable_error("glucose", 100) == 8  # 8% is wider than 6 mg/dL
    assert allowable_error("Glucose", 50) == 12  # 6 mg/dL is wider than 8%
    assert allowable_error("Sodium", 160) == pytest.approx(2.5)
    assert allowable_error("Something else", 10) is None


def test_each_option_says_why_it_fails():
    fails = {(o.rules, o.controls): o.fails for o in plan(10, 2, 2, 100).options}
    assert fails["1-2s", 4] == ("false alarms",)
    assert "shift" in fails["1-3s", 2]
    assert fails["1-3s/2-2s/R-4s/4-1s", 4] == ()
