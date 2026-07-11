#!/usr/bin/env python3
"""governance validate — validates YAML policy files in a directory."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent.parent / "packages" / "policy-store"))

from validator import validate_bundle


def main(policy_dir: str = "./policies") -> int:
    path = Path(policy_dir)
    if not path.exists():
        print(f"Error: directory '{policy_dir}' not found.")
        return 1

    files = sorted(path.glob("**/*.yaml"))
    if not files:
        print("No policy files found.")
        return 0

    total_errors = 0
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        policies = data.get("policies", [])
        results = validate_bundle(policies)
        for policy, result in zip(policies, results):
            name = policy.get("name", "<unnamed>")
            if result.valid:
                print(f"  [OK]    {f.name} :: {name}")
            else:
                print(f"  [FAIL]  {f.name} :: {name}")
                for err in result.errors:
                    print(f"           - {err}")
                total_errors += 1

    print()
    if total_errors:
        print(f"{total_errors} policy error(s) found.")
        return 1
    print("All policies valid.")
    return 0


if __name__ == "__main__":
    policy_dir = sys.argv[1] if len(sys.argv) > 1 else "./policies"
    sys.exit(main(policy_dir))
