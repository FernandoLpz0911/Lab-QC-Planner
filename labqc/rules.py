"""The control rules, written for reading one run at a time.

Every result is a z-score: how many standard deviations it is from the target mean of its
control material. A run is the set of controls measured together, one per level.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

RULES = {
    "1-2s": "One control is more than 2 SD from its mean",
    "1-2.5s": "One control is more than 2.5 SD from its mean",
    "1-3s": "One control is more than 3 SD from its mean",
    "1-3.5s": "One control is more than 3.5 SD from its mean",
    "2-2s": "Two in a row are more than 2 SD out on the same side",
    "R-4s": "In one run, one control is above +2 SD and another below -2 SD",
    "4-1s": "Four in a row are more than 1 SD out on the same side",
    "10x": "Ten in a row are on the same side of the mean",
}
_LIMITS = {"1-2s": 2.0, "1-2.5s": 2.5, "1-3s": 3.0, "1-3.5s": 3.5}

# What each rule tends to catch, used to suggest where to look first.
RANDOM_ERROR = {"1-3s", "1-3.5s", "R-4s"}

Run = dict[int, float]  # level -> z-score


@dataclass(frozen=True)
class Violation:
    rule: str
    levels: tuple[int, ...]


def parse_rules(text: str | Iterable[str]) -> tuple[str, ...]:
    """Turn "1-3s/2-2s" into rule names, in the order of RULES. Unknown names raise ValueError."""
    names = [n.strip() for n in text.split("/")] if isinstance(text, str) else list(text)
    unknown = [n for n in names if n not in RULES]
    if unknown or not names:
        raise ValueError(f"unknown rule: {', '.join(unknown) or 'none given'}")
    return tuple(rule for rule in RULES if rule in names)


def _same_side(values: Sequence[float], count: int, limit: float) -> bool:
    """Whether the last `count` values are all beyond the limit on one side."""
    last = values[-count:]
    if len(last) < count:
        return False
    return all(v > limit for v in last) or all(v < -limit for v in last)


def check_run(run: Run, history: Sequence[Run], rules: Sequence[str]) -> list[Violation]:
    """The rules this run breaks. `history` holds the earlier runs since the last rejection."""
    found = []
    levels = sorted(run)
    for rule in rules:
        if rule in _LIMITS:
            hit = [level for level in levels if abs(run[level]) > _LIMITS[rule]]
        elif rule == "2-2s":
            hit = _two_in_a_row(run, levels, history)
        elif rule == "R-4s":
            high = [level for level in levels if run[level] > 2]
            low = [level for level in levels if run[level] < -2]
            hit = sorted(high + low) if high and low else []
        elif rule == "4-1s":
            hit = _streak(run, levels, history, 4, 1.0, within_level=True)
        else:
            hit = _streak(run, levels, history, 10, 0.0, within_level=False)
        if hit:
            found.append(Violation(rule, tuple(hit)))
    return found


def _two_in_a_row(run: Run, levels: list[int], history: Sequence[Run]) -> list[int]:
    hit = set()
    for a, b in zip(levels, levels[1:], strict=False):
        if _same_side([run[a], run[b]], 2, 2.0):
            hit |= {a, b}
    for level in levels:
        before = [r[level] for r in history if level in r][-1:]
        if _same_side([*before, run[level]], 2, 2.0):
            hit.add(level)
    return sorted(hit)


def _streak(
    run: Run,
    levels: list[int],
    history: Sequence[Run],
    count: int,
    limit: float,
    *,
    within_level: bool,
) -> list[int]:
    """Levels where a streak of `count` ends, reading all controls in the order measured.

    With within_level, each control material is also read on its own.
    """
    hit = set()
    sequence = [r[level] for r in history[-count:] for level in sorted(r)]
    for level in levels:
        sequence.append(run[level])
        if _same_side(sequence, count, limit):
            hit.add(level)
        if within_level:
            own = [r[level] for r in history if level in r] + [run[level]]
            if _same_side(own, count, limit):
                hit.add(level)
    return sorted(hit)


def check_runs(runs: Sequence[Run], rules: Sequence[str]) -> list[list[Violation]]:
    """Check runs in order. A rejected run clears the history, because the lab fixes the problem
    and starts again."""
    results = []
    history: list[Run] = []
    for run in runs:
        violations = check_run(run, history, rules)
        results.append(violations)
        history = [] if violations else [*history[-9:], run]
    return results


def likely_cause(violations: Sequence[Violation]) -> str:
    """Random error if only spread-type rules broke, otherwise systematic error."""
    if not violations:
        return ""
    return "random" if all(v.rule in RANDOM_ERROR for v in violations) else "systematic"
