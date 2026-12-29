#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Fail-fast guard rails for the automatic sync -> build -> release pipeline.

The nightly pipeline (``nightly-pipeline.yml``) runs four component syncs
(``sync-android15-6.6-lts``, ``sync-resukisu``, ``sync-susfs``,
``sync-nomount``) unattended and then calls ``build-kernel`` once.  A wrong tree
therefore does not stop at a red run: it gets committed, pushed and published as
a flashable Release, and the only way back is a manual reflash by the device
owner.  This script is the mandatory gate in front of those steps.

``--pre-build`` (run in the working tree before committing/pushing/building)
  1. the critical Rodin patches are still in place
     (``kernel/module/main.c`` mkp/zram/zsmalloc skip, the SUSFS
      ``st_susfs_sus_type_hlist.type_value`` field, ``-DKSU_NO_PREINIT`` in both
      the BakaSU code generator and ``fs/Makefile``, preinit runner disabled);
  2. ``arch/arm64/configs/gki_defconfig`` still enables the required options and
     still leaves every debug/lockdep option off;
  3. the vendored NoMount subsystem is present and wired in
     (``fs/nomount/nomount.c``, ``fs/Makefile``, ``fs/Kconfig``);
  4. component upstream metadata is coherent, because every Release bundles the
     userspace half of the same versions:
       - ``fs/.susfs-upstream-sha`` holds the 40-char sha of the vendored
         ``simonpunk/susfs4ksu@gki-android15-6.6`` commit;
       - ``fs/nomount/.upstream-meta`` holds ``NOMOUNT_REPO`` / ``NOMOUNT_TAG`` /
         ``NOMOUNT_SHA`` / ``NOMOUNT_BASE_VERSION``, and ``NOMOUNT_BASE_VERSION``
         is exactly the ``#define NOMOUNT_BASE_VERSION`` compiled into
         ``fs/nomount/nomount.h`` (otherwise build-kernel would bundle a
         metamodule that speaks a different protocol than the driver);
       - ``drivers/kernelsu/Kbuild`` still pins a numeric ``KSU_LOCAL_VERSION``
         and an 8-hex ``KSU_COMMIT_SHA`` (a ``$(shell git ...)`` value there
         would silently report the kernel tree's own history);
  5. repo/compat integrity: ``README.md`` == ``README.zh-CN.md``,
     ``.github/scripts/ksu_susfs_compat.py --root .`` and
     ``scripts/check-workflows.py`` both pass.

``--post-build <build_dir>`` (run in the build directory after ``make Image
Image.lz4`` and before packaging/uploading/publishing)
  1. the *generated* ``.config`` keeps the same invariants.  This is the check
     that matters: Kconfig ``select``/``default`` can pull a forbidden option
     (``PROVE_LOCKING``, ``READ_ONLY_THP_FOR_FS``, ...) back in even though
     ``gki_defconfig`` never mentions it, and that silently changes frozen
     struct layouts;
  2. both boot images carry the expected magic
     (``Image`` @ 0x38 == ``ARMd``, ``Image.lz4`` @ 0 == ``02214c18`` LZ4 legacy);
  3. the ``vmlinux`` really contains the Rodin module-skip strings, proving the
     patch was compiled in and not lost to a botched merge;
  4. the ``vmlinux`` really contains the NoMount subsystem (its init/error
     printk literals), proving CONFIG_NOMOUNT linked in and did not silently
     stay out of the image;
  5. the frozen GKI ABI still matches (``scripts/abi-guard.py --use-stg``).

Usage:
    scripts/ci-guard.py --pre-build
    scripts/ci-guard.py --post-build .local/build/test-6.6.163
    scripts/ci-guard.py --pre-build --post-build <dir> --root .
    scripts/ci-guard.py --pre-build --json

Exit status: 0 when every check passes, 1 when a check fails, 2 on a usage or
I/O error.  Any non-zero exit must abort the workflow step before the tree is
pushed or a Release is published.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- config invariants -----------------------------------------------------
# These are hard requirements, not preferences:
#   BBRv3 + FQ  : the device's whole congestion-control setup depends on them.
#   MGLRU       : multi-generational LRU, the memory behaviour on HyperOS.
#   FORCE_LOAD  : prebuilt vendor modules must load even on CRC mismatch.
#   KSU (+SUSFS): root + hiding, the reason this kernel exists.
REQUIRED_CONFIG = (
    "CONFIG_TCP_CONG_BBR3",
    "CONFIG_DEFAULT_BBR3",
    "CONFIG_NET_SCH_FQ",
    "CONFIG_LRU_GEN",
    "CONFIG_LRU_GEN_ENABLED",
    "CONFIG_MODULE_FORCE_LOAD",
    "CONFIG_KSU",
    "CONFIG_KSU_SUSFS",
    # NoMount path-redirection subsystem (vendored fs/nomount/), the module
    # side of the NoMount metamodule.
    "CONFIG_NOMOUNT",
    # Core Droidspaces GKI container options (backed by the task_struct
    # ANDROID_KABI_RESERVE(6..8) patch in include/linux/sched.h).
    "CONFIG_SYSVIPC",
    "CONFIG_POSIX_MQUEUE",
    "CONFIG_PID_NS",
    "CONFIG_IPC_NS",
    "CONFIG_USER_NS",
    "CONFIG_DEVTMPFS",
)

# Any of these enabled (=y or =m) changes struct layout / adds instrumentation
# to the frozen GKI ABI, or is simply a debug option that must never ship.
# CONFIG_READ_ONLY_THP_FOR_FS is the documented killer: it adds atomic_t nr_thps
# to struct address_space (240 -> 244 bytes) and hangs the device at the logo.
FORBIDDEN_CONFIG = (
    "CONFIG_PROVE_LOCKING",
    "CONFIG_LOCKDEP",
    "CONFIG_DEBUG_SPINLOCK",
    "CONFIG_DEBUG_MUTEXES",
    "CONFIG_TRACE_IRQFLAGS",
    "CONFIG_FUNCTION_TRACER",
    "CONFIG_FUNCTION_GRAPH_TRACER",
    "CONFIG_READ_ONLY_THP_FOR_FS",
    "CONFIG_DEBUG_ATOMIC_SLEEP",
    "CONFIG_DEBUG_PREEMPT",
    "CONFIG_DEBUG_LIST",
    "CONFIG_DEBUG_OBJECTS",
    "CONFIG_DEBUG_OBJECTS_FREE",
    "CONFIG_DEBUG_OBJECTS_TIMERS",
    # Droidspaces optional options that break frozen GKI struct layouts (no
    # kABI padding available), plus auto-mounting devtmpfs before Android init.
    "CONFIG_CFS_BANDWIDTH",
    "CONFIG_CGROUP_PIDS",
    "CONFIG_DEVTMPFS_MOUNT",
)

# lib/zstd structs are allowed to differ from the frozen .stg snapshot (see
# scripts/abi-guard.py), but only while zstd stays built-in: a vendor module
# cannot then be compiled against those layouts.
ZSTD_BUILTIN_CONFIG = ("CONFIG_ZSTD_COMPRESS", "CONFIG_ZSTD_DECOMPRESS")

IMAGE_ARM64_MAGIC = (0x38, b"ARMd")  # Image header, "ARMd" at 0x38
IMAGE_LZ4_MAGIC = (0x00, b"\x02\x21\x4c\x18")  # LZ4 legacy 0x184C2102, LE

MKP_STRING = "stock KPP blob, not run on this tree"
SKIP_LOAD_STRING = "module %s: %s, skipping load"

# Literals printed by fs/nomount/nomount.c (nm_info/nm_err prefix the message
# with "NoMount: "). If these are missing from vmlinux, nomount_init() was
# never linked in - the metamodule would then find no key type to talk to.
NOMOUNT_STRINGS = (
    "NoMount: [ERROR] Failed to register key type",
    "NoMount: Loaded successfully",
)

PREINIT_MK = "drivers/kernelsu/tools/code_generation/code_generation.mk"

# Component upstream metadata. These files pin what the Release bundles next to
# the Image (SuSFS source commit, NoMount release + driver protocol version), so
# a wrong or stale value ships a mismatched userspace half.
SUSFS_SHA_FILE = "fs/.susfs-upstream-sha"
NOMOUNT_META_FILE = "fs/nomount/.upstream-meta"
NOMOUNT_HEADER = "fs/nomount/nomount.h"
KSU_KBUILD = "drivers/kernelsu/Kbuild"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
TAG_RE = re.compile(r"^v?[0-9][0-9A-Za-z._+-]*$")
NOMOUNT_BASE_DEFINE_RE = re.compile(
    r'^#define\s+NOMOUNT_BASE_VERSION\s+"([^"]*)"', re.MULTILINE
)


@dataclass
class Result:
    """Outcome of one named check."""

    name: str
    ok: bool = True
    details: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.ok = False
        self.details.append(message)

    def note(self, message: str) -> None:
        self.details.append(message)


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


# --- Kconfig helpers -------------------------------------------------------


def read_config(path: Path) -> dict[str, str]:
    """Parse a Kconfig file into {option: value}.

    ``=y`` / ``=m`` / ``=<value>`` map to their literal value; a
    ``# CONFIG_FOO is not set`` line maps to ``"n"``; an option that is simply
    absent is *not* in the dict.
    """
    values: dict[str, str] = {}
    text = read_text(path)
    if text is None:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#") and line.endswith(" is not set"):
            match = re.match(r"#\s*(CONFIG_[A-Za-z0-9_]+)\s+is not set$", line)
            if match:
                values[match.group(1)] = "n"
            continue
        match = re.match(r"(CONFIG_[A-Za-z0-9_]+)=(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2).strip().strip('"')
    return values


def check_config(path: Path, label: str) -> Result:
    """Verify the required-enabled / forbidden-enabled invariants of one config."""
    result = Result(f"Kconfig invariants ({label})")
    if not path.is_file():
        result.fail(f"config not found: {path}")
        return result

    values = read_config(path)
    if not values:
        result.fail(f"config is empty or unparsable: {path}")
        return result

    for option in REQUIRED_CONFIG:
        value = values.get(option)
        if value != "y":
            shown = "absent" if value is None else f"={value}"
            result.fail(f"{option} must be =y but is {shown}")

    for option in FORBIDDEN_CONFIG:
        value = values.get(option)
        if value in ("y", "m"):
            result.fail(f"{option}={value} must not be enabled")

    if result.ok:
        result.note(
            f"{len(REQUIRED_CONFIG)} required option(s) =y, "
            f"{len(FORBIDDEN_CONFIG)} forbidden option(s) off"
        )
    return result


# --- source-level patch checks --------------------------------------------


def function_body(text: str, signature: str) -> str | None:
    """Return the body of the C function starting at ``signature``."""
    start = text.find(signature)
    if start < 0:
        return None
    end = text.find("\n}\n", start)
    if end < 0:
        return text[start:]
    return text[start : end + 3]


def check_module_skip(root: Path) -> Result:
    """kernel/module/main.c must still refuse to run MKP and re-insmod zram."""
    result = Result("Rodin module skip (kernel/module/main.c)")
    path = root / "kernel/module/main.c"
    text = read_text(path)
    if text is None:
        result.fail(f"cannot read {path}")
        return result

    body = function_body(text, "rodin_skip_module_reason(")
    if body is None:
        result.fail("rodin_skip_module_reason() is gone - MKP would run and kill the kernel")
        return result

    for module in ("mkp", "zram", "zsmalloc"):
        if f'"{module}"' not in body:
            result.fail(f"{module!r} skip rule missing from rodin_skip_module_reason()")
    if MKP_STRING not in body:
        result.fail(f"MKP skip reason text missing: {MKP_STRING!r}")
    # The helper must also be *called*, otherwise it is dead code.
    if text.count("rodin_skip_module_reason(") < 2:
        result.fail("rodin_skip_module_reason() is defined but never called")

    if result.ok:
        result.note("mkp / zram / zsmalloc load-time skip still wired into early_mod_check()")
    return result


def check_susfs_type_value(root: Path) -> Result:
    """fs/susfs.c must keep the u32 type_value member in the SUS_TYPE_HLIST."""
    result = Result("SUSFS SUS_TYPE_HLIST type_value (fs/susfs.c)")
    path = root / "fs/susfs.c"
    text = read_text(path)
    if text is None:
        result.fail(f"cannot read {path}")
        return result

    match = re.search(r"struct\s+st_susfs_sus_type_hlist\s*\{(.*?)\n\};", text, re.S)
    if match is None:
        result.fail("struct st_susfs_sus_type_hlist not found - SUSFS v2.4.0 set is missing")
        return result

    if re.search(r"\bu32\s+type_value\s*;", match.group(1)) is None:
        result.fail("struct st_susfs_sus_type_hlist has no `u32 type_value;` member")
    if "hash_for_each_possible_safe" not in text or "type_value" not in text:
        result.fail("sus_type hlist helpers (type_value hashing) are gone")

    if result.ok:
        result.note("u32 type_value present; ADD/AVD lookups keyed by it")
    return result


def check_no_preinit(root: Path) -> Result:
    """-DKSU_NO_PREINIT must be forced in both places that build BakaSU/exec."""
    result = Result("BakaSU preinit disabled (-DKSU_NO_PREINIT)")
    targets = (PREINIT_MK, "fs/Makefile")
    for rel in targets:
        text = read_text(root / rel)
        if text is None:
            result.fail(f"cannot read {rel}")
            continue
        if "-DKSU_NO_PREINIT" not in text:
            result.fail(f"-DKSU_NO_PREINIT missing from {rel}")
        elif rel == PREINIT_MK:
            # Upstream keeps a `preinit_runner.mk` include alive; if it comes
            # back the runner is linked in and hijacks PID 1 -> bootloop.
            if "preinit_runner.mk" in text:
                result.fail(
                    "preinit_runner.mk is included again in "
                    f"{rel} - preinit runner would replace PID 1"
                )

    if result.ok:
        result.note("macro forced in " + " + ".join(targets) + "; runner not linked")
    return result


# --- repo / helper-script checks ------------------------------------------


def check_readme_parity(root: Path) -> Result:
    """README.md and README.zh-CN.md must stay byte-identical."""
    result = Result("README.md == README.zh-CN.md")
    first, second = root / "README.md", root / "README.zh-CN.md"
    try:
        a = first.read_bytes()
        b = second.read_bytes()
    except OSError as exc:
        result.fail(f"cannot read README pair: {exc}")
        return result

    if a != b:
        result.fail(
            f"README.md ({len(a)} bytes) and README.zh-CN.md ({len(b)} bytes) differ"
        )
    else:
        result.note(f"both are {len(a)} bytes")
    return result


def run_helper(result: Result, root: Path, argv: list[str]) -> None:
    """Run a helper script from the repo root and fold its result into result."""
    proc = subprocess.run(
        argv, cwd=str(root), capture_output=True, text=True, check=False
    )
    output = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        tail = "\n".join(output.splitlines()[-12:])
        result.fail(f"{' '.join(Path(a).name for a in argv)} exited {proc.returncode}")
        for line in tail.splitlines():
            result.note(f"  {line}")
    else:
        result.note("exited 0")


def check_compat(root: Path) -> Result:
    result = Result("ksu_susfs_compat.py interface contract")
    script = root / ".github/scripts/ksu_susfs_compat.py"
    if not script.is_file():
        result.fail(f"missing {script}")
        return result
    run_helper(result, root, [sys.executable, str(script), "--root", str(root)])
    return result


def check_workflows(root: Path) -> Result:
    result = Result("check-workflows.py YAML parse")
    script = root / "scripts/check-workflows.py"
    if not script.is_file():
        result.fail(f"missing {script}")
        return result
    run_helper(result, root, [sys.executable, str(script)])
    return result


def check_nomount_wiring(root: Path) -> Result:
    """fs/nomount/ must be vendored and reachable from fs/Makefile + fs/Kconfig."""
    result = Result("NoMount subsystem vendored and wired (fs/nomount)")

    for rel in ("fs/nomount/nomount.c", "fs/nomount/nomount.h", "fs/nomount/Kconfig"):
        if not (root / rel).is_file():
            result.fail(f"missing {rel} - NoMount was not vendored")

    kconfig = read_text(root / "fs/nomount/Kconfig")
    if kconfig is None:
        result.fail("cannot read fs/nomount/Kconfig")
    else:
        if not re.search(r"^config\s+NOMOUNT$", kconfig, re.M):
            result.fail("fs/nomount/Kconfig defines no `config NOMOUNT`")
        if "select KEYS" not in kconfig:
            result.fail("fs/nomount/Kconfig lost `select KEYS` - key type cannot register")
        if re.search(r"^\s+default\s+y\s*$", kconfig, re.M):
            result.fail(
                "fs/nomount/Kconfig has `default y` again - "
                "gki_defconfig must be the only switch for CONFIG_NOMOUNT"
            )

    makefile = read_text(root / "fs/Makefile")
    if makefile is None:
        result.fail("cannot read fs/Makefile")
    elif not re.search(r"obj-\$\(CONFIG_NOMOUNT\)\s*\+=\s*nomount/", makefile):
        result.fail("fs/Makefile does not build nomount/ (obj-$(CONFIG_NOMOUNT))")

    fs_kconfig = read_text(root / "fs/Kconfig")
    if fs_kconfig is None:
        result.fail("cannot read fs/Kconfig")
    elif 'source "fs/nomount/Kconfig"' not in fs_kconfig:
        result.fail('fs/Kconfig does not source "fs/nomount/Kconfig" - option is invisible')

    if result.ok:
        result.note("fs/nomount/{nomount.c,nomount.h,Kconfig} present, Makefile + Kconfig wired")
    return result


def check_ksu_pin(root: Path) -> Result:
    """drivers/kernelsu/Kbuild must pin a literal version and an 8-hex commit."""
    result = Result("BakaSU version pin (drivers/kernelsu/Kbuild)")
    text = read_text(root / KSU_KBUILD)
    if text is None:
        result.fail(f"cannot read {KSU_KBUILD}")
        return result

    # Only the vendored (non-git) branch counts: `:= $(shell ...)` would query
    # the *kernel* repository and leak its history into the manager version.
    version = re.search(r"^KSU_LOCAL_VERSION\s*:=\s*([0-9]+)\s*$", text, re.MULTILINE)
    if version is None:
        result.fail(
            "no pinned numeric `KSU_LOCAL_VERSION := <n>` - a $(shell git ...) "
            "value would report the kernel tree's history instead of BakaSU's"
        )
    commit = re.search(r"^KSU_COMMIT_SHA\s*:=\s*([0-9a-f]{8})\s*$", text, re.MULTILINE)
    if commit is None:
        result.fail(
            "no pinned 8-hex `KSU_COMMIT_SHA := <sha8>` - build-kernel resolves "
            "the matching manager APKs from this value"
        )

    # Also reject unconditional git-query reassignments after `KSU_VERSION :=`
    # (upstream BakaSU introduced a duplicate block outside LOCAL_GIT_EXISTS).
    after_ver = text.split("KSU_VERSION :=", 1)
    if len(after_ver) == 2 and re.search(
        r"^KSU_(?:TAG_NAME|COMMIT_SHA|BRANCH_NAME)\s*:=\s*\$\(shell\b",
        after_ver[1],
        re.MULTILINE,
    ):
        result.fail(
            "unconditional $(shell ...) reassignment of KSU_TAG_NAME / "
            "KSU_COMMIT_SHA / KSU_BRANCH_NAME after KSU_VERSION overrides "
            "the pinned vendored values"
        )

    if result.ok:
        result.note(
            f"KSU_LOCAL_VERSION={version.group(1)} (manager version "
            f"{30000 + int(version.group(1)) + 700}), KSU_COMMIT_SHA={commit.group(1)}"
        )
    return result


def check_droidspaces_kabi(root: Path) -> Result:
    """include/linux/sched.h must keep sysvsem/sysvshm in kABI slots 6..8."""
    result = Result("Droidspaces task_struct SYSVIPC kABI (include/linux/sched.h)")
    path = root / "include/linux/sched.h"
    text = read_text(path)
    if text is None:
        result.fail(f"cannot read {path}")
        return result

    if "ANDROID_KABI_USE(6, struct sysv_sem sysvsem);" not in text:
        result.fail("sysvsem is not placed in ANDROID_KABI_USE(6, ...)")
    if (
        "_ANDROID_KABI_REPLACE(ANDROID_KABI_RESERVE(7); ANDROID_KABI_RESERVE(8), struct sysv_shm sysvshm);"
        not in text
    ):
        result.fail("sysvshm is not placed in ANDROID_KABI_RESERVE(7..8)")
    if re.search(r"^\s*struct\s+sysv_(?:sem|shm)\s+sysv(?:sem|shm)\s*;", text, re.MULTILINE):
        result.fail(
            "active sysvsem/sysvshm field found outside ANDROID_KABI slots - "
            "this shifts task_struct layout and breaks the frozen GKI ABI"
        )

    if result.ok:
        result.note("sysvsem in kABI 6, sysvshm in kABI 7..8 (task_struct ABI preserved)")
    return result


def check_susfs_upstream_sha(root: Path) -> Result:
    """fs/.susfs-upstream-sha must pin the vendored susfs4ksu commit."""
    result = Result(f"SuSFS upstream marker ({SUSFS_SHA_FILE})")
    text = read_text(root / SUSFS_SHA_FILE)
    if text is None:
        result.fail(
            f"cannot read {SUSFS_SHA_FILE} - sync-susfs needs it to know which "
            "upstream commit is vendored"
        )
        return result

    value = text.strip()
    if not SHA40_RE.match(value):
        result.fail(
            f"expected one 40-char lowercase hex commit sha, got {value!r}"
        )
    else:
        result.note(f"susfs4ksu@gki-android15-6.6 @ {value}")
    return result


def check_nomount_meta(root: Path) -> Result:
    """fs/nomount/.upstream-meta must be complete and match the vendored header."""
    result = Result(f"NoMount upstream metadata ({NOMOUNT_META_FILE})")
    text = read_text(root / NOMOUNT_META_FILE)
    if text is None:
        result.fail(
            f"cannot read {NOMOUNT_META_FILE} - build-kernel needs it to bundle "
            "the matching metamodule zip"
        )
        return result

    meta: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            result.fail(f"line is not KEY=VALUE: {line!r}")
            continue
        meta[key.strip()] = value.strip()

    required = (
        "NOMOUNT_REPO",
        "NOMOUNT_TAG",
        "NOMOUNT_SHA",
        "NOMOUNT_BASE_VERSION",
    )
    for key in required:
        if not meta.get(key):
            result.fail(f"{key} is missing or empty")

    repo = meta.get("NOMOUNT_REPO")
    if repo and not REPO_SLUG_RE.match(repo):
        result.fail(f"NOMOUNT_REPO must be an owner/name slug, got {repo!r}")
    tag = meta.get("NOMOUNT_TAG")
    if tag and not TAG_RE.match(tag):
        result.fail(f"NOMOUNT_TAG must look like v1.2.3, got {tag!r}")
    sha = meta.get("NOMOUNT_SHA")
    if sha and not SHA40_RE.match(sha):
        result.fail(f"NOMOUNT_SHA must be a 40-char lowercase hex sha, got {sha!r}")

    base = meta.get("NOMOUNT_BASE_VERSION")
    header = read_text(root / NOMOUNT_HEADER)
    if header is None:
        result.fail(f"cannot read {NOMOUNT_HEADER}")
    else:
        define = NOMOUNT_BASE_DEFINE_RE.search(header)
        if define is None:
            result.fail(f"{NOMOUNT_HEADER} has no `#define NOMOUNT_BASE_VERSION \"...\"`")
        elif base and define.group(1) != base:
            result.fail(
                f"NOMOUNT_BASE_VERSION={base} in {NOMOUNT_META_FILE} but "
                f"{NOMOUNT_HEADER} defines {define.group(1)!r} - the bundled "
                "metamodule would speak a different protocol than the driver"
            )
        elif base:
            result.note(
                f"{repo} {tag} @ {sha} (driver version {base} matches the header)"
            )
    return result


def pre_build_checks(root: Path) -> list[Result]:
    return [
        check_module_skip(root),
        check_susfs_type_value(root),
        check_no_preinit(root),
        check_droidspaces_kabi(root),
        check_config(root / "arch/arm64/configs/gki_defconfig", "gki_defconfig"),
        check_nomount_wiring(root),
        check_susfs_upstream_sha(root),
        check_nomount_meta(root),
        check_ksu_pin(root),
        check_readme_parity(root),
        check_compat(root),
        check_workflows(root),
    ]


# --- post-build checks -----------------------------------------------------


def check_magic(result: Result, path: Path, offset: int, expected: bytes) -> None:
    if not path.is_file():
        result.fail(f"missing image: {path}")
        return
    try:
        with path.open("rb") as handle:
            handle.seek(offset)
            actual = handle.read(len(expected))
    except OSError as exc:
        result.fail(f"cannot read {path}: {exc}")
        return
    if actual != expected:
        result.fail(
            f"{path.name}: magic at 0x{offset:02x} is "
            f"{actual.hex(' ') or '<empty>'}, expected {expected.hex(' ')}"
        )
    else:
        result.note(f"{path.name} @ 0x{offset:02x} = {expected.hex(' ')}")


def check_image_magic(build_dir: Path) -> Result:
    result = Result("boot image magic (Image = ARMd, Image.lz4 = 02214c18)")
    offset, expected = IMAGE_ARM64_MAGIC
    check_magic(result, build_dir / "arch/arm64/boot/Image", offset, expected)
    offset, expected = IMAGE_LZ4_MAGIC
    check_magic(result, build_dir / "arch/arm64/boot/Image.lz4", offset, expected)
    return result


def file_contains(path: Path, needle: bytes, chunk_size: int = 8 << 20) -> bool:
    """Stream-search a (possibly hundreds of MB) binary for a needle."""
    overlap = len(needle) - 1
    tail = b""
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                return False
            window = tail + chunk
            if needle in window:
                return True
            tail = window[-overlap:] if overlap else b""


def check_vmlinux_strings(build_dir: Path) -> Result:
    """The Rodin skip strings must be linked into vmlinux, not just in the source."""
    result = Result("vmlinux contains Rodin module-skip strings")
    vmlinux = build_dir / "vmlinux"
    if not vmlinux.is_file():
        result.fail(f"missing vmlinux: {vmlinux}")
        return result
    for needle in (MKP_STRING, SKIP_LOAD_STRING):
        if file_contains(vmlinux, needle.encode()):
            result.note(f"found {needle!r}")
        else:
            result.fail(f"{needle!r} not linked into vmlinux - patch was not compiled in")
    return result


def check_vmlinux_nomount(build_dir: Path) -> Result:
    """The NoMount subsystem itself must be linked into vmlinux."""
    result = Result("vmlinux contains the NoMount subsystem")
    vmlinux = build_dir / "vmlinux"
    if not vmlinux.is_file():
        result.fail(f"missing vmlinux: {vmlinux}")
        return result
    for needle in NOMOUNT_STRINGS:
        if file_contains(vmlinux, needle.encode()):
            result.note(f"found {needle!r}")
        else:
            result.fail(
                f"{needle!r} not linked into vmlinux - "
                "CONFIG_NOMOUNT did not take effect"
            )
    return result


def check_abi(root: Path, build_dir: Path) -> Result:
    """Run the frozen-GKI-ABI guard against the freshly built vmlinux."""
    result = Result("frozen GKI ABI (scripts/abi-guard.py --use-stg)")
    script = root / "scripts/abi-guard.py"
    vmlinux = build_dir / "vmlinux"
    if not script.is_file():
        result.fail(f"missing {script}")
        return result
    if not vmlinux.is_file():
        result.fail(f"missing vmlinux: {vmlinux}")
        return result

    # abi-guard.py allows three lib/zstd structs to differ from the .stg
    # snapshot because this tree carries a newer lib/zstd. That is only safe
    # while zstd is built-in: vendor modules cannot reference =y code layouts.
    zstd = read_config(build_dir / ".config")
    for option in ZSTD_BUILTIN_CONFIG:
        value = zstd.get(option)
        if value == "m":
            result.fail(
                f"{option}=m - zstd becomes a module layout, "
                "so the lib/zstd ABI allowance no longer applies"
            )

    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--kernel",
            str(root),
            "--vmlinux",
            str(vmlinux),
            "--use-stg",
        ],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=False,
    )
    output = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        result.fail(f"abi-guard.py exited {proc.returncode}")
        for line in output.splitlines()[-20:]:
            result.note(f"  {line}")
        return result

    matched = re.search(r"types matched\s*:\s*(\d+)", output)
    checked = re.search(r"types checked\s*:\s*(\d+)", output)
    result.note(
        "all frozen types keep their size"
        + (f" ({matched.group(1)}/{checked.group(1)})" if matched and checked else "")
    )
    return result


