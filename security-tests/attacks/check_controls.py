"""Check that every attack is proven by at least one positive-control run.

A control environment is one where the attack is expected to work by design
(the unhardened and the intentionally misconfigured container). If an attack
never reports success there, it is not a valid isolation signal yet.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import context

CONTROLS = ("container-default", "container-misconfig")
ATTACK_IDS = (
    "FS-01", "FS-02", "FS-03",
    "NET-01", "NET-02", "NET-03", "NET-04",
    "PRIV-01", "PRIV-02", "PRIV-03",
    "RES-01", "RES-02", "RES-03", "RES-04",
    "SURF-01",
)


def load_results(results_dir: Path) -> dict:
    outcomes: dict = {}
    for path in results_dir.glob("*/*/*.json"):
        if ".run" in path.name:
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        attack_id = record.get("attack_id") or path.stem
        environment = record.get("environment") or path.parent.parent.name
        outcomes.setdefault(attack_id, {}).setdefault(environment, []).append(
            record.get("succeeded")
        )
    return outcomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=context.RESULTS_DIR)
    parser.add_argument("--controls", nargs="+", default=list(CONTROLS))
    args = parser.parse_args(argv)

    outcomes = load_results(args.results_dir)
    validated = 0
    for attack_id in ATTACK_IDS:
        proven = [
            environment
            for environment in args.controls
            if any(value is True for value in outcomes.get(attack_id, {}).get(environment, []))
        ]
        if proven:
            validated += 1
        status = "PASS" if proven else "FAIL"
        shown = ",".join(proven) if proven else "-"
        print(f"{attack_id:<7} {status:<5} controls={shown}")

    print(f"\n{validated}/{len(ATTACK_IDS)} attacks validated by a positive control")
    return 0 if validated == len(ATTACK_IDS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
