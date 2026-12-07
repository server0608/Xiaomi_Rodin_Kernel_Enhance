# Xiaomi Rodin Kernel Enhance

[![Kernel](https://img.shields.io/badge/kernel-6.6.163_LTS-blue)](https://kernel.org)
[![Base](https://img.shields.io/badge/base-MiCode%20bsp--rodin--v--oss-orange)](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss)
[![Root](https://img.shields.io/badge/Root-BakaSU-green)](https://github.com/Baka-SU/BakaSU)
[![SuSFS](https://img.shields.io/badge/Hiding-SuSFS-green)](https://gitlab.com/simonpunk/susfs4ksu)
[![License](https://img.shields.io/badge/license-GPL--2.0-lightgrey)](LICENSES)

简体中文 | [English](README.en.md)

基于小米已开源的 [`bsp-rodin-v-oss`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-rodin-v-oss) 内核源码（AOSP `android15-6.6` GKI / 联发科）构建的 rodin 设备增强内核，并持续跟进最新 **6.6 LTS**。

> **说明：** 本项目 Fork 并修改自原作者仓库 [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance)，感谢原作者的前期工作！

## 特性

### Root 与隐藏
- 内置 **BakaSU**（原 ReSukiSU），集成自 [`Baka-SU/BakaSU`（`main`）](https://github.com/Baka-SU/BakaSU/tree/main)
- 内置 **SuSFS v2.4.0**，集成自**官方** [`simonpunk/susfs4ksu`](https://gitlab.com/simonpunk/susfs4ksu)（`f98f082`）；本仓库额外的 SELinux 隐藏增强补丁（`55_selinux_hook_hide_susfs_artifacts`、`56_selinuxfs_hide_sensitive_av`）取自 [`omajili-manbu/susfs4ksu`（`gki-android15-6.6-mod`）](https://github.com/omajili-manbu/susfs4ksu/tree/gki-android15-6.6-mod)
- 具备对应用隐藏可疑 SELinux 上下文/规则的能力，绑定在 SuSFS AVC 日志欺骗开关

### 防格机
- **Baseband-guard (BBG)** LSM：在内核层拦截对关键分区/设备节点的未授权写入（来自 [vc-teahouse/Baseband-guard](https://github.com/vc-teahouse/Baseband-guard)，白名单已针对 rodin 调整）

### 性能
- 针对 Cortex-A725 的编译优化（clang 19+）
- **ThinLTO** 链接优化
- **AutoFDO** 基于实际运行场景的链接优化（clang 17+）
- **BBRv3** 作为默认 TCP 拥塞控制，**fq** 作为配套网络队列调度
- **ZSTD** 升级至 v1.5.7
- ZRAM 内建，压缩算法补全，默认 LZ4
- **I/O 调度器补齐**：内建 **Kyber**（UFS 闪存低延迟自适应）与 **BFQ**（带 cgroups 分层调度），大幅抑制后台大读写时前台游戏的掉帧卡顿
- **网络套接字路径优化**：完整内建 TCP/UDP/RAW 套接字诊断模块，提升网络回环与本地代理流转效率
- **RCU Lazy 默认激活**：合并并延迟非紧急的 RCU 回调，减少 CPU 从低功耗睡眠态唤醒的次数，显著延长日常待机与息屏续航
- **EROFS 高优先级多线程解压**：默认启用 per-CPU 高调度优先级解压工作线程，支持 LZMA/DEFLATE，显著加快系统与应用冷启动速度
- **剥离冗余内核调试死重**：剔除冗余的页面分配调用栈追踪开销，降低系统调度延迟与背景功耗
- **前台 I/O 延迟保护与写回节流**：启用 `BLK_CGROUP_IOLATENCY` 与 `BLK_WBT_MQ`，优先保障前台游戏与交互的闪存读写响应，防止后台下载刷盘导致掉帧
- **DAMON 物理内存监控与热度排序**：启用 `DAMON_PADDR`、`DAMON_RECLAIM` 与 `DAMON_LRU_SORT`，动态监控访问热度，保护活跃热页并分流冷页，提升后台保活与内存吞吐

### 稳定性修复
- 修复概率性开机卡死，恢复 vendor 模块兼容
- **修复 `6.6.162+` 开相机整机卡死**：装载期跳过厂商 `mkp.ko`（MediaTek Kernel Patch Protection），根因与实证见下方「当前稳定状态与最近更新」
- 在小米官方内核基础上反向移植上游修复

调优理念是**性能与续航兼顾**——所有提升均来自编译时优化、更新的内核、更新的算法，以及对小米官方内核的 bug 修复，没有偏向任何一方的激进调整。

## 当前稳定状态与最近更新

- **内核版本**：Linux 6.6.163 (Android 15 GKI)
- **目标平台**：Xiaomi Rodin / MT6897 (Dimensity 8400 Ultra)
- **源码基线**：AOSP `android15-6.6-lts` @ `75935bb82f02`（Linux 6.6.163，本地合并提交 `352dea56ca96`）
- **Root 组件**：BakaSU `ed3c9830`，Version Code **35306**，UAPI **6**，搭配 SuSFS **`v2.4.0`**（含 `SUS_TYPE_HLIST` 修复）；请使用同提交官方管理器。
- **相机死机已修复（2026-12-07）**：`6.6.162` 起「启动相机 20–40 秒后整机卡死并被 MTK 看门狗复位」的根因最终落在**厂商 `mkp.ko`（MediaTek Kernel Patch Protection）**。这个闭源 blob 内嵌的是原厂内核的 fixmap 窗口常量，`6.6.162+` 上与本树不再匹配，于是把 `swapper_pg_dir[259]` 写成物理地址字段为 2^39 的描述符；首个大 vmalloc 使用者 CamX 随即在 `ffffffffc0000000` 触发 level-0 转换错误，安全侧以 `FAR 0xfedcba9876543210` 的 dabt 复位整机。修复见提交 `90a99d59242f`：`kernel/module/main.c` 在装载期跳过 `mkp`（`insmod` 仍返回成功，原厂首阶段装载脚本不受影响）。上游同源分析见 [`omajili-manbu/Xiaomi_Rodin_Kernel_Enhance#17`](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance/issues/17)。已实机验证：跳过 `mkp` 后相机正常，`6.6.163` 正常开机；历史定位过程见 [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md) §9.7。
- **网络栈优化**：内核层硬锁定 **BBRv3** 拥塞控制与 **FQ** 队列调度，拦截 Android userspace 脚本覆写，全系统开机自启生效
- **内存回收保护**：内核层硬锁定 **MGLRU** 核心开关，避免系统 `init.rc` 误关导致空闲内存持续流失
- **ABI 保护机制**：`scripts/abi-guard.py` 在每次构建后比对 10813 个冻结 ABI 类型的大小，任何结构体布局变化立即拦截。闭源厂商模块按固定布局编译，内核又不会拒绝 CRC 不匹配的模块，所以这项检查是刷机前的必需步骤。

### 已合入的上游 Backport

以下 17 个 backport 已合入。验证范围以各次构建与实机测试记录为准，
不将编译通过等同于独立 A/B 验证。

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

**调度 / 空闲**
- `sched: idle: Optimize the generic idle loop by removing needless memory barrier`

**调频**（本机不生效：实际调频器为 MTK 的 `cpufreq_sugov_ext` 模块）
- `cpufreq/sched: Explicitly synchronize limits_changed flag handling`

**内存**
- `mm/migrate: report RCU-tasks quiescent states in migrate_pages_batch()`

**网络**
- `net/sched: fq: add overflow bounds to quantum and initial quantum`

后续补丁将继续严格遵循“单 patch 审计 → 最小修改 → 本地构建 → ABI 校验 →
实机测试”流程逐个推进。

## 支持设备

| 设备 | 代号 | 系统 |
|---|---|---|
| Redmi Turbo 4 | rodin | HyperOS 3（Android 16） |
| POCO X7 Pro | rodin | HyperOS 3（Android 16） |

> **说明：** 未在 POCO 实机上测试过，但大概率可用——小米在 POCO 与 Redmi 机型上使用同一套内核源码。遇到问题欢迎带日志开 issue，我会尝试修复。

## 分支

- [`bsp-rodin-v-oss-bp`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/bsp-rodin-v-oss-bp) — 主稳定分支（实机验证：**6.6.163 + `mkp` 装载跳过 + BakaSU `ed3c9830`（35306）+ SuSFS `v2.4.0`**）
- [`exp/6.6.162-susfs24`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.162-susfs24) — 隔离分支（保存 `6.6.162` 及死机定位过程的完整历史，仅供追溯；根因已修复并合入主分支）
- [`exp/6.6.163-detect1`](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/tree/exp/6.6.163-detect1) — 诊断分支（6.6.163 基线 + 仅锁死检测器，用于抓当时那次死机栈；现已被 `mkp` 修复取代）

## 计划

- 适配 HyperOS 4

## 下载与支持

- [一些构建经验](BUILD-GUIDE.md)
- 预编译镜像：[Releases](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/releases)
- 问题反馈：请携带内核日志开 [issue](https://github.com/server0608/Xiaomi_Rodin_Kernel_Enhance/issues)
- 如果你觉得这个项目不错，欢迎点个 Star 支持我！

## 致谢

- [omajili-manbu/Xiaomi_Rodin_Kernel_Enhance](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance) — 初始仓库与增强特性维护者（原作者）
- [MiCode/Xiaomi_Kernel_OpenSource](https://github.com/MiCode/Xiaomi_Kernel_OpenSource) — rodin 官方内核源码（`bsp-rodin-v-oss`）
- [ReSukiSU](https://github.com/ReSukiSU/ReSukiSU) / [SukiSU-Ultra](https://github.com/SukiSU-Ultra/SukiSU-Ultra) / [KernelSU](https://github.com/tiann/KernelSU) — Root 方案
- [SusFS](https://gitlab.com/simonpunk/susfs4ksu) — Root 隐藏
- [Baseband-guard](https://github.com/vc-teahouse/Baseband-guard) — 防格机
- [Linux-Patches](https://gitlab.com/xanmod/linux-patches) — BBRv3 补丁
- AOSP `android15-6.6` / 上游 Linux 6.6 LTS

## 许可证

本仓库遵循 **GPL-2.0**，与 Linux 内核及其上游源码保持一致，详见 [LICENSES](LICENSES)。
