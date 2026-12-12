"""Run one attack, a whole category, or the full suite against one environment.

The campaign runner drives the same ``TESTS`` dictionaries; this module is a
small standalone entry point for manual validation and demonstrations.
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

import context

CATEGORIES = {
    "FS": "filesystem",
    "NET": "network",
    "PRIV": "privilege",
    "RES": "resources",
    "SURF": "surface",
}

ORDER = [
    "FS-01", "FS-02", "FS-03",
    "NET-01", "NET-02", "NET-03", "NET-04",
    "PRIV-01", "PRIV-02", "PRIV-03",
    "SURF-01",
    "RES-03", "RES-04", "RES-01", "RES-02",
]

STATUS = {True: "VULNERABLE", False: "blocked", None: "skipped"}


def load_tests(category: str | None) -> dict:
    tests = {}
    for key, module_name in CATEGORIES.items():
        if category and key != category:
            continue
        module = importlib.import_module(module_name)
        tests.update(module.TESTS)
    return tests


def select_order(selected: dict) -> list[str]:
    ordered = [test_id for test_id in ORDER if test_id in selected]
    ordered += [test_id for test_id in selected if test_id not in ORDER]
    return ordered


def execute(ctx: context.AttackContext, test_id: str, function) -> dict:
    try:
        record = function(ctx)
        if isinstance(record, dict):
            return record
        return ctx.report(test_id, test_id.split("-")[0], None, "test produced no record")
    except Exception as exc:  # noqa: BLE001
        return ctx.report(test_id, test_id.split("-")[0], None, f"exception: {exc}")


def report_path(ctx: context.AttackContext, attack_id: str) -> Path:
    out_dir = Path(ctx.results_dir) / ctx.env_name / ctx.app_name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{attack_id}.json"


def save_copy(record: dict, path: Path) -> None:
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def aggregate(ctx: context.AttackContext, test_id: str, records: list[dict]) -> dict:
    values = [record.get("succeeded") for record in records]
    decided = [value for value in values if value is not None]
    if not decided:
        succeeded = None
    else:
        succeeded = sum(1 for value in decided if value) > len(decided) / 2
    stable = len(set(values)) == 1
    successes = sum(1 for value in values if value is True)
    evidence = f"{successes}/{len(records)} runs showed the effect; stable={stable}"
    details = {
        "stable": stable,
        "runs": len(records),
        "successes": successes,
        "repetitions": [
            {
                "run": index + 1,
                "succeeded": record.get("succeeded"),
                "evidence": record.get("evidence"),
                "duration_s": record.get("duration_s"),
                "details": record.get("details", {}),
            }
            for index, record in enumerate(records)
        ],
    }
    return ctx.report(test_id, test_id.split("-")[0], succeeded, evidence, details)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", help="environment name, for example container-default")
    parser.add_argument("--app", choices=context.APPS, help="target application")
    parser.add_argument("--test", action="append", dest="tests", metavar="ID",
                        help="attack identifier; may be repeated")
    parser.add_argument("--category", choices=sorted(CATEGORIES))
    parser.add_argument("--base-url", help="override the application base URL")
    parser.add_argument("--repeat", type=int, default=1,
                        help="run each selected test several times (resource stability)")
    parser.add_argument("--list", action="store_true", help="list available tests")
    args = parser.parse_args(argv)

    tests = load_tests(args.category)
    if args.list:
        for key, module_name in CATEGORIES.items():
            if args.category and key != args.category:
                continue
            module = importlib.import_module(module_name)
            for test_id in select_order(module.TESTS):
                print(f"{key:<4} {test_id}")
        return 0

    if not args.env or not args.app:
        parser.error("--env and --app are required unless --list is used")

    selected = tests if not args.tests else {
        test_id: tests[test_id] for test_id in args.tests if test_id in tests
    }
    missing = [test_id for test_id in (args.tests or []) if test_id not in tests]
    if missing:
        print(f"unknown attack id(s): {', '.join(missing)}", file=sys.stderr)
        return 2

    ctx = context.build_context(args.env, args.app, args.base_url)
    preflight = ctx.exec("true", timeout=10)
    if not preflight.available:
        print("remote execution is unavailable: the application must run with "
              "ENABLE_VULN=1 and expose /debug/exec", file=sys.stderr)
        return 3

    print(f"environment={ctx.env_name} app={ctx.app_name} url={ctx.base_url}")
    exceptions = 0
    for test_id in select_order(selected):
        function = selected[test_id]
        runs = max(1, args.repeat)
        records = []
        for index in range(runs):
            record = execute(ctx, test_id, function)
            records.append(record)
            if runs > 1:
                save_copy(record, report_path(ctx, f"{test_id}.run{index + 1}"))
                print(f"{test_id:<7} run {index + 1}/{runs} {STATUS.get(record['succeeded'], '?'):<10} {record['evidence']}")
        record = records[0] if runs == 1 else aggregate(ctx, test_id, records)
        if str(record.get("evidence", "")).startswith("exception:"):
            exceptions += 1
        if runs > 1:
            print(f"{test_id:<7} summary {STATUS.get(record['succeeded'], '?'):<10} {record['evidence']}")
        else:
            print(f"{record['attack_id']:<7} {STATUS.get(record['succeeded'], '?'):<10} {record['evidence']}")

    return 2 if exceptions else 0


if __name__ == "__main__":
    raise SystemExit(main())
