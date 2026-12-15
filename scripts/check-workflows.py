#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Validate every GitHub Actions workflow file before it is pushed.

GitHub does not run a workflow whose YAML fails to parse. Instead it reports a
failed run with zero jobs and the event that pushed the broken file, which is
easy to misread as a job failure. The run then blocks the pipeline chain, so a
broken workflow file can silently stop the nightly build and release.

The failure mode worth calling out: a `run: |` block scalar ends at the first
line that is not indented deeper than the block. A heredoc body or a multi-line
`python3 -c '...'` program written at column 0 therefore terminates the scalar
and turns the rest of the script into new top-level keys. Write such bodies with
`echo` inside braces instead, use `jq` (whitespace insensitive) for JSON, or
indent them and strip the indentation explicitly.

Besides parsing, the pipeline workflows have structural contracts that a
refactor can silently break (which is how the nightly chain stops):

  * ``nightly-pipeline.yml`` is the ONLY scheduled workflow. It calls the four
    component syncs in strict order (``needs:``) and then calls
    ``build-kernel.yml`` exactly once, so one night produces at most one
    Release containing all four components. Four independently scheduled syncs
    chained through ``workflow_run`` used to trigger four 45-minute builds per
    night, three of them publishing a half-updated tree.
  * every child workflow (the four syncs and the build) keeps
    ``workflow_dispatch`` (single component, manually re-runnable) and
    ``workflow_call`` (called by the orchestrator), and must NOT have its own
    ``schedule:`` or ``workflow_run:``.
  * ``sync-resukisu`` lands BakaSU only (never ReSukiSU or a foreign SUSFS copy).
  * ``sync-susfs`` tracks ``fs/.susfs-upstream-sha`` and gates on changed
    ``kernel_patches/*.patch`` hook patches.
  * ``sync-nomount`` tracks ``fs/nomount/.upstream-meta``, preserves the in-tree
    ``fs/nomount/Kconfig`` and checks ``NOMOUNT_BASE_VERSION``.
  * ``build-kernel`` runs ``ci-guard.py --pre-build`` and ``--post-build`` and
    publishes the kernel, the BakaSU manager APK and the NoMount metamodule zip
    together.

These are enforced per file name below.

Usage:
    scripts/check-workflows.py                 # check .github/workflows/*.yml
    scripts/check-workflows.py path/to/*.yml
    scripts/check-workflows.py --json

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


ORCHESTRATOR = "nightly-pipeline.yml"
BUILD = "build-kernel.yml"

# The orchestrator must call these reusable workflows in exactly this order.
PIPELINE_ORDER: tuple[tuple[str, str], ...] = (
    ("sync-lts", "./.github/workflows/sync-android15-6.6-lts.yml"),
    ("sync-bakasu", "./.github/workflows/sync-resukisu.yml"),
    ("sync-susfs", "./.github/workflows/sync-susfs.yml"),
    ("sync-nomount", "./.github/workflows/sync-nomount.yml"),
    ("build-and-release", f"./.github/workflows/{BUILD}"),
)

SYNC_CONCURRENCY_GROUP = "kernel-bsp-rodin-v-oss-bp"

# Per-workflow contracts of the nightly sync -> build -> release pipeline.
#   schedule         : must the file register an active `schedule:` trigger?
#   triggers_required: trigger keys that must be registered
#   forbids_triggers : trigger keys that must NOT be registered (only the
#                      orchestrator is allowed to be scheduled / chained)
#   requires         : substrings that must be present in the file
#   forbids          : substrings that must be gone (stale upstreams, foreign syncs)
#   permissions      : YAML permission scopes that must be granted
#   concurrency_group: exact value required in `concurrency: group:`
#   pipeline         : also verify the sequential `needs:` chain of the caller
CONTRACTS: dict[str, dict] = {
    ORCHESTRATOR: {
        "schedule": True,
        "triggers_required": ("schedule", "workflow_dispatch"),
        "forbids_triggers": ("workflow_run",),
        "requires": (
            "cron:",
            "force_build",
            "if: always()",
        ),
        "forbids": ("ReSukiSU/ReSukiSU.git", "omajili-manbu/susfs4ksu"),
        "permissions": {"contents": "write", "issues": "write", "actions": "read"},
        "pipeline": True,
    },
    "sync-android15-6.6-lts.yml": {
        "schedule": False,
        "triggers_required": ("workflow_dispatch", "workflow_call"),
        "forbids_triggers": ("schedule", "workflow_run"),
        "requires": ("bsp-rodin-v-oss-bp",),
        "requires_code": ("python3 scripts/ci-guard.py --pre-build",),
        "forbids": ("ReSukiSU/ReSukiSU.git", "omajili-manbu/susfs4ksu"),
        "permissions": {"contents": "write", "issues": "write"},
        "concurrency_group": SYNC_CONCURRENCY_GROUP,
    },
    "sync-resukisu.yml": {
        "schedule": False,
        "triggers_required": ("workflow_dispatch", "workflow_call"),
        "forbids_triggers": ("schedule", "workflow_run"),
        "requires": ("Baka-SU/BakaSU.git", "drivers/kernelsu"),
        "requires_code": ("python3 scripts/ci-guard.py --pre-build",),
        "forbids": (
            "ReSukiSU/ReSukiSU.git",
            "omajili-manbu/susfs4ksu",
        ),
        "permissions": {"contents": "write", "issues": "write"},
        "concurrency_group": SYNC_CONCURRENCY_GROUP,
    },
    "sync-susfs.yml": {
        "schedule": False,
        "triggers_required": ("workflow_dispatch", "workflow_call"),
        "forbids_triggers": ("schedule", "workflow_run"),
        "requires": (
            "simonpunk/susfs4ksu.git",
            "gki-android15-6.6",
            "fs/.susfs-upstream-sha",
            "PATCH_ISSUE_TITLE",
        ),
        # The hook-patch gate itself: the diff has to be inspected for changed
        # top-level `kernel_patches/*.patch` files, otherwise the sync would
        # blindly overwrite the kernel hooks and move the frozen GKI ABI.
        "requires_code": (
            "python3 scripts/ci-guard.py --pre-build",
            r"'^kernel_patches/[^/]+\.patch$'",
        ),
        "forbids": ("ReSukiSU/ReSukiSU.git", "omajili-manbu/susfs4ksu"),
        "permissions": {"contents": "write", "issues": "write"},
        "concurrency_group": SYNC_CONCURRENCY_GROUP,
    },
    "sync-nomount.yml": {
        "schedule": False,
        "triggers_required": ("workflow_dispatch", "workflow_call"),
        "forbids_triggers": ("schedule", "workflow_run"),
        "requires": (
            "maxsteeel/nomount.git",
            "fs/nomount/.upstream-meta",
            "fs/nomount/Kconfig",
        ),
        "requires_code": (
            "python3 scripts/ci-guard.py --pre-build",
            "NOMOUNT_BASE_VERSION",
        ),
        "forbids": ("ReSukiSU/ReSukiSU.git", "omajili-manbu/susfs4ksu"),
        "permissions": {"contents": "write", "issues": "write"},
        "concurrency_group": SYNC_CONCURRENCY_GROUP,
    },
    BUILD: {
        "schedule": False,
        "triggers_required": ("workflow_dispatch", "workflow_call"),
        "forbids_triggers": ("schedule", "workflow_run"),
        "requires": (
            # reachable both manually and from the scheduled/manual orchestrator
            # (reusable workflows inherit the caller's github.event_name)
            "github.event_name == 'workflow_call'",
            "github.event_name == 'schedule'",
            "inputs.force",
            "dwarves",
            # component 2: BakaSU manager APKs come from the pinned commit
            "Baka-SU/BakaSU",
            # component 4: NoMount metamodule zip, pinned by the metadata file
            "fs/nomount/.upstream-meta",
            # component 1: kernel AnyKernel3 zip
            "AnyKernel3",
            # AI-assisted Release notes; the key is only ever a secret reference
            "AI_API_KEY: ${{ secrets.AI_API_KEY }}",
            "body_path: release-notes.md",
            "release-assets/*",
            "[ci-guard] build-kernel failed",
        ),
        # These have to be executed, not just described.
        "requires_code": (
            # the two hard gates
            "python3 scripts/ci-guard.py --pre-build",
            "python3 scripts/ci-guard.py --post-build",
            # the three bundled assets must all reach release-assets/
            "cp -f manager/*.apk release-assets/",
            "cp -f nomount-module/*.zip release-assets/",
            "metamodule=true",
            # AI notes with a deterministic fallback
            "python3 scripts/gen-release-notes.py",
        ),
        "forbids": ("ReSukiSU/ReSukiSU.git", "omajili-manbu/susfs4ksu"),
        "permissions": {"contents": "write", "actions": "read", "issues": "write"},
    },
}


def trigger_keys(triggers: dict | list | str | None) -> set[str]:
    """Return the registered trigger names of an `on:` block."""
    if isinstance(triggers, dict):
        return {str(key) for key in triggers}
    if isinstance(triggers, list):
        return {str(item) for item in triggers}
    if isinstance(triggers, str):
        return {triggers}
    return set()


def executable_text(data: dict) -> str:
    """Return every `run:` script body with comment-only lines dropped.

    A contract fragment has to be *executed*, not merely mentioned: guard
    invocations are easy to leave behind in a `# ...` comment or in the prose of
    an `echo` that explains the failure mode, which would make a substring check
    pass on a workflow that no longer runs the gate at all.
    """
    chunks: list[str] = []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, dict):
        return ""
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            script = step.get("run")
            if not isinstance(script, str):
                continue
            chunks.extend(
                line
                for line in script.splitlines()
                if not line.lstrip().startswith("#")
            )
    return "\n".join(chunks)


def pipeline_problems(data: dict) -> list[str]:
    """Verify the orchestrator's strict sequential `needs:` chain."""
    problems: list[str] = []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, dict):
        return ["no jobs to check"]

    # Every `uses:` in the orchestrator must be one of the expected children,
    # exactly once.
    called: dict[str, list[str]] = {}
    for name, job in jobs.items():
        if not isinstance(job, dict):
            continue
        target = job.get("uses")
        if isinstance(target, str):
            called.setdefault(target, []).append(str(name))

    expected = {path for _, path in PIPELINE_ORDER}
    for target, names in sorted(called.items()):
        if target not in expected:
            problems.append(
                f"unexpected reusable workflow call {target!r} in job(s) {names}"
            )
        elif len(names) > 1:
            problems.append(
                f"{target!r} is called by {len(names)} jobs {names} - "
                "it must run exactly once per night"
            )
    for path in sorted(expected - set(called)):
        problems.append(f"reusable workflow {path!r} is never called")

    # Strict chain: each stage needs the previous one, and the build needs all
    # four syncs so it can never start before them.
    sync_jobs: list[str] = []
    previous: str | None = None
    for name, path in PIPELINE_ORDER:
        job = jobs.get(name)
        if not isinstance(job, dict):
            problems.append(f"missing job {name!r} (expected to call {path})")
            previous = None
            continue
        if job.get("uses") != path:
            problems.append(
                f"job {name!r} must call {path!r} (got {job.get('uses')!r})"
            )
        needs = job.get("needs")
        needs_list = [needs] if isinstance(needs, str) else list(needs or [])
        if previous is not None:
            if previous not in needs_list:
                problems.append(
                    f"job {name!r} must run after {previous!r} (needs: {needs_list}) "
                    "- the syncs have to be sequential, they all push one branch"
                )
            # A failing/blocked sync must not cancel the rest of the night.
            if "always()" not in str(job.get("if", "")):
                problems.append(
                    f"job {name!r} must be guarded with `if: always()` so a blocked "
                    "sync does not cancel the remaining syncs and the build"
                )
        else:
            sync_jobs = []
        if name != PIPELINE_ORDER[-1][0]:
            sync_jobs.append(name)
        previous = name

    build_job = jobs.get(PIPELINE_ORDER[-1][0])
    if isinstance(build_job, dict):
        needs = build_job.get("needs")
        needs_list = [needs] if isinstance(needs, str) else list(needs or [])
        missing = [name for name in sync_jobs if name not in needs_list]
        if missing:
            problems.append(
                f"job {PIPELINE_ORDER[-1][0]!r} must need all four sync jobs; "
                f"missing {missing} - the build would start before a component synced"
            )
        with_block = build_job.get("with")
        if not isinstance(with_block, dict) or "force" not in with_block:
            problems.append(
                f"job {PIPELINE_ORDER[-1][0]!r} must forward `force` to "
                f"{BUILD} via `with:`"
            )
        # The Release-notes highlights need the AI_* repository secrets; a
        # reusable workflow only receives them when the caller inherits them.
        if build_job.get("secrets") != "inherit":
            problems.append(
                f"job {PIPELINE_ORDER[-1][0]!r} must pass `secrets: inherit` to "
                f"{BUILD} - otherwise the AI_* Release-notes secrets never arrive "
                "and the highlights always fall back"
            )

    return problems


def contract_problems(
    name: str, text: str, triggers: dict | list | str | None, data: dict
) -> list[str]:
    """Return the pipeline contract violations for one workflow file."""
    contract = CONTRACTS.get(name)
    if not contract:
        return []

    problems: list[str] = []
    keys = trigger_keys(triggers)

    # A commented-out `# schedule:` must not count: it is exactly how the
    # nightly chain was silently disabled before.
    has_schedule = "schedule" in keys or (
        re.search(r"^  schedule:\s*$", text, re.MULTILINE) is not None
    )
    if contract.get("schedule") and not has_schedule:
        problems.append(
            "schedule is not registered (commented out?) - "
            "the nightly pipeline would never run"
        )
    if not contract.get("schedule") and has_schedule:
        problems.append(
            "must not register its own `schedule:` - only "
            f"{ORCHESTRATOR} is scheduled, otherwise every component sync "
            "would start its own build and publish a half-updated Release"
        )

    for key in contract.get("triggers_required", ()):
        if key not in keys:
            problems.append(f"trigger {key!r} is not registered")
    for key in contract.get("forbids_triggers", ()):
        if key in keys:
            problems.append(
                f"trigger {key!r} must be removed - the nightly pipeline "
                "orchestrates this workflow"
            )

    for needle in contract.get("requires", ()):
        if needle not in text:
            problems.append(f"missing required contract fragment: {needle!r}")

    code = executable_text(data)
    for needle in contract.get("requires_code", ()):
        if needle not in code:
            problems.append(
                f"missing required executable fragment: {needle!r} "
                "(a `run:` step must actually do this, a comment is not enough)"
            )

    for needle in contract.get("forbids", ()):
        if needle in text:
            problems.append(f"stale/forbidden contract fragment: {needle!r}")

    granted = data.get("permissions") if isinstance(data, dict) else None
    for scope, level in contract.get("permissions", {}).items():
        actual = granted.get(scope) if isinstance(granted, dict) else None
        if actual != level:
            problems.append(f"permissions.{scope} must be {level!r} (got {actual!r})")

    expected_group = contract.get("concurrency_group")
    if expected_group is not None:
        concurrency = data.get("concurrency") if isinstance(data, dict) else None
        actual_group = (
            concurrency.get("group") if isinstance(concurrency, dict) else None
        )
        if actual_group != expected_group:
            problems.append(
                f"concurrency.group must be {expected_group!r} (got {actual_group!r}) "
                "- the component syncs must serialize, they push one branch"
            )

    if contract.get("pipeline"):
        problems.extend(pipeline_problems(data))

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
        "triggers": sorted(trigger_keys(triggers)),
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
        print("jobs); a broken contract stops the nightly pipeline or drops the")
        print("ci-guard gate. Fix before pushing.")
        return 1

    print(
        f"All {len(results)} workflow file(s) parse, define at least one job "
        "and honour their pipeline contracts."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
