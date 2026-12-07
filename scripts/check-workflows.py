#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Validate every GitHub Actions workflow file before it is pushed.

GitHub does not run a workflow whose YAML fails to parse. Instead it reports a
failed run with zero jobs and the event that pushed the broken file, which is
easy to misread as a job failure. The run then blocks the `workflow_run`
chain, so a broken workflow file can silently stop the daily build and release.

The failure mode worth calling out: a `run: |` block scalar ends at the first
line that is not indented deeper than the block. A heredoc body written at
column 0 therefore terminates the scalar and turns the rest of the script into
new top-level keys. Write such bodies with `echo` inside braces instead, or
indent them and strip the indentation explicitly.

Usage:
    scripts/check-workflows.py                 # check .github/workflows/*.yml
    scripts/check-workflows.py path/to/*.yml
    scripts/check-workflows.py --json

Besides parsing, the three pipeline workflows have structural contracts that a
refactor can silently break (which is how the daily chain stops): the schedules
must stay registered, ``sync-resukisu`` must land BakaSU only (never ReSukiSU or
a foreign SUSFS copy), and every push/build path must keep its
``scripts/ci-guard.py`` gate. These are enforced per file name below.

Exit status: 0 when every file parses and has at least one job, 1 otherwise,
2 on a usage or I/O error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - environment problem, not a workflow bug
    print("error: PyYAML is required (pip install pyyaml)", file=sys.stderr)
    raise SystemExit(2)


# Per-workflow contracts of the daily sync -> build -> release pipeline.
#   schedule : the cron must stay registered (a commented-out schedule is the
#              way the nightly chain silently dies)
#   requires : substrings that must be present in the file
#   forbids  : substrings that must be gone (stale upstreams, foreign syncs)
#   permissions: YAML permission scopes that must be granted
CONTRACTS: dict[str, dict] = {
    "sync-resukisu.yml": {
        "schedule": True,
        "requires": (
            "Baka-SU/BakaSU.git",
            "scripts/ci-guard.py --pre-build",
        ),
        "forbids": (
            "ReSukiSU/ReSukiSU.git",
            "omajili-manbu/susfs4ksu",
        ),
        "permissions": {"contents": "write", "issues": "write"},
    },
    "sync-android15-6.6-lts.yml": {
        "schedule": True,
        "requires": ("scripts/ci-guard.py --pre-build",),
        "forbids": (),
        "permissions": {"contents": "write", "issues": "write"},
    },
    "build-kernel.yml": {
        "schedule": True,
        "requires": (
            "scripts/ci-guard.py --pre-build",
            "scripts/ci-guard.py --post-build",
            "dwarves",
            "[ci-guard] build-kernel failed",
        ),
        "forbids": (),
        "permissions": {"contents": "write", "actions": "read", "issues": "write"},
    },
}


def contract_problems(
    name: str, text: str, triggers: dict | list | str | None, data: dict
) -> list[str]:
    """Return the pipeline contract violations for one workflow file."""
    contract = CONTRACTS.get(name)
    if not contract:
        return []

    problems: list[str] = []
    if contract.get("schedule"):
        # A commented-out `# schedule:` must not count: it is exactly how the
        # nightly chain was silently disabled before.
        has_schedule = (
            isinstance(triggers, dict) and "schedule" in triggers
        ) or re.search(r"^  schedule:\s*$", text, re.MULTILINE) is not None
        if not has_schedule:
            problems.append(
                "schedule is not registered (commented out?) - "
                "the daily pipeline would never run"
            )

    for needle in contract.get("requires", ()):
        if needle not in text:
            problems.append(f"missing required contract fragment: {needle!r}")

    for needle in contract.get("forbids", ()):
        if needle in text:
            problems.append(f"stale/forbidden contract fragment: {needle!r}")

    granted = data.get("permissions") if isinstance(data, dict) else None
    for scope, level in contract.get("permissions", {}).items():
        actual = granted.get(scope) if isinstance(granted, dict) else None
        if actual != level:
            problems.append(f"permissions.{scope} must be {level!r} (got {actual!r})")

    return problems


def check(path: Path) -> dict:
    """Return a result dict for one workflow file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"file": str(path), "ok": False, "error": f"cannot read: {exc}"}

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        # Trim PyYAML's multi-line report to the first two lines; the rest is
        # usually a caret diagram that does not help in a one-line summary.
        lines = [line for line in str(exc).splitlines() if line.strip()]
        return {
            "file": str(path),
            "ok": False,
            "error": " | ".join(lines[:3]),
        }

    if not isinstance(data, dict):
        return {"file": str(path), "ok": False, "error": "top level is not a mapping"}

    # PyYAML resolves the bare `on:` key to boolean True under YAML 1.1.
    # GitHub reads the file as YAML 1.2 and sees the string "on".
    triggers = data.get("on", data.get(True))
    if triggers is None:
        return {"file": str(path), "ok": False, "error": "no 'on:' trigger block"}

    jobs = data.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return {"file": str(path), "ok": False, "error": "no jobs defined"}

    problems = contract_problems(path.name, text, triggers, data)
    if problems:
        return {"file": str(path), "ok": False, "error": " | ".join(problems)}

    return {
        "file": str(path),
        "ok": True,
        "triggers": sorted(triggers) if isinstance(triggers, dict) else [str(triggers)],
        "jobs": sorted(jobs),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="workflow files (default: .github/workflows/*.yml and *.yaml)",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    if args.paths:
        targets = args.paths
    else:
        root = Path(__file__).resolve().parent.parent
        directory = root / ".github/workflows"
        if not directory.is_dir():
            print(f"error: {directory} not found", file=sys.stderr)
            return 2
        targets = sorted(list(directory.glob("*.yml")) + list(directory.glob("*.yaml")))

    if not targets:
        print("error: no workflow files found", file=sys.stderr)
        return 2

    results = [check(path) for path in targets]
    failed = [r for r in results if not r["ok"]]

    if args.json:
        print(json.dumps({"ok": not failed, "workflows": results}, indent=2))
        return 0 if not failed else 1

    for result in results:
        name = result["file"]
        if result["ok"]:
            print(f"[OK  ] {name}")
            print(f"       triggers: {', '.join(result['triggers'])}")
            print(f"       jobs    : {', '.join(result['jobs'])}")
        else:
            print(f"[FAIL] {name}")
            print(f"       {result['error']}")

    print()
    if failed:
        print(f"{len(failed)} of {len(results)} workflow file(s) failed.")
        print("A file that does not parse is never run by GitHub (red run with zero")
        print("jobs); a broken contract stops the daily sync -> build -> release")
        print("chain or drops the ci-guard gate. Fix before pushing.")
        return 1

    print(
        f"All {len(results)} workflow file(s) parse, define at least one job "
        "and honour their pipeline contracts."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
