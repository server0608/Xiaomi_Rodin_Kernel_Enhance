# Xiaomi Rodin Kernel Enhance

[![Kernel](https://img.shields.io/badge/Kernel-6.6.166_LTS-blue)](https://kernel.org)
[![Base](https://img.shields.io/badge/Base-MiCode%20bsp--rodin--v--oss-orange)](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss)
[![Root](https://img.shields.io/badge/Root-BakaSU_35354-green)](https://github.com/Baka-SU/BakaSU)
[![SuSFS](https://img.shields.io/badge/Hiding-SuSFS_v2.4.0-green)](https://gitlab.com/simonpunk/susfs4ksu)
[![NoMount](https://img.shields.io/badge/Metamodule-NoMount_v2.4.0-teal)](https://github.com/maxsteeel/nomount)
[![License](https://img.shields.io/badge/License-GPL--2.0-lightgrey)](LICENSES)

简体中文 | [English](README.en.md)

面向 **Xiaomi Rodin**（Redmi Turbo 4 / POCO X7 Pro，MT6897 / Dimensity 8400 Ultra）的增强 GKI 内核。基于小米开源的 [`bsp-rodin-v-oss`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss)（AOSP `android15-6.6`）持续跟进最新 **Linux 6.6 LTS**，并完整整合 **BakaSU**、**SuSFS v2.4.0** 与 **NoMount** 零挂载驱动。

> **致敬与来源**：本项目 Fork 并持续演进自原作者仓库 [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance)，由衷感谢原作者奠定的基础与问题定位工作。

---

## 核心特性

### Root、隐藏与零挂载
- **BakaSU 内置**：同步自 [`Baka-SU/BakaSU`（`main`）](https://github.com/Baka-SU/BakaSU/tree/main)，完整支持内核层 Root 与 `metamodule=true` 元模块生态，配合同提交官方 Manager 发布。
- **SuSFS v2.4.0 内置**：同步自官方 [`simonpunk/susfs4ksu`](https://gitlab.com/simonpunk/susfs4ksu)（`gki-android15-6.6`），已合入隔离进程（`uid >= 90000`）路径隐藏修复、`SUS_TYPE_HLIST` 上下文修复、`selinux_hide` 哈希优化与编译期符号隐藏；同时保留源自 [`omajili-manbu/susfs4ksu`](https://github.com/omajili-manbu/susfs4ksu/tree/gki-android15-6.6-mod) 的 SELinux 痕迹隐藏增强（`55` / `56` 补丁，联动 AVC 欺骗开关）。
- **NoMount 内置驱动（`CONFIG_NOMOUNT=y`）**：集成自 [`maxsteeel/nomount`](https://github.com/maxsteeel/nomount)，在内核 VFS 层做运行时路径重定向，**无需创建 `overlay` / `tmpfs` / bind 挂载点**，也无需额外加载 LKM，且不触碰任何冻结 GKI 结构体。配合 Release 中附带的 `NoMount` 元模块 zip 即可开箱即用。
- **Droidspaces 容器支持（GKI 兼容）**：按 [Droidspaces GKI 配置规范](https://github.com/ravindu644/Droidspaces-OSS/blob/main/Documentation/Kernel-Configuration.md) 启用 `SYSVIPC`、`POSIX_MQUEUE`、`PID/IPC/USER` namespace、`DEVTMPFS`、`TMPFS` ACL/xattr 与 IPv6 NAT / Macvlan / ipset / UFW / Fail2Ban 所需网络选项，并将 `task_struct` 中的 `sysvsem`/`sysvshm` 迁入 `ANDROID_KABI_RESERVE(6..8)` 槽位以保持冻结 ABI 零漂移（实测 `Droidspaces v7.6.0` 检查：`MUST HAVE 10/10`、`RECOMMENDED 11/11`、`OPTIONAL 13/15`；仅按规范保持关闭会破坏冻结 ABI 的 `CFS_BANDWIDTH` 与 `CGROUP_PIDS`）。

### 防格机
- **Baseband-guard (BBG) LSM**：来自 [vc-teahouse/Baseband-guard](https://github.com/vc-teahouse/Baseband-guard)，白名单已针对 `rodin` 适配，在内核层拦截对关键分区与设备节点的未授权写入。

### 性能与续航
调优遵循**性能与续航均衡**原则——所有收益来自更现代的内核算法、编译期优化与明确的问题修复，不做牺牲稳定性的激进魔改：
- **编译期优化**：针对 Cortex-A725 调优（Clang 19+），开启 **ThinLTO** 与 **AutoFDO**。
- **网络栈硬锁定**：默认启用 **BBRv3** 拥塞控制与 **FQ** 队列调度，并在内核层拦截用户态脚本覆写，开机即全局生效；同时补全 TCP/UDP/RAW 套接字诊断模块，优化回环与本地代理效率。
- **内存与存储优化**：
  - 内核层硬锁定 **MGLRU** 回收开关，防止系统 `init.rc` 误关；开启 **DAMON**（`DAMON_PADDR` / `DAMON_RECLAIM` / `DAMON_LRU_SORT`）动态区分冷热页，改善后台留存；
  - 升级 **ZSTD v1.5.7**，内置 **ZRAM** 全算法（默认 LZ4）；
  - **EROFS 高优先级多线程解压**（支持 LZMA / DEFLATE），加快冷启动；
  - 内置 **Kyber** 与 **BFQ** I/O 调度器，开启 `BLK_CGROUP_IOLATENCY` 与 `BLK_WBT_MQ` 保障前台读写响应，抑制后台刷盘卡顿。
- **低功耗与轻量化**：默认启用 **RCU Lazy** 合并延迟非紧急回调以降低息屏唤醒；剔除冗余页面调用栈追踪开销，降低调度延迟与背景功耗。

### 稳定性修复
- **彻底解决 `6.6.162+` 开相机整机死机**：装载期静默跳过原厂闭源 `mkp.ko`（MediaTek Kernel Patch Protection），`insmod` 返回成功以免阻塞首阶段加载器。该闭源模块内置原厂 fixmap 窗口常量，在 `6.6.162+` 布局变化后会污染 `swapper_pg_dir[259]`，导致 CamX 申请 `vmalloc` 时触发页表错误并被 GenieZone Hypervisor（`FAR 0xfedcba9876543210`）拉崩整机（同源分析见 [`omajili-manbu#17`](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance/issues/17)，完整排障记录见 [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md) §9.7）。
- 修复概率性开机卡死并维持 270+ 个原厂闭源 `.ko` 模块的二进制兼容。
- 精选并合入 **28 项**经过逐条审计与交叉复核的上游调度、内存 / 页缓存、ZRAM、`arm64` 与网络修复。

---

## 当前稳定基线

| 板块 | 当前版本 / 基线 | 说明 |
|---|---|---|
| **Linux 内核** | **6.6.166 LTS**（AOSP `android15-6.6-lts` @ `560b5a4e0cc5`） | 含 `mkp` / `zram` / `zsmalloc` 跳过、Droidspaces GKI 与 28 项上游 Backport |
| **Root 方案** | **BakaSU `v1.0.0`**（`177b0144` / Version Code `35354` / UAPI 6） | 请搭配同一 Release 中的官方 Manager |
| **隐藏框架** | **SuSFS `v2.4.0`**（`simonpunk/susfs4ksu` @ `d7351e7b`） | 含编译期 `symbol_hide`（564 项）与 SELinux 55/56 增强 |
| **零挂载元模块** | **NoMount `v2.4.0`**（`cd1cc931`，内置驱动协议 `v24`） | 零挂载点 VFS 重定向，无需 LKM |
| **ABI 门禁** | 冻结 `.stg`（3,329 类型）+ 本地基线（10,961 类型） | 每次构建强制比对，防止破坏原厂 `.ko` 结构体布局 |

---

## Release 三件套与刷入说明

每次 [Releases](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/releases) 发布都会自动打包并校验以下三个配套文件（均附 SHA-256）：

1. **`Rodin-<version>-AnyKernel3.zip`** — 内核刷机包（内含 LZ4 legacy 格式 `Image`），使用 BakaSU / Horizon Kernel Flasher / 第三方 Recovery 刷入后重启即可。
2. **`BakaSU_*_<ver>-arm64-v8a-release.apk`** — 与本次内核内置版本严格对齐的官方 BakaSU 管理器。
3. **`NoMount-<tag>-release-*.zip`** — 配套的 NoMount 零挂载元模块。在 BakaSU 管理器中直接刷入并重启即可；安装脚本会自动检测到内核已内置驱动并跳过 LKM。
   > *注：NoMount 为可选元模块——若你偏好 Hybrid Mount 或其它元模块，可随时直接替换；内核内置驱动在未下发规则时完全静默、零开销。*

---

## 自动化 CI/CD 与质量门禁

仓库采用**单总控串行流水线**（[`.github/workflows/nightly-pipeline.yml`](.github/workflows/nightly-pipeline.yml)，每日 `02:37` UTC+8 自动执行，也支持手动一键触发），杜绝多工作流并发重复编译与半成品发布：

```text
sync-lts ─▶ sync-bakasu ─▶ sync-susfs ─▶ sync-nomount ─▶ build-kernel（合并全部更新，仅编 1 次）
```

- **四板块独立安全推进**：
  - `sync-android15-6.6-lts` / `sync-resukisu`（BakaSU）/ `sync-nomount` 在冲突、协议版本越界或门禁失败时立即中止、不推主分支，并自动创建 GitHub Issue 告警；
  - `sync-susfs` 仅在纯 `susfs.c` / 头文件更新时自动推进，一旦检测到上游核心 `.patch` 变动，立即停止自动覆写并开 Issue 等待人工审计。
- **前后置硬门禁（`scripts/ci-guard.py` + `scripts/abi-guard.py`）**：
  - **编译前**：校验 `mkp`/`zram`/`zsmalloc` 跳过逻辑、`SUS_TYPE_HLIST`、`-DKSU_NO_PREINIT`、`NoMount` 协议版本一致、`gki_defconfig` 必选/禁用配置红线与工作流契约；
  - **编译后**：校验实际 `.config`、`Image` / `Image.lz4` 双魔数、`vmlinux` 关键符号以及 **GKI 冻结 ABI（`--use-stg`）**；任一项未通过直接阻断 Release 并自动告警。
- **智能 Release 说明**：通过 `scripts/gen-release-notes.py` 结合真实提交记录生成自然易读的更新亮点（配置 AI Secret 时自动润色，未配置或接口异常时自动回退至分类变更日志），版本矩阵与 SHA-256 由脚本确定性生成。

---

## 已合入的上游 Backport

以下 **28 项**上游修复均按“单 patch 审计 → 最小改动 → ABI 校验 → 实机验证”流程逐条合入（完整审计与排除记录见 [docs/PATCH-AUDIT.md](docs/PATCH-AUDIT.md)；编译通过不等同于独立 A/B 测试）：

<details>
<summary>展开查看全部 28 项 Backport 列表</summary>

**调度（`sched/fair`）**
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

**调度 / 空闲**
- `sched: idle: Optimize the generic idle loop by removing needless memory barrier`

**调频**（本机实际调频器为 MTK `cpufreq_sugov_ext` 模块，此项不生效）
- `cpufreq/sched: Explicitly synchronize limits_changed flag handling`

**内存 / 页缓存 / ZRAM（`mm`）**
- `mm/migrate: report RCU-tasks quiescent states in migrate_pages_batch()`
- `mm/vmscan: flush deferred writable TLB entries before unlocking the folio`
- `mm/vmscan: skip increasing kswapd_failures when reclaim was boosted`
- `mm/mglru: stop try_to_inc_min_seq() if min_seq[type] has not increased`
- `mm/zsmalloc: drop pool->lock before freeing zspage in zs_free()`（适配自 `7ef28e8b81`）
- `mm: filemap: move lruvec accounting outside the xarray lock`
- `mm/filemap: reduce unnecessary xarray lookups when read cached pages`
- `mm/filemap: reduce unnecessary xarray lookups in filemap_get_folios_contig()`
- `mm: flush stale TLB entries before installing a CoW'ed folio`

**网络**
- `net/sched: fq: add overflow bounds to quantum and initial quantum`
- `tcp: reduce calls to tcp_schedule_loss_probe()`

**架构（`arm64`）**
- `arm64: lib: Assume a little-endian kernel in optimised string routines`

</details>

---

## 支持设备

| 设备 | 代号 | 系统 |
|---|---|---|
| Redmi Turbo 4 | `rodin` | HyperOS 3 / HyperOS 4（Android 16 / 17） |
| POCO X7 Pro | `rodin` | HyperOS 3 / HyperOS 4（Android 16 / 17） |

> **说明**：目前主要在 Redmi Turbo 4 实机验证；POCO X7 Pro 与其共用同一套 `rodin` 内核源码，理论上直接通用。如遇异常欢迎附 `dmesg` / `pstore` 日志提交 Issue。

## 分支说明

- [`bsp-rodin-v-oss-bp`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/bsp-rodin-v-oss-bp) — **主稳定分支**（`6.6.166` + `mkp` 跳过 + Droidspaces GKI + BakaSU `35354` + SuSFS `v2.4.0` + NoMount `v2.4.0` + 28 项上游 Backport + 自动化 CI/CD）
- [`exp/6.6.162-susfs24`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.162-susfs24) / [`exp/6.6.163-detect1`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.163-detect1) — 历史排查存档分支（记录 `6.6.162/163` 相机死机定位过程，根因已彻底修复，仅供追溯）

## 文档与反馈

- 本地编译指南：[BUILD-GUIDE.md](BUILD-GUIDE.md)
- 补丁审计与状态记录：[docs/PATCH-AUDIT.md](docs/PATCH-AUDIT.md) · [docs/PROJECT-STATE.md](docs/PROJECT-STATE.md)
- 预编译包下载：[Releases](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/releases)
- 问题反馈：请附带内核日志提交 [Issue](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/issues)

如果这个项目帮到了你，欢迎点个 Star 支持！

## 致谢

- [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance) — 原始仓库与 `mkp` 根因定位
- [MiCode/Xiaomi_Kernel_OpenSource](https://github.com/MiCode/Xiaomi_Kernel_OpenSource) — 小米官方 `bsp-rodin-v-oss` 内核源码
- [BakaSU](https://github.com/Baka-SU/BakaSU) / [ReSukiSU](https://github.com/ReSukiSU/ReSukiSU) / [SukiSU-Ultra](https://github.com/SukiSU-Ultra/SukiSU-Ultra) / [KernelSU](https://github.com/tiann/KernelSU) — Root 框架
- [SuSFS](https://gitlab.com/simonpunk/susfs4ksu) — 内核级 Root 隐藏
- [NoMount](https://github.com/maxsteeel/nomount) — 零挂载点 VFS 路径重定向元模块
- [Baseband-guard](https://github.com/vc-teahouse/Baseband-guard) — 基带与分区防格机保护
- [Linux-Patches](https://gitlab.com/xanmod/linux-patches) — BBRv3 补丁
- AOSP `android15-6.6-lts` / 上游 Linux 6.6 LTS

## 许可证

本仓库遵循 **GPL-2.0** 协议，与 Linux 内核及各上游源码保持一致，详见 [LICENSES](LICENSES)。