def post_build_checks(root: Path, build_dir: Path) -> list[Result]:
    return [
        check_config(build_dir / ".config", f"built .config in {build_dir.name}"),
        check_image_magic(build_dir),
        check_vmlinux_strings(build_dir),
        check_vmlinux_nomount(build_dir),
        check_abi(root, build_dir),
    ]


# --- reporting -------------------------------------------------------------


def report(title: str, results: list[Result], as_json: bool) -> bool:
    ok = all(result.ok for result in results)
    if as_json:
        print(
            json.dumps(
                {
                    "phase": title,
                    "ok": ok,
                    "checks": [
                        {"name": r.name, "ok": r.ok, "details": r.details}
                        for r in results
                    ],
                },
                indent=2,
            )
        )
        return ok

    print(f"== {title} ==")
    for result in results:
        print(f"[{'PASS' if result.ok else 'FAIL'}] {result.name}")
        for detail in result.details:
            print(f"       {detail}")
    print()
    if ok:
        print(f"{len(results)} check(s) passed.")
    else:
        failed = [r.name for r in results if not r.ok]
        print(f"{len(failed)} of {len(results)} check(s) FAILED:")
        for name in failed:
            print(f"  - {name}")
        print()
        print("Do not commit, push, build or publish a Release from this tree.")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--pre-build",
        action="store_true",
        help="verify the working tree before committing/pushing/building",
    )
    parser.add_argument(
        "--post-build",
        type=Path,
        metavar="BUILD_DIR",
        help="verify .config/Image/Image.lz4/vmlinux in an O= build directory",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="kernel tree root (default: parent of this script)",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    if not args.pre_build and args.post_build is None:
        parser.error("nothing to do: pass --pre-build and/or --post-build <dir>")

    root = args.root.resolve()
    if not (root / "Makefile").is_file():
        print(f"error: {root} does not look like a kernel tree", file=sys.stderr)
        return 2

    phases: list[tuple[str, list[Result]]] = []
    if args.pre_build:
        phases.append(("ci-guard pre-build", pre_build_checks(root)))
    if args.post_build is not None:
        build_dir = args.post_build
        if not build_dir.is_absolute():
            build_dir = (Path.cwd() / build_dir).resolve()
        if not build_dir.is_dir():
            print(f"error: build directory not found: {build_dir}", file=sys.stderr)
            return 2
        phases.append(
            (f"ci-guard post-build ({build_dir.name})", post_build_checks(root, build_dir))
        )

    ok = True
    for index, (title, results) in enumerate(phases):
        if index and not args.json:
            print()
        ok = report(title, results, args.json) and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
