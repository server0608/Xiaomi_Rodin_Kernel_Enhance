# Xiaomi Rodin Kernel Enhance

[![Kernel](https://img.shields.io/badge/Kernel-6.6.166_LTS-blue)](https://kernel.org)
[![Base](https://img.shields.io/badge/Base-MiCode%20bsp--rodin--v--oss-orange)](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss)
[![Root](https://img.shields.io/badge/Root-BakaSU_35354-green)](https://github.com/Baka-SU/BakaSU)
[![SuSFS](https://img.shields.io/badge/Hiding-SuSFS_v2.4.0-green)](https://gitlab.com/simonpunk/susfs4ksu)
[![NoMount](https://img.shields.io/badge/Metamodule-NoMount_v2.4.0-teal)](https://github.com/maxsteeel/nomount)
[![License](https://img.shields.io/badge/License-GPL--2.0-lightgrey)](LICENSES)

[简体中文](README.md) | English

An enhanced Android GKI kernel for **Xiaomi Rodin** (Redmi Turbo 4 / POCO X7 Pro, MT6897 / Dimensity 8400 Ultra). Built on top of Xiaomi's released [`bsp-rodin-v-oss`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss) source (AOSP `android15-6.6`), continuously tracking the latest **Linux 6.6 LTS** while integrating **BakaSU**, **SuSFS v2.4.0**, and the built-in **NoMount** zero-mount VFS driver.

> **Attribution:** Forked and evolved from [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance). Huge thanks to the original author for the groundwork and root-cause analysis.

---

## Highlights

### Root, Hiding & Zero-Mount
- **BakaSU built-in**: synced from [`Baka-SU/BakaSU` (`main`)](https://github.com/Baka-SU/BakaSU/tree/main) with full `metamodule=true` support, paired with the exact matching official manager APK in every Release.
- **SuSFS v2.4.0 built-in**: synced from upstream [`simonpunk/susfs4ksu`](https://gitlab.com/simonpunk/susfs4ksu) (`gki-android15-6.6`), including isolated-process (`uid >= 90000`) path-hiding fixes, upstream `SUS_TYPE_HLIST` context fixes, optimized `selinux_hide` hashing, and build-time symbol hiding — plus SELinux artifact-hiding enhancements (`55` / `56`, tied to the AVC spoof toggle) from [`omajili-manbu/susfs4ksu`](https://github.com/omajili-manbu/susfs4ksu/tree/gki-android15-6.6-mod).
- **NoMount driver built-in (`CONFIG_NOMOUNT=y`)**: vendored from [`maxsteeel/nomount`](https://github.com/maxsteeel/nomount). Redirects VFS paths at runtime **without creating `overlay`, `tmpfs`, or bind mounts**, needs no LKM, and modifies zero frozen GKI structs. Pair directly with the bundled `NoMount` metamodule zip from Releases.
- **Droidspaces container support (GKI-safe)**: enables `SYSVIPC`, `POSIX_MQUEUE`, `PID`/`IPC`/`USER` namespaces, `DEVTMPFS`, `TMPFS` ACL/xattr, and IPv6 NAT / Macvlan / ipset / UFW / Fail2Ban networking per the [Droidspaces GKI guide](https://github.com/ravindu644/Droidspaces-OSS/blob/main/Documentation/Kernel-Configuration.md), placing `sysvsem`/`sysvshm` into `task_struct` `ANDROID_KABI_RESERVE(6..8)` slots so the frozen GKI ABI stays intact (verified with `Droidspaces v7.6.0`: `MUST HAVE 10/10`, `RECOMMENDED 11/11`, `OPTIONAL 13/15`; `CFS_BANDWIDTH` and `CGROUP_PIDS` remain intentionally off as they break the frozen ABI).

### Brick Protection
- **Baseband-guard (BBG) LSM**: blocks unauthorized writes to critical partitions and device nodes at the kernel level ([vc-teahouse/Baseband-guard](https://github.com/vc-teahouse/Baseband-guard), allowlist tuned for `rodin`).

### Performance & Efficiency
Tuning aims for a **balanced blend of responsiveness and battery life** — gains come from modern kernel algorithms, compile-time optimizations, and targeted bug fixes rather than fragile aggressive tweaks:
- **Compiler optimizations**: Cortex-A725 tuning (Clang 19+), **ThinLTO**, and **AutoFDO**.
- **Hard-locked network stack**: **BBRv3** congestion control + **FQ** packet scheduler locked in-kernel against Android userspace overrides, plus full TCP/UDP/RAW socket diagnostics for smooth loopback and local proxy traffic.
- **Memory & storage tuning**:
  - **MGLRU** hard-locked in-kernel so `init.rc` scripts cannot disable it, complemented by **DAMON** (`DAMON_PADDR` / `DAMON_RECLAIM` / `DAMON_LRU_SORT`) for proactive hot/cold page management;
  - **ZSTD v1.5.7** and built-in **ZRAM** with the full compressor set (LZ4 default);
  - **EROFS high-priority multithreaded decompression** (LZMA / DEFLATE) for faster app cold starts;
  - Built-in **Kyber** and **BFQ** I/O schedulers with `BLK_CGROUP_IOLATENCY` and `BLK_WBT_MQ` to keep foreground I/O responsive under heavy background writes.
- **Standby efficiency**: **RCU Lazy** enabled by default to batch non-urgent callbacks and cut idle CPU wakeups; redundant page-owner debug overhead stripped.

### Stability Fixes
- **Fixed the `6.6.162+` Camera hard-freeze**: silently skips loading the stock closed-source `mkp.ko` (MediaTek Kernel Patch Protection) while returning success to `insmod` so vendor first-stage init proceeds normally. That blob embeds stock-kernel fixmap constants that desync on `6.6.162+`, corrupting `swapper_pg_dir[259]` and causing CamX's large `vmalloc` allocation to trigger a translation fault followed by a GenieZone EL1 dabt (`FAR 0xfedcba9876543210`). See upstream analysis in [`omajili-manbu#17`](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance/issues/17) and full notes in [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md) §9.7.
- Fixed probabilistic boot hangs while keeping binary compatibility with 270+ prebuilt vendor `.ko` modules.
- Includes **28** individually audited and cross-reviewed upstream backports across scheduling, memory/page-cache/ZRAM, `arm64`, and networking.

---

## Current Baseline

| Component | Current Version / Pin | Notes |
|---|---|---|
| **Linux Kernel** | **6.6.166 LTS** (AOSP `android15-6.6-lts` @ `560b5a4e0cc5`) | Includes `mkp`/`zram`/`zsmalloc` load-skip, Droidspaces GKI & 28 backports |
| **Root** | **BakaSU `v1.0.0`** (`177b0144` / Version Code `35354` / UAPI 6) | Use the matching manager APK from the same Release |
| **Hiding** | **SuSFS `v2.4.0`** (`simonpunk/susfs4ksu` @ `d7351e7b`) | Build-time `symbol_hide` (564 entries) + SELinux 55/56 enhancements |
| **Metamodule** | **NoMount `v2.4.0`** (`cd1cc931`, built-in driver protocol `v24`) | Zero-mount VFS redirection, no LKM needed |
| **ABI Guard** | Frozen `.stg` (3,329 types) + local baseline (10,961 types) | Enforced on every build to protect vendor `.ko` layout compatibility |

---

## Release Bundle & Usage

Each [Release](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/releases) ships a verified 3-asset bundle with SHA-256 checksums:

1. **`Rodin-<version>-AnyKernel3.zip`** — flashable kernel package (containing LZ4-legacy `Image`). Flash via BakaSU, Horizon Kernel Flasher, or custom recovery and reboot.
2. **`BakaSU_*_<ver>-arm64-v8a-release.apk`** — official BakaSU manager matching the exact kernel build.
3. **`NoMount-<tag>-release-*.zip`** — companion NoMount metamodule. Install in BakaSU Manager and reboot; its installer automatically detects the built-in kernel driver and skips LKM loading.
   > *Note: NoMount is optional — if you prefer Hybrid Mount or another metamodule, you can swap freely; the built-in driver stays completely idle with zero overhead when no rules are loaded.*

---

## Automated CI/CD & Quality Gates

Updates run through a **single sequential orchestrator** ([`.github/workflows/nightly-pipeline.yml`](.github/workflows/nightly-pipeline.yml), daily at `02:37` UTC+8 or via manual dispatch), preventing duplicate builds and half-updated Releases:

```text
sync-lts ─▶ sync-bakasu ─▶ sync-susfs ─▶ sync-nomount ─▶ build-kernel (single build at the end)
```

- **Guarded per-component syncing**:
  - `sync-android15-6.6-lts`, `sync-resukisu` (BakaSU), and `sync-nomount` abort cleanly without pushing and open a GitHub Issue on any merge conflict, protocol mismatch, or guard failure;
  - `sync-susfs` auto-advances only when changes stay within `susfs.c`/headers; if any upstream core `.patch` changes, it refuses to overwrite core hooks and opens an Issue for manual review.
- **Pre-build & post-build hard gates (`scripts/ci-guard.py` + `scripts/abi-guard.py`)**:
  - **Pre-build**: checks `mkp`/`zram`/`zsmalloc` skip logic, `SUS_TYPE_HLIST`, `-DKSU_NO_PREINIT`, NoMount protocol parity, `gki_defconfig` required/forbidden flags, and workflow contracts;
  - **Post-build**: verifies generated `.config`, `Image` / `Image.lz4` magics, `vmlinux` symbols, and the **frozen GKI ABI (`--use-stg`)**; any violation blocks Release publication and alerts via Issue.
- **Smart Release notes**: `scripts/gen-release-notes.py` summarizes real commits since the previous release (optionally AI-polished when API secrets are configured, with automatic fallback to categorized changelogs), while component tables and SHA-256 checksums are always generated deterministically.

---

## Included Upstream Backports

All **28** candidates below were individually audited, minimized, ABI-checked, and hardware-tested (full audit & exclusion log in [docs/PATCH-AUDIT.md](docs/PATCH-AUDIT.md); a green build is never treated as an independent A/B benchmark):

<details>
<summary>Expand all 28 included backports</summary>

**Scheduling (`sched/fair`)**
- `sched/fair: Fix cpu_util runnable_avg arithmetic`
- `sched/fair: Allow decaying util_est when util_avg > CPU capa`
- `sched/fair: Fix overflow in update_tg_cfs_runnable()`
- `sched/fair: Fix initial util_avg calculation`
- `sched/fair: Don't trigger active lb if src_rq->curr is not on_rq`
- `sched/fair: Check CPU capacity before comparing group types during load balance`
- `sched/fair: Don't double balance_interval for migrate_misfit`
- `sched/fair: Do strict inequality check for busiest misfit task group`
- `sched/fair: Filter false overloaded_group case for EAS`
- `sched/fair: Only update stats for allowed CPUs when looking for dst group`
- `sched/fair: optimize the PLACE_LAG when se->vlag is zero`
- `sched/fair: Update overutilized detection`
- `sched/balance: Skip unnecessary updates to idle load balancer's flags`
- `sched/fair: Expand SIS_UTIL scan depth for small LLC system`

**Scheduling / idle**
- `sched: idle: Optimize the generic idle loop by removing needless memory barrier`

**Frequency scaling** (inert on this device: MTK's `cpufreq_sugov_ext` module is the active governor)
- `cpufreq/sched: Explicitly synchronize limits_changed flag handling`

**Memory / Page Cache / ZRAM (`mm`)**
- `mm/migrate: report RCU-tasks quiescent states in migrate_pages_batch()`
- `mm/vmscan: flush deferred writable TLB entries before unlocking the folio`
- `mm/vmscan: skip increasing kswapd_failures when reclaim was boosted`
- `mm/mglru: stop try_to_inc_min_seq() if min_seq[type] has not increased`
- `mm/zsmalloc: drop pool->lock before freeing zspage in zs_free()` (adapted from `7ef28e8b81`)
- `mm: filemap: move lruvec accounting outside the xarray lock`
- `mm/filemap: reduce unnecessary xarray lookups when read cached pages`
- `mm/filemap: reduce unnecessary xarray lookups in filemap_get_folios_contig()`
- `mm: flush stale TLB entries before installing a CoW'ed folio`

**Networking**
- `net/sched: fq: add overflow bounds to quantum and initial quantum`
- `tcp: reduce calls to tcp_schedule_loss_probe()`

**Architecture (`arm64`)**
- `arm64: lib: Assume a little-endian kernel in optimised string routines`

</details>

---

## Supported Devices

| Device | Codename | OS |
|---|---|---|
| Redmi Turbo 4 | `rodin` | HyperOS 3 / HyperOS 4 (Android 16 / 17) |
| POCO X7 Pro | `rodin` | HyperOS 3 / HyperOS 4 (Android 16 / 17) |

> **Note:** Primarily tested on Redmi Turbo 4; POCO X7 Pro shares the exact same `rodin` kernel source and should work out of the box. If you hit any issue, please open an issue with `dmesg` / `pstore` logs attached.

## Branches

- [`bsp-rodin-v-oss-bp`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/bsp-rodin-v-oss-bp) — **main stable branch** (`6.6.166` + `mkp` skip + Droidspaces GKI + BakaSU `35354` + SuSFS `v2.4.0` + NoMount `v2.4.0` + 28 upstream backports + automated CI/CD)
- [`exp/6.6.162-susfs24`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.162-susfs24) / [`exp/6.6.163-detect1`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.163-detect1) — archived diagnostic branches preserving the `6.6.162/163` camera-freeze investigation (fixed on main; kept for reference)

## Documentation & Support

- Local build guide: [BUILD-GUIDE.md](BUILD-GUIDE.md)
- Patch audit & project state: [docs/PATCH-AUDIT.md](docs/PATCH-AUDIT.md) · [docs/PROJECT-STATE.md](docs/PROJECT-STATE.md)
- Prebuilt packages: [Releases](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/releases)
- Bug reports: open an [Issue](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/issues) with kernel logs attached

If this project helps you, a Star is always appreciated!

## Acknowledgements

- [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance) — original repository and `mkp` root-cause analysis
- [MiCode/Xiaomi_Kernel_OpenSource](https://github.com/MiCode/Xiaomi_Kernel_OpenSource) — official Xiaomi `bsp-rodin-v-oss` kernel source
- [BakaSU](https://github.com/Baka-SU/BakaSU) / [ReSukiSU](https://github.com/ReSukiSU/ReSukiSU) / [SukiSU-Ultra](https://github.com/SukiSU-Ultra/SukiSU-Ultra) / [KernelSU](https://github.com/tiann/KernelSU) — root solutions
- [SuSFS](https://gitlab.com/simonpunk/susfs4ksu) — in-kernel root hiding
- [NoMount](https://github.com/maxsteeel/nomount) — zero-mount VFS path redirection metamodule
- [Baseband-guard](https://github.com/vc-teahouse/Baseband-guard) — baseband & partition brick protection
- [Linux-Patches](https://gitlab.com/xanmod/linux-patches) — BBRv3 patches
- AOSP `android15-6.6-lts` / upstream Linux 6.6 LTS

## License

This repository is licensed under **GPL-2.0**, matching the Linux kernel and its upstream sources. See [LICENSES](LICENSES) for details.
