"""The simulated table against exact math and against published numbers.

Sources are in docs/design.md.
"""

import numpy as np
import pytest

from labqc.planner import beyond, largest_run, plan, power_table
from labqc.simulate import simulate_controls

TABLE = power_table()
SHIFTS = np.array(TABLE["shifts"])


def option(rules, controls):
    return next(o for o in TABLE["options"] if (o["rules"], o["controls"]) == (rules, controls))


@pytest.mark.parametrize("controls", [2, 3, 4])
@pytest.mark.parametrize("limit", [2.0, 2.5, 3.0, 3.5])
def test_single_limit_rules_match_the_exact_probability(limit, controls):
    outside = beyond(limit - SHIFTS) + beyond(limit + SHIFTS)
    exact = 1 - (1 - outside) ** controls
    simulated = option(f"1-{limit:g}s", controls)["rejects"]
    # Few simulated labs get through 9 good runs with a rule that rejects this often.
    assert np.abs(simulated - exact).max() < (0.02 if limit == 2.0 else 0.01)


@pytest.mark.parametrize("controls", [2, 3, 4])
@pytest.mark.parametrize("limit", [2.0, 2.5, 3.0, 3.5])
def test_spread_matches_the_exact_probability(limit, controls):
    outside = 2 * beyond(limit / np.array(TABLE["spreads"]))
    exact = 1 - (1 - outside) ** controls
    simulated = option(f"1-{limit:g}s", controls)["spread_rejects"]
    assert np.abs(simulated - exact).max() < (0.02 if limit == 2.0 else 0.01)


@pytest.mark.parametrize(("controls", "published"), [(2, 0.09), (3, 0.14), (4, 0.18)])
def test_false_rejections_of_1_2s_match_the_published_ones(controls, published):
    assert option("1-2s", controls)["rejects"][0] == pytest.approx(published, abs=0.015)


@pytest.mark.parametrize("controls", [2, 3, 4])
def test_multirule_false_rejections_stay_under_the_published_5_percent(controls):
    assert option("1-3s/2-2s/R-4s/4-1s", controls)["rejects"][0] <= 0.05


def in_run_multirule(shift):
    """Exact chance that 1-3s/2-2s/R-4s rejects a run of two controls, without looking back."""
    inside = 1 - beyond(3 - shift) - beyond(3 + shift)
    high = beyond(2 - shift) - beyond(3 - shift)
    low = beyond(2 + shift) - beyond(3 + shift)
    return 1 - (inside**2 - (high + low) ** 2)


@pytest.mark.parametrize(("sigma", "published"), [(4.28, 74), (4.02, 39)])
def test_run_size_matches_the_published_calculator(sigma, published):
    """The calculator only counts rules inside a run, so this does too."""
    miss = 1 - in_run_multirule(SHIFTS)
    brackets = miss / 2 + miss**2 / (1 - miss)
    assert largest_run(sigma, SHIFTS, brackets) == pytest.approx(published, rel=0.05)


@pytest.mark.parametrize(
    ("sigma", "rules", "controls"),
    [(6.0, "1-3.5s", 2), (5.0, "1-3s/2-2s/R-4s", 2), (4.0, "1-3s/2-2s/R-4s/4-1s", 4)],
)
def test_weaker_tests_need_more_rules_and_controls(sigma, rules, controls):
    best = plan(allowable=sigma, bias=0, cv=1, patients=100).best
    assert (best.rules, best.controls) == (rules, controls)


def test_no_option_is_enough_below_4_sigma():
    assert plan(allowable=3.5, bias=0, cv=1, patients=100).best is None


def test_the_saved_table_can_be_rebuilt():
    picked = [0, 20, 40]
    fresh = simulate_controls(2, SHIFTS[picked], labs=4000, seed=1)
    for entry in fresh:
        saved = np.array(option(entry["rules"], 2)["rejects"])[picked]
        assert np.abs(np.array(entry["rejects"]) - saved).max() < 0.03
