import numpy as np
import pytest

from labqc.rules import RULES, Violation, check_run, check_runs, likely_cause, parse_rules
from labqc.simulate import rule_masks


def broken(run, history=(), rules=tuple(RULES)):
    return {v.rule: v.levels for v in check_run(run, list(history), rules)}


def test_a_quiet_run_breaks_nothing():
    assert broken({1: 0.5, 2: -1.9}) == {}


@pytest.mark.parametrize(
    ("value", "rules"),
    [
        (2.0, set()),
        (2.1, {"1-2s"}),
        (-2.6, {"1-2s", "1-2.5s"}),
        (3.1, {"1-2s", "1-2.5s", "1-3s"}),
        (-3.6, {"1-2s", "1-2.5s", "1-3s", "1-3.5s"}),
    ],
)
def test_single_control_limits(value, rules):
    assert set(broken({1: value, 2: 0.1})) == rules


def test_2_2s_across_levels_in_one_run():
    assert broken({1: 2.1, 2: 2.3})["2-2s"] == (1, 2)


def test_2_2s_across_two_runs_of_the_same_level():
    assert broken({1: 0.0, 2: -2.1}, [{1: 0.0, 2: -2.4}])["2-2s"] == (2,)


def test_2_2s_needs_the_same_side_and_the_same_level_across_runs():
    assert "2-2s" not in broken({1: 0.0, 2: 2.1}, [{1: 0.0, 2: -2.4}])
    assert "2-2s" not in broken({1: 0.0, 2: 2.1}, [{1: 2.4, 2: 0.0}])


def test_r_4s_only_counts_inside_one_run():
    assert broken({1: 2.1, 2: -2.2})["R-4s"] == (1, 2)
    assert "R-4s" not in broken({1: 2.1, 2: 0.0}, [{1: -2.2, 2: 0.0}])


def test_4_1s_within_a_level_and_across_levels():
    same_level = [{1: 1.1, 2: 0.0}] * 3
    assert broken({1: 1.2, 2: 0.0}, same_level)["4-1s"] == (1,)
    assert broken({1: 1.2, 2: 1.3}, [{1: 1.1, 2: 1.5}])["4-1s"] == (2,)


def test_10x_reads_all_levels_in_order():
    history = [{1: 0.1, 2: 0.2}] * 4
    assert broken({1: 0.1, 2: 0.3}, history)["10x"] == (2,)
    assert "10x" not in broken({1: 0.1, 2: 0.3}, history[:3])
    assert "10x" not in broken({1: 0.1, 2: -0.3}, history)


def test_a_missing_level_is_skipped():
    history = [{1: 2.4, 2: 0.0}, {2: 0.0}]
    assert broken({1: 2.2}, history)["2-2s"] == (1,)


def test_history_restarts_after_a_rejected_run():
    runs = [{1: 0.0, 2: 2.5}, {1: 3.2, 2: 2.5}, {1: 0.0, 2: 2.5}]
    found = check_runs(runs, ("1-3s", "2-2s"))
    assert [bool(v) for v in found] == [False, True, False]


def test_parse_rules():
    assert parse_rules("R-4s / 1-3s") == ("1-3s", "R-4s")
    for bad in ("", "1-3s/9-9s"):
        with pytest.raises(ValueError):
            parse_rules(bad)


def test_likely_cause():
    assert likely_cause([]) == ""
    assert likely_cause([Violation("R-4s", (1, 2))]) == "random"
    assert likely_cause([Violation("1-3s", (1,)), Violation("2-2s", (1,))]) == "systematic"


@pytest.mark.parametrize("controls", [2, 3, 4])
def test_the_fast_version_agrees_with_the_plain_one(controls):
    """The simulation has its own vectorized rules. They must match check_run on every run."""
    rng = np.random.default_rng(controls)
    z = rng.standard_normal((60, 14, controls)) * 1.4 + rng.uniform(-1.5, 1.5, (60, 1, 1))
    masks = rule_masks(z)
    for lab in range(len(z)):
        runs = [dict(enumerate(row, start=1)) for row in z[lab].tolist()]
        for i, run in enumerate(runs):
            found = {v.rule for v in check_run(run, runs[max(0, i - 10) : i], tuple(RULES))}
            assert found == {rule for rule in RULES if masks[rule][lab, i]}
