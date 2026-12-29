"""How often each set of rules rejects a run, found by simulating many labs at once.

Results only depend on the number of controls per run and the size of the problem in SD units,
not on the test being run. There are two kinds of problem: the average shifts, or the results
spread out. So the table is built once, saved as data/power.json, and the planner
only looks values up. Rebuild it with `python scripts/build_power_table.py`.
"""

from concurrent.futures import ProcessPoolExecutor

import numpy as np

from labqc.rules import _LIMITS

RULE_SETS = (
    "1-2s",
    "1-2.5s",
    "1-3s",
    "1-3.5s",
    "1-3s/2-2s/R-4s",
    "1-3s/2-2s/R-4s/4-1s",
    "1-3s/2-2s/R-4s/4-1s/10x",
)
CONTROLS = (2, 3, 4)
STABLE_RUNS = 9  # good runs before the shift, enough history for every rule
SHIFTED_RUNS = 24
SETTLED = 10  # after this many shifted runs, every rule only sees shifted results


def _streak_length(beyond: np.ndarray) -> np.ndarray:
    """Length of the unbroken streak ending at each position of the last axis."""
    out = np.zeros(beyond.shape, dtype=np.int16)
    current = np.zeros(beyond.shape[:-1], dtype=np.int16)
    for i in range(beyond.shape[-1]):
        current = (current + 1) * beyond[..., i]
        out[..., i] = current
    return out


def rule_masks(z: np.ndarray) -> dict[str, np.ndarray]:
    """Which runs break each rule, for z of shape (labs, runs, controls).

    The same rules as labqc.rules, without clearing the history after a rejection.
    """
    labs, runs, controls = z.shape
    masks = {rule: (np.abs(z) > limit).any(axis=2) for rule, limit in _LIMITS.items()}

    two = np.zeros((labs, runs), dtype=bool)
    four = np.zeros((labs, runs), dtype=bool)
    ten = np.zeros((labs, runs), dtype=bool)
    by_level = z.transpose(0, 2, 1)
    in_order = z.reshape(labs, runs * controls)
    for side in (1, -1):
        out = side * z > 2
        two |= (out[:, :, 1:] & out[:, :, :-1]).any(axis=2)
        two[:, 1:] |= (out[:, 1:] & out[:, :-1]).any(axis=2)
        four |= (_streak_length(side * by_level > 1) >= 4).any(axis=1)
        four |= (_streak_length(side * in_order > 1) >= 4).reshape(z.shape).any(axis=2)
        ten |= (_streak_length(side * in_order > 0) >= 10).reshape(z.shape).any(axis=2)
    masks["2-2s"], masks["4-1s"], masks["10x"] = two, four, ten
    masks["R-4s"] = (z > 2).any(axis=2) & (z < -2).any(axis=2)
    return masks


def detection(rejected: np.ndarray) -> tuple[float, float]:
    """First-run rejection rate, and the expected share of brackets that stay wrong.

    `rejected` has shape (labs, runs): STABLE_RUNS good runs, then the shifted ones. Labs that
    reject during the good runs are dropped, since they would have started over.

    The second number is S1/2 + S2 + S3 + ..., where Sk is the chance that the shift is still
    not caught after k runs. The first bracket counts half because the shift starts at a random
    point in it. Multiplied by the patients per bracket it gives the patients whose results stay
    reported.
    """
    kept = rejected[~rejected[:, :STABLE_RUNS].any(axis=1), STABLE_RUNS:]
    missed = ~np.logical_or.accumulate(kept, axis=1)
    still_missed = missed.mean(axis=0)
    # Past the last simulated run, keep the rejection rate seen once the history is all shifted.
    at_risk = missed[:, SETTLED - 1 : -1].sum()
    caught = at_risk - missed[:, SETTLED:].sum()
    tail = 0.0
    if still_missed[-1] > 0:
        rate = max(caught, 0.5) / at_risk
        tail = still_missed[-1] * (1 - rate) / rate
    return float(kept[:, 0].mean()), float(still_missed.sum() - still_missed[0] / 2 + tail)


def simulate_controls(controls: int, shifts: np.ndarray, labs: int, seed: int) -> list[dict]:
    """Every rule set at every shift, for one number of controls per run."""
    rng = np.random.default_rng([seed, controls])
    entries = {name: {"rejects": [], "brackets": []} for name in RULE_SETS}
    # Every shift reuses the same random results, so the curves are smooth.
    stable = rng.standard_normal((labs, STABLE_RUNS + SHIFTED_RUNS, controls))
    for shift in shifts:
        z = stable.copy()
        z[:, STABLE_RUNS:] += shift
        masks = rule_masks(z)
        for name, entry in entries.items():
            rejected = np.logical_or.reduce([masks[r] for r in name.split("/")])
            first, wrong = detection(rejected)
            entry["rejects"].append(round(first, 4))
            entry["brackets"].append(round(wrong, 4))
    return [{"rules": name, "controls": controls, **e} for name, e in entries.items()]


def simulate_spread(controls: int, spreads: np.ndarray, labs: int, seed: int) -> list[list]:
    """First-run rejection rates when the SD grows, one list per rule set."""
    rng = np.random.default_rng([seed, controls, 1])
    stable = rng.standard_normal((labs, STABLE_RUNS + 1, controls))
    rejects = [[] for _ in RULE_SETS]
    for spread in spreads:
        z = stable.copy()
        z[:, STABLE_RUNS:] *= spread
        masks = rule_masks(z)
        for name, out in zip(RULE_SETS, rejects, strict=True):
            rejected = np.logical_or.reduce([masks[r] for r in name.split("/")])
            kept = ~rejected[:, :STABLE_RUNS].any(axis=1)
            out.append(round(float(rejected[kept, STABLE_RUNS].mean()), 4))
    return rejects


def build_table(shifts: np.ndarray, spreads: np.ndarray, labs: int, seed: int) -> dict:
    with ProcessPoolExecutor() as pool:
        jobs = [pool.submit(simulate_controls, n, shifts, labs, seed) for n in CONTROLS]
        spread_jobs = [pool.submit(simulate_spread, n, spreads, labs, seed) for n in CONTROLS]
        options = [option for job in jobs for option in job.result()]
        spread_rejects = [rejects for job in spread_jobs for rejects in job.result()]
    for option, rejects in zip(options, spread_rejects, strict=True):
        option["spread_rejects"] = rejects
    return {
        "shifts": [round(float(s), 2) for s in shifts],
        "spreads": [round(float(s), 2) for s in spreads],
        "labs": labs,
        "seed": seed,
        "options": options,
    }
