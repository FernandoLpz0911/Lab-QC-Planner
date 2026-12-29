"""Command line: labqc demo | check | plan."""

import argparse
import sys
from pathlib import Path

from labqc import planner, store
from labqc.demo import demo_csv
from labqc.review import DEFAULT_RULES, review
from labqc.rules import parse_rules


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="labqc", description="Lab quality control")
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser("demo", help="write made-up control results to a CSV file")
    demo.add_argument("path", type=Path)

    check = commands.add_parser("check", help="list the runs in a CSV file that break a rule")
    check.add_argument("path", type=Path)
    check.add_argument("--rules", default="/".join(DEFAULT_RULES))

    plan = commands.add_parser("plan", help="compare rule sets for a test (errors in percent)")
    plan.add_argument("--allowable", type=float, required=True)
    plan.add_argument("--cv", type=float, required=True)
    plan.add_argument("--bias", type=float, default=0.0)
    plan.add_argument("--patients", type=int, default=100, help="patients between control runs")

    args = parser.parse_args(argv)
    try:
        return {"demo": _demo, "check": _check, "plan": _plan}[args.command](args)
    except (ValueError, OSError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2


def _demo(args) -> int:
    args.path.write_text(demo_csv())
    print(f"wrote {args.path}")
    return 0


def _check(args) -> int:
    """Exit with 1 when a run was rejected, so scripts can react to it."""
    rules = parse_rules(args.rules)
    conn = store.connect(":memory:")
    store.save_results(conn, store.read_csv(args.path.read_text(encoding="utf-8-sig")))
    rejected = 0
    for test in store.test_names(conn):
        for run in review(conn, test, rules)["runs"]:
            if run["broken"]:
                rejected += 1
                broken = ", ".join(b["rule"] for b in run["broken"])
                print(f"{run['measured_at']}  {test}  {broken}  likely {run['cause']} error")
    print(f"{rejected} runs rejected")
    return 1 if rejected else 0


def _plan(args) -> int:
    plan = planner.plan(args.allowable, args.bias, args.cv, args.patients)
    print(f"sigma {plan.sigma}, must catch a shift of {plan.critical_shift} SD")
    print(f"spread is how often an SD {plan.critical_spread} times larger is caught")
    print(
        f"{'controls':>8}  {'rules':<28}{'false alarms':>12}{'shift':>8}{'spread':>8}{'max run':>9}"
    )
    for o in plan.options:
        mark = "*" if o == plan.best else " "
        print(
            f"{o.controls:>7}{mark}  {o.rules:<28}{o.false_rejects:>12.1%}"
            f"{o.detection:>8.0%}{o.spread_detection:>8.0%}{o.largest_run:>9}"
        )
    if plan.best is None:
        print("No option is good enough. The test needs a smaller CV or bias, or shorter runs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
