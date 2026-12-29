# 项目状态台账

> 最后更新：2026-12-29
> 本文件记录**客观事实**（版本、提交、配置），决策理由见
> [`PATCH-AUDIT.md`](PATCH-AUDIT.md)，硬约束见 [`../AGENTS.md`](../AGENTS.md)。

## 1. 版本与基线

| 项 | 值 |
|---|---|
| 设备 | Redmi Turbo 4 / POCO X7 Pro，代号 `rodin` |
| 系统 | HyperOS 3 / HyperOS 4（实测含 `OS4.0.0.15.XPTCNXM` / Android 17） |
| GKI 世代 | `android15-6.6`（命名指内核分支，非设备 Android 版本） |
| 内核版本 | **6.6.166**（`android15-6.6-lts` @ `560b5a4e0cc5`；含 Droidspaces GKI 适配 + 28 项 Backport，已实机验证） |
| AOSP 合并基线 | `android15-6.6-lts` @ `560b5a4e0cc5`（Linux 6.6.166，合并提交 `19bb1b3b3744`） |
| 上游状态 | AOSP `android15-6.6-lts` 已推进至 `6.6.166`，本仓库已同步；`6.6.162+` 的相机死机根因是**厂商 `mkp.ko`**，已修复（见 §9.7） |
| SuSFS | **v2.4.0** 内核侧同步至 `94986ea8`（含编译期 564 项符号隐藏表、`selinuxfs.c` `READ_ONCE(fake_status)` 修复与静态 fsnotify 变量改名） |
| BakaSU | **`177b0144`**（`v1.0.0`，`KSU_LOCAL_VERSION = 4654`，Version Code **35354**，`32da0d4dfb36`） |
| NoMount | **v2.4.1**（`maxsteeel/nomount` `76dd5490`，驱动版本 **24**，`CONFIG_NOMOUNT=y` 内建，无需 LKM，`4e236119bfe2`） |
| Droidspaces GKI | **已适配并实机验证**（`include/linux/sched.h` 将 `sysvsem`/`sysvshm` 移至 `ANDROID_KABI_RESERVE(6..8)`，`gki_defconfig` 启用 18 项必需/网络选项，`Droidspaces v7.6.0` 检查 `10/10` MUST、`11/11` RECOMMENDED、`13/15` OPTIONAL） |
| 上游 Backport | 累计 **28 项**（含 2026-12-15 第 8/9 批新增 11 项，全部实机验证 + 双 ABI 零漂移） |
| 稳定回退基线 | `487f6697b069`（6.6.144 时代的最后一个主分支提交，已实机稳跑）；更早 `90b552b79c82` / `7a6714fea2d9` |

主分支 `bsp-rodin-v-oss-bp` 当前组合：
**6.6.166（`mkp` 装载跳过 + Droidspaces GKI + 28 项上游 Backport）+ SuSFS v2.4.0（`94986ea8`）+ BakaSU `177b0144`（35354）
+ NoMount v2.4.1（`76dd5490`）**。

2026-12-09 的升级批次（`52adee3dc567` LTS 6.6.164 + `284e86dfd09c` SuSFS `d04eb3ae`
+ `e4dbac6589f2` NoMount v2.3.1）已实机验证通过：正常开机、相机正常。CI 同时收敛为
单一 `nightly-pipeline.yml` 编排器（见 §6）。

2026-12-07 已把 2026-11-27 起跟踪的整机死机回归闭环：元凶是**厂商 `mkp.ko` 在 6.6.162+
与本树布局错配**（见 §9.7），与 SuSFS v2.4.0、BakaSU 均无关系。修复提交 `90a99d59242f` 之后，
「最新 LTS + 最新隐藏/root 组件」可以同时成立。

## 2. 调度 backport 清单

### 2.1 已提交（9 个）

| # | 上游 commit | 内容 | 本地提交 |
|---|---|---|---|
| 1 | `29922fdfc2a4` | Fix `cpu_util` runnable_avg arithmetic | `2659273a6b5d` |
| 2 | `f2d650618bc7` | Allow decaying util_est when util_avg > CPU capa | `5fe9e53df79a` |
| 3 | `4f166adb5cb0` | Fix overflow in `update_tg_cfs_runnable()` | `fc4e76ae3b8b` |
| 4 | `72bffbf57c52` | Fix initial util_avg calculation | `86c172962385` |
| 5 | `cdd9e37ed46a` | Don't trigger active lb if `src_rq->curr` is not on_rq | `83e09dcf6bc6` |
| 6 | `50b101f6e586` | Check CPU capacity before comparing group types | `34849521a42a` |
| 7 | `58eeb2d79b54` | Don't double `balance_interval` for `migrate_misfit` | `3ae9af4f0507` |
| 8 | `7f1a7229718d` | Do strict inequality check for busiest misfit group | `b1b38d3f725e` |
| 9 | `d3d663faa1d4` | Filter false `overloaded_group` case for EAS | `f181620517e1` |

### 2.2 已实机验证通过（8 个）

| # | 上游 commit | 内容 | 方向 |
|---|---|---|---|
| 10 | `79443a7e9da3` | schedutil `limits_changed` 内存屏障同步 | 调度 |
| 11 | `82d6e01a0699` | 唤醒选核按 `p->cpus_ptr` 统计 | 调度 |
| 12 | `4423af84b297` | `place_entity()` 在 `vlag==0` 时短路 | 调度 |
| 13 | `926475806606` | `cpu_overutilized()` 去掉多余 `uclamp_min` 读取 | 调度 |
| 15 | `709f34f7c28d` | FQ `quantum` 溢出上界 | 网络 |
| 16 | `efe8f86c0916` | `migrate_pages_batch()` 报告 Tasks-RCU 静默态 | 内存 |

**来自 6.18 的精选**（同批验证，单独提交）：

| # | 上游 commit | 内容 | 方向 |
|---|---|---|---|
| 18 | `8e113df990c9` | 移除 `do_idle()` 中无用的 `rmb()` | 调度/空闲 |
| 19 | `f90cc919f9e5` | `kick_ilb()` 跳过已置位的 NOHZ 工作项 | 调度/均衡 |

改动文件：`kernel/sched/fair.c`、`kernel/sched/idle.c`、
`kernel/sched/cpufreq_schedutil.c`、`mm/migrate.c`、`net/sched/sch_fq.c`。
**全部为函数体内改动，ABI 未变**（`scripts/abi-guard.py` 验证 10783 个类型全匹配）。

**验证状态**

- 2026-11-08：6 补丁版（`1307`）与 8 补丁版（`2326`）均刷入 Redmi Turbo 4
  （rodin）**成功开机**。
- 最新产物：
  `out/AnyKernel3-Rodin-6.6.144-403Forbidden-840894-g8d7f2cae57bd-dirty-20261108-2326.zip`
- 用户主观反馈：响应性能感觉不错。**这是主观感受，不是测量数据**——
  没有帧率、调度延迟或频率驻留的 A/B 对照，因此**不得对外宣称性能提升**。
- Root 管理器识别、模块加载、长期功耗与待机电流尚待确认。

该构建的类型基线曾固化到 `docs/abi-baseline.json`（10783 个类型），
作为后续所有构建的 ABI 对照基准；2026-12-07 已按 6.6.163 的实机验证构建重新固化
（10813 个类型，`origin = 6.6.163-403Forbidden-g28713455fa9d`）；2026-12-09 再按 6.6.164
的实机验证构建固化（10845 个类型，`origin = 6.6.164-403Forbidden-gf384d135169c`）；
2026-12-29 按实机验证通过 Droidspaces 检查的 `6.6.166-403Forbidden-g32da0d4dfb36-dirty`
重新固化（**10961** 个类型，见 §1）。

### 2.3 已回退（详见 PATCH-AUDIT）

| 项 | 原因 |
|---|---|
| `CONFIG_READ_ONLY_THP_FOR_FS=y` | 给 `struct address_space` 加字段，破坏冻结 ABI，**实机变砖** |
| MGLRU `lru_gen_use_mm()` 改动 | 来源为未合入的 RFC，保守策略下暂缓 |

## 3. 已明确拒绝的补丁

| 上游 commit | 内容 | 拒绝理由 |
|---|---|---|
| `6d71a9c61604` | EEVDF 放置重构 | 需给 `struct sched_entity` 加 `rel_deadline` 字段 → **破坏 KMI** |
| `c70fc32f4443` | place_entity 约束 | 依赖上一条，连带拒绝 |
| `3167b620815c` | 拒绝 misfit 迁移到忙碌 SMT 兄弟 | arm64 无 SMT，`sched_smt_active()` 恒假，零收益 |
| `aa436b021e50` | schedutil rate limit 溢出 | 仅 32 位 `unsigned long` 溢出，arm64 为 64 位，无效 |

## 4. 网络栈硬锁

| 项 | 实现 |
|---|---|
| 默认拥塞控制 | **BBRv3**，`net/ipv4/sysctl_net_ipv4.c` sysctl 白名单 |
| 默认队列调度 | **FQ**，`net/core/sysctl_net_core.c` 的 `set_default_qdisc()` |
| 本地提交 | `5029f1d845df` |
| 目的 | 拦截 Android userspace（`init.rc`）对 sysctl 的覆写 |

相关修复：`fd63409b669f`（`net/sched: fq: add overflow bounds to quantum`，6.6 对应提交 `709f34f7c28d`）已作为 §2.2 第 15 项纳入；`fca59a2dd0b8`（`tcp: reduce calls to tcp_schedule_loss_probe()`）已于 2026-12-15 第 9 批纳入（详见 [`PATCH-AUDIT.md`](PATCH-AUDIT.md)）。

## 5. Root 方案（BakaSU + SuSFS）

| 项 | 值 |
|---|---|
| 内核模块 | BakaSU（ReSukiSU 分支），commit `177b0144`（`v1.0.0`，`KSU_LOCAL_VERSION = 4654`） |
| 版本号 | **35354**（`KSU_VERSION = 30000 + 4654 + 700`），UAPI 6 |
| SuSFS | **2.4.0**，内核侧同步至 `94986ea8`（**官方** [`simonpunk/susfs4ksu`](https://gitlab.com/simonpunk/susfs4ksu) `gki-android15-6.6`，编译期 564 项符号隐藏表、`selinuxfs.c` `READ_ONCE(fake_status)` 修复；上游已自带 `SUS_TYPE_HLIST` 的 `type_value` 修复，见 §9.7） |
| SELinux 隐藏增强补丁 | `55_selinux_hook_hide_susfs_artifacts.patch`、`56_selinuxfs_hide_sensitive_av.patch`，来自 [`omajili-manbu/susfs4ksu`（`gki-android15-6.6-mod`）](https://github.com/omajili-manbu/susfs4ksu/tree/gki-android15-6.6-mod) |
| 关键编译开关 | `-DKSU_NO_PREINIT`（**不可移除**） |
| NoMount | `v2.4.1`（`maxsteeel/nomount` `76dd5490`，驱动版本 `24`）：`fs/nomount/` 内建 VFS 路径重定向，`CONFIG_NOMOUNT=y`，无 LKM；上游钉子记录在 `fs/nomount/.upstream-meta` |
| 宏定义位置 | `tools/code_generation/code_generation.mk`、`tools/code_generation/preinit_runner/preinit_runner.mk`、`fs/Makefile`、`.github/workflows/sync-resukisu.yml` |

### 已解决的三个问题

1. **preinit bootloop**（提交 `4d68693d1b80`）
   `preinit/runner.elf` 会在早期阶段劫持 `/system/bin/init`，
   在 HyperOS 上直接触发 bootloop。已禁用并写入 Makefile 与 CI 同步脚本。

2. **`.gitignore` 被同步覆盖**
   `sync-resukisu.yml` 用 `rsync -a --delete` 整体替换 `drivers/kernelsu/`，
   连上游的 `.gitignore` 一起覆盖，构建产物重新变成未跟踪文件。
   已在工作流第 6 步追加忽略规则（与 `-DKSU_NO_PREINIT` 同样的处理方式）。

3. **SELinux 链接错误**（提交 `7f52a0fce3a4`）
   BakaSU 的 `security_context_to_sid_with_policy()` 是 8 参数版本，
   SuSFS 调用点传 `NULL` 给未使用的输出指针。已在
   `drivers/kernelsu/feature/selinux_hide.c`、`security/selinux/hooks.c`、
   `selinuxfs.c`、`include/linux/ksu_susfs_compat.h` 中对齐签名与可见性。
   并由 `.github/scripts/ksu_susfs_compat.py` 在自动同步后保持。

## 6. CI / 发布

| 工作流 | 触发 | 作用 |
|---|---|---|
| `nightly-pipeline.yml` | 定时 `37 18 * * *`（02:37 UTC+8）+ 手动 | **唯一的定时入口**：串行编排 `sync-lts → sync-bakasu → sync-susfs → sync-nomount → build-and-release`（`144c35cac9bd` 切至奇数分钟并修复 `build-kernel.yml` `gate.if` 透传 `schedule`） |
| `sync-android15-6.6-lts.yml` | `workflow_call` + 手动 | 合并 AOSP ACK 基线 |
| `sync-resukisu.yml` | `workflow_call` + 手动 | 同步 BakaSU 并保持兼容修复 |
| `sync-susfs.yml` | `workflow_call` + 手动 | 同步 SuSFS 内核侧（`fs/susfs.c` + uapi 头），推进 `fs/.susfs-upstream-sha`；上游 `kernel_patches/*.patch` 变动时停下开 review issue |
| `sync-nomount.yml` | `workflow_call` + 手动 | 同步 NoMount 内核侧，写 `fs/nomount/.upstream-meta`；只在 master 的 `NOMOUNT_BASE_VERSION` 等于最新已发布标签时跟进 |
| `build-kernel.yml` | `workflow_call` + 手动 | 构建、三资产打包、发 Release |

> **2026-12-09 收敛为单链编排器**：此前四个同步各自定时、再用 `workflow_run` 串进构建，
> 每夜可能触发最多 4 次 45 分钟构建与 4 个 Release（其中 3 个是半更新树）。现在
> `nightly-pipeline.yml` 是**唯一**带 `schedule` 的工作流，四段同步严格串行（每段
> `if: always()`，失败只开 issue、不阻塞后续同步），`build-kernel` 在最后**最多跑一次**，
> 每个 Release 都是四个组件的一致快照。`scripts/check-workflows.py` 强制这套架构
> （只有编排器可带 `schedule`，5 个子工作流必须同时有 `workflow_dispatch` + `workflow_call`，
> 构建必须 `needs` 全部四段，caller 必须 `secrets: inherit`）。

> **2026-12-07 恢复定时调度**：`6.6.162+` 的相机死机根因已定位为厂商 `mkp.ko` 并在 `90a99d59242f` 中修复，主分支已推进到 `6.6.163`（见 §1 / §9.7），因此三个工作流的 `schedule` **重新启用**（Plan B：全自动定时同步 + 构建，用硬闸兜底）。
> 新增两道硬闸 `scripts/ci-guard.py`：`--pre-build` 在合并/同步提交/编译前校验关键 Rodin 补丁（`mkp`/`zram`/`zsmalloc` 跳过、SUSFS `type_value`、`-DKSU_NO_PREINIT`）、`gki_defconfig` 不变量、README 一致性、`ksu_susfs_compat.py` 与 workflow 解析；`--post-build` 在 `make Image Image.lz4` 之后、打包/发版之前校验**实际 `.config`**、两个镜像魔数、`vmlinux` 内的 mkp 跳过字符串以及冻结 GKI ABI（`abi-guard.py --use-stg`）。任何失败都会开/更新 issue（`[ci-guard] build-kernel failed`、`[auto-sync] … blocked by ci-guard`）并阻止 Release 发布。
> `build-kernel` 的 `gate` 另有一条去重规则：若分支 tip 只是在已发布提交之上追加了 `docs/`、`.github/`、`README*`、`AGENTS.md`、`BUILD-GUIDE.md` 以及 `scripts/{ci-guard,abi-guard,check-workflows,kmi-crc-check}.py` 这类非内核改动（用 `compare` API 判断），同样跳过编译，避免为纯文档/CI 提交白跑 45 分钟；`scripts/` 下其余文件（内核构建脚本）仍会触发重建。`force=true` 可强制重建。

> **2026-11-27 定时调度暂停说明**：因 `6.6.162 + SuSFS v2.4.0 + BakaSU 57b2db60` 升级批次触发整机死机/看门狗复位（见 §9.7），已将实验历史另存到 `exp/6.6.162-susfs24` 并将主分支回退到稳定 `6.6.144`（`7a6714fea2d9`）。**当时**三个工作流的 `schedule` 均已暂停，防止夜间自动合并 `6.6.162+`、拉取不匹配 SuSFS v2.3.0 的新版 BakaSU 或自动发包；根因修复后已于 2026-12-07 连同 `scripts/ci-guard.py` 硬闸一起恢复。

> **2026-11-24 定时调度修复**：三个工作流自 2026-11-09 起 `schedule` 静默停摆（状态仍显示 `active`，手动 `workflow_dispatch` 正常），与 11-08 `sync-resukisu.yml` 解析失败及 11-09 18:07–19:20 UTC GitHub Actions 核心数据库迁移故障窗口完全重合。已将三个 `cron` 改为非整点奇数分钟并推送到默认分支，同时通过 GitHub API 执行 `disable` → `enable` 强制重新注册定时调度。

**管理器版本锁定**：CI 只打包与内核模块**同一提交**的官方 manager APK，
避免版本错配。伪装版仅在当次上游构建提供时附带。

Release 命名：`v<kernel>-<BUILD_USER>-g<short-sha>-<UTC时间戳>`（最新 CI Release 为 `v6.6.166-403Forbidden-g4e236119bfe2-20261229-0053`）。
每个 Release 捆绑**三个资产**：AnyKernel3 内核包 + 同一提交的 manager APK +
与树内驱动版本匹配的 NoMount metamodule zip（NoMount 驱动已内建，metamodule 只提供
userspace 侧，无需额外加载 LKM）。Release 说明由 `scripts/gen-release-notes.py` 生成：
可选的模型撰写中文亮点（`AI_API_KEY`/`AI_API_BASE`/`AI_MODEL`，经 `secrets: inherit`
传入，绝不落库）+ 100% 确定性的组件/资产/marker 段。

## 7. 构建

```bash
./build-local.sh
```

- 工具链：`/home/server0608/toolchains/clang-r596125`
- 配置：**只能** `make gki_defconfig`（不要 defconfig + gki_defconfig 组合）
- 耗时：增量约 1.5 分钟
- 魔数：`Image` @0x38 = `41 52 4d 64`；`Image.lz4` = `02 21 4c 18`
- 产物：`out/AnyKernel3-Rodin-*.zip`（只含 `Image`，`block=boot`）

## 8. 与 AOSP 的差异面

`kernel/sched/` 下相对 `android15-6.6-lts` 仅 4 个文件不同，全部可解释：

| 文件 | 差异 | 对应 |
|---|---|---|
| `vendor_hooks.c` | +1 行 `EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_set_sugov_sched_attr)` | MTK 原厂调频钩子 |
| `cpufreq_schedutil.c` | +24/−4 | 补丁 10 |
| `idle.c` | −2 | 补丁 18 |
| `fair.c` | +81/−43 | 补丁 1–9、11、12、13、19 |

`kernel/sched/` 之外的补丁：

| 文件 | 改动 | 补丁 |
|---|---|---|
| `mm/migrate.c` | +1/−1 | 16 |
| `net/sched/sch_fq.c` | +4/−2 | 15 |

**无任何意外改动。** 这是判断是否误改的重要基线。

> `fair.c` 的 +81/−43 中绝大部分是 2026-11 之前已发布的 9 个补丁。
> 2026-11-08 这一批的实际增量（相对上一发布提交 `a9896306cb5b`）：
>
> ```
> cpufreq_schedutil.c  +24 / -4
> fair.c               +11 / -5
> idle.c                +0 / -2
> mm/migrate.c          +1 / -1
> sch_fq.c              +4 / -2
> 合计                 +40 / -14
> ```

## 9. 待办

- [x] 8 个补丁实机验证（2026-11-08 两批均开机成功）
- [x] 分成独立提交（保留上游 commit 溯源）
- [ ] 长期观察：待机电流、唤醒响应、Root/模块/相机/充电/指纹
- [ ] 从设备拉取厂商 `.ko`，跑一次完整 CRC 基线，建立出厂 ABI 指纹
- [x] 补齐双语 README 的 backport 数量与明细（已同步至 28 项）

## 9.5 实机功耗排查记录（2026-11-09）

用户反馈续航明显下降。用 ADB 采集数据后的结论：

### 关键测量

| 指标 | 值 | 判读 |
|---|---|---|
| 息屏待机电流 | 59–78 mA | 正常（约 1.1%/h） |
| 放电构成 | 亮屏 **52%** / 息屏 7% / Doze 1% | 问题在亮屏使用 |
| Doze 累计 | 4.5h 内仅 6m50s | Doze 几乎不进入 |
| 换出总量 | 17.1M 页 ≈ 68 GB | 内存压力大，但换出已停止 |

### 根因：Scene（`com.omarea.vtools`）的高性能调度

`scene-daemon` 以 root 常驻，`profile.json` 的 limiter 直接锁高频下限：

```json
"p2": { "cpus": [
  { "max": 2100000, "min": 1800000 },
  { "max": 2600000, "min": 2100000 },
  { "max": 2800000, "min": 2100000 } ] }
```

scheme 同时抬高上限：`performance` = 2.1/2.8/3.0 GHz，
`fast` 更高。并通过 `/proc/easmgr/eas_ioctl` 写 EAS 边距。

实测抓到：`policy4 min=2200000 cur=2800000`，息屏状态下
电流飙到 1.0–2.6 A；静置 60 秒后回到 700 MHz。

**结论：与内核补丁无关。** 这是用户态调度工具的行为。

### 附带纠正：补丁 10 在本机不生效

实际调频器是 MTK 的 `cpufreq_sugov_ext` 模块，不是树内 `schedutil`。
详见 [`PATCH-AUDIT.md`](PATCH-AUDIT.md) 补丁 10。

### 可复用的排查方法

```bash
# 真实电流（注意：mt6375-gauge/current_now 是无效值）
adb shell su -c 'cat /sys/class/power_supply/battery/current_now'   # uA

# 是否被锁高频
for p in policy0 policy4 policy7; do
  adb shell "cat /sys/devices/system/cpu/cpufreq/$p/scaling_min_freq"
done

# 放电构成
adb shell "dumpsys batterystats --charged | grep -E 'Amount discharged'"

# 采样时必须静置，adb 命令本身会唤醒设备并触发 boost
```

## 9.6 MGLRU 被禁用（2026-11-09 发现并修复）

### 现象

`kswapd0` 在 top 中一度占到 39% CPU，空闲内存持续流失到 100–130 MB。

### 根因：小米 SmartCache 缺失导致两边落空

```
/vendor/etc/init/hw/init.mt6899.rc   (MTK)
    write /sys/kernel/mm/lru_gen/enabled y      ← MTK 想启用 MGLRU

/system/etc/init/hw/init.rc          (小米)
    on property:persist.sys.stability.SmartCacheEnable=true
        write /sys/kernel/mm/lru_gen/enabled 0  ← 关掉 MGLRU，让位给 SmartCache
```

但 **SmartCache 是小米私有内核补丁**（`/sys/kernel/smart_cache/*`、
`/dev/memcg/memory.mctrl.*`），既不在 AOSP 基线里，**也不在本仓库的树里**：

```bash
$ ls /sys/kernel/smart_cache
No such file or directory
$ grep -rn smart_cache --include='*.c' .
（无结果）
```

结果：MGLRU 被关，SmartCache 又不存在 → **退回老式 LRU**。

### 修复

```bash
adb shell su -c 'setprop persist.sys.stability.SmartCacheEnable false'   # 重启后生效
adb shell su -c 'echo 7 > /sys/kernel/mm/lru_gen/enabled'                # 立即生效
```

运行时值应为 `0x0003`（MM_WALK | NONLEAF）。

### 实测效果（各 120 秒）

| | kswapd0 CPU | MemFree |
|---|---|---|
| MGLRU 关 | 0.4% | 350 → **101 MB**（流失） |
| MGLRU 开 | 0.8% | 172 → **194 MB**（稳住） |

**结论**：MGLRU 的作用是让空闲内存不再持续流失，代价是 kswapd 多做约
0.4% 的 CPU。**不能据此宣称省电**；它的价值在于内存稳定性。

### 内核级硬锁

仅靠属性不够——系统更新或恢复出厂可能重置 `persist.*`。因此在
`mm/vmscan.c` 的 `enabled_store()` 中拒绝清除 `LRU_GEN_CORE`：

```c
if (!(caps & BIT(LRU_GEN_CORE))) {
        pr_info("lru_gen: keeping MGLRU enabled, ignoring request for caps 0x%x\n",
                caps);
        return len;
}
```

只拦核心算法，`MM_WALK` / `NONLEAF_YOUNG` 等可选位仍可单独开关。

验证：

```bash
adb shell su -c 'echo 0 > /sys/kernel/mm/lru_gen/enabled'
adb shell su -c 'cat /sys/kernel/mm/lru_gen/enabled'   # 仍应为 0x0003
adb shell su -c 'dmesg | grep "keeping MGLRU"'
```

### 教训

小米原厂内核可能带有树内没有的私有特性，而 userspace 的 init.rc 会据此
关闭标准机制。遇到异常行为时，应比对 init.rc 的写入与本内核实际提供的
sysfs 节点。

## 9.7 整机死机回归（2026-11-27 发现，2026-12-07 **RESOLVED**）

### ✅ RESOLVED（2026-12-07）：根因是厂商 `mkp.ko`，修复在 `90a99d59242f`

**真正根因不是 LTS 代码本身，而是被 LTS 变更间接影响的厂商闭源模块错配。**

`mkp.ko`（`vendor_boot` 里的 MediaTek Kernel Patch Protection）内嵌的是按**原厂内核**编译的
fixmap 窗口常量（它把这个窗口交给 GenieZone hypervisor，用来区分“合法内核写入”与“篡改”）。
从 6.6.162 起这些常量与本树不再匹配，模块于是对着**并不存在的内存布局**布防：

```
mkp.ko 用错误常量布防
  -> swapper_pg_dir[259]（覆盖 vmalloc 顶部）被写成物理地址字段为 2^39 的描述符
  -> 首个大 vmalloc 使用者 CamX 在 ffffffffc0000000 触发 level-0 转换错误
  -> 安全侧惩罚：dabt to EL1，FAR = 0xfedcba9876543210
  -> MTK AP watchdog 硬复位整机
```

这与现场特征完全吸合：启动相机（CamX 首次大量占用 vmalloc）后 20–40 秒必死、swap 暴涨、
无 oops / pstore（不是内核 panic，而是被安全侧/看门狗杀）。

**为什么之前四点对照指向 LTS**：前四个数据点都在 6.6.144（原厂 fixmap 常量仍然对得上）与
6.6.162/163（常量对不上）之间切换，自然表现为“LTS 变则死、不变则活”；而 SuSFS / BakaSU
的 A/B 都验证无责，那一半结论是对的。

**修复**：`90a99d59242f`（`kernel/module/main.c`）在 `early_mod_check()` 后把 `mkp` 当作
“已内建模块”跳过，`insmod` 仍返回成功（原厂首阶段装载器遇到任何失败都会中止整张列表），
日志按模块打印准确原因。该 blob 的常量无法从内核侧修正；而 MKP 的设计目的就是杀死
text/rodata 被改动的内核，本树本来就刻意改动这些区域，因此唯一正确的策略是**不运行它**。
上游同源分析：[`omajili-manbu/Xiaomi_Rodin_Kernel_Enhance#17`](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance/issues/17)。

**实机验证**（rodin，2026-12-07）：`6.6.163-403Forbidden-g28713455fa9d` 正常开机，
相机长时间使用不再卡死；ABI 基线刷新为 10813 个类型且 `scripts/abi-guard.py` 报告 0 差异。

### 历史结论（2026-12-01，方向对一半）

**当时结论是「元凶是 LTS `6.6.144 → 6.6.162/163` 这次变更。SuSFS v2.4.0 与 BakaSU 均无责。」**
——“SuSFS / BakaSU 无责”这一半成立并保留；但“LTS 代码本身有 bug”这一半已被上面的修复推翻：
LTS 变更只是**触发器**。以下数据点与排查过程保留作为历史记录。

### 数据点（全部为实机结果）

| 组合 | 结果 |
|---|---|
| 6.6.144 + SuSFS v2.3.0 + BakaSU `7b65bde0`（`fc96916230e9`） | 稳跑 **36h+** |
| 6.6.162 + SuSFS v2.4.0 + BakaSU `57b2db60`（`6cacfd651ed7`） | 能开机，开相机 20–40s 整机卡死 |
| 6.6.163 + SuSFS v2.4.0 + **旧** BakaSU `cac1e793`（T1，零调试选项） | 能开机，开相机**同样卡死** |
| **6.6.144 + SuSFS v2.4.0 + BakaSU `6a9851e0`（`bc260f6bc7a7`）** | **一点毛病都没有** |

前三个点排除了 BakaSU 与调试选项；第四个点（在已验证的稳定基线之上**只**替换 SuSFS 与 BakaSU）
直接证明 SuSFS v2.4.0 无罪 —— 于是只剩 LTS。

### 症状特征（用于后续 LTS 追查）

- 启动相机后 **20–40 秒**稳定复现整机卡死，待机约 4 分钟偶发同样卡死；
- 现场采样（`live2/heartbeat.log`）：启动相机后 7 秒内 swap 暴涨 **+380 MB**（880 → 1260 MB）、
  最高温飙至 **95°C**（`94999`）、`procs_blocked=0`，随后彻底断联，
  最终由 MTK AP watchdog 硬复位（`aee_aed.pureason=RebootException` / `poffreason=Cold_reset`）；
- `pstore` / `ramoops` 为空，无 kernel oops/panic。

### 现场日志的两个盲区（务必记住）

1. `cat /dev/kmsg` 会从 ring buffer 最旧条目开始倒灌，断联时日志仅追到 `up=96s`，
   错过了死机前最后 114 秒。**必须改用 `dmesg -w`**（见 `kernel-diag/capture-crash.sh`）。
2. `CONFIG_HARDLOCKUP_DETECTOR` 未启用；cmdline 含 `nosoftlockup` 导致运行时
   `/proc/sys/kernel/watchdog` 读回 `0` 且无法从用户态重新打开；`hung_task`（120s）
   仅检测 `D` 态进程，对 `procs_blocked=0` 的可运行态死循环或关中断死锁完全失明。

### 一次自身造成的事故（教训，勿重复）

为抓栈而一次性开启 `DEBUG_ATOMIC_SLEEP` / `DEBUG_PREEMPT` / `DEBUG_LIST` /
`DEBUG_OBJECTS{,_TIMERS,_WORK}` 后，内核**开不了机**。原因链：

```
厂商驱动平时的 BUG() 触发点  ->  DEBUG_* 把它变成真 BUG
    ->  panic_on_oops = 1（本树写死）
    ->  kernel/panic.c 的 debug-capture v2 补丁 panic 后立刻 emergency_restart()
    ->  无限重启
```

**规则：本机 274 个厂商 `.ko` 是强加载（`CONFIG_MODULE_FORCE_LOAD=y`）的，
不要在同一个包里堆调试选项；要开就一次只开一个、且必须先确认同基线纯净配置能开机。**

另外，以下选项会**改变冻结 ABI 结构体大小**，永久禁止开启：

| 选项 | 被撑大的类型（实测） |
|---|---|
| `PROVE_LOCKING` / `LOCKDEP` | `spinlock_t`、`struct mutex`、`wait_queue_head` |
| `DEBUG_SPINLOCK` | `arch_spinlock_t` |
| `DEBUG_MUTEXES` | `struct mutex` |
| `TRACE_IRQFLAGS`（IRQSOFF/PREEMPT tracer 依赖） | `struct task_struct` |
| `FUNCTION_GRAPH_TRACER` | `struct task_struct` 4800 → 4864 |
| `FUNCTION_TRACER` | `struct perf_event` +216、`struct module` +64 |

### 已排除的方向（离线验证，避免重复调研）

- **厂商模块 ABI/CRC 漂移**：5 个核心厂商模块（`mali_kbase_mt6899_r49`、`scheduler`、
  `mtk_c2ps`、`task_turbo`、`fpsgo`）在 6.6.144 与 6.6.162 下的 CRC 差异集合完全一致；
  16,727 个公共导出符号仅 55 个变动，零个涉及 sched/UFS/Mali/IOMMU/thermal/cpufreq/camera。
- **核心结构体布局漂移**：`pahole --sizes` 确认 `task_struct`、`rq`、`cfs_rq`、`sched_entity`、
  `page`、`mm_struct` 在 6.6.144 与 6.6.162 下一致。
- **合并冲突**：`bf641bbe26e9` 的 36 个冲突文件复核正常；MGLRU 与 BBRv3/FQ 硬锁完整保留。
- **`priority_uid_filter` 缺 RCU 锁**：4 处调用均在 `rcu_read_lock()` 内，已证伪。

### 已修复：SuSFS v2.4.0 `SUS_TYPE_HLIST` 缺 key 导致 SELinux 上下文被误拒（2026-12-03）

**症状**：任何应用申请权限时权限对话框不出现，整机卡死约 15 秒。

**根因**：v2.4.0 新增「隐藏 SELinux 类型」特性，哈希表条目只存链表节点、不存 `type_value`：

```c
struct st_susfs_sus_type_hlist {
	struct hlist_node node;      /* 缺少 type_value */
};
```

`hash_for_each_possible*()` 只按桶遍历、不比较 key。`SUS_TYPE_HLIST` 有 1024 个桶，
BakaSU 开机通过 `ksu_type()` → `add_type()` → `susfs_add_sus_type()` 注册自己的类型后，
**任何哈希值撞到同一桶的合法类型都会被 `susfs_is_sus_type_rcu()` 误判为可疑**，
`susfs_string_to_context_struct()` 随即返回 `-EINVAL`。

实测日志：

```
selinux_android_setcontext: Error setting context for app with uid 10232,
seinfo platform:privapp:targetSdkVersion=37:partition=system:complete: Invalid arg
zygote64: JNI FatalError called: ... selinux_android_setcontext
Runtime aborting...
```

zygote 立即自杀 → AMS 等 10 秒超时杀进程（`start timeout`）→ 弹窗永不出现。
PermissionController 每次启动必中（07:22 / 07:24 / 07:26 / 07:53 / 09:18 / 09:30 / 10:04）。

**修复**（提交 `bf06cb0ce5b4`）：结构体加回 `u32 type_value`，添加与查询两处都做精确比较。

**上游同样存在此缺陷**（GitLab 上 v2.4.0 结构体完全一致）；v2.3.0 没有该特性、
也未接管 `security_context_to_sid`，因此上一版不受影响。

### 关于 SuSFS v2.4.0 其余静态审计结论（不影响放行，但值得上游修）

2026-11-27 的深度审计在 v2.4.0 中查到若干真实缺陷（双 `path_put`、`statfs` 引用计数失衡、
`sus_path` 去掉 umounted 门控、`inotify_fdinfo` 持 `mark_mutex` 睡眠、`SUS_TYPE_HLIST` 缺
`type_value` 键、`selinux_hide` 的 `fake_status` 页缺引用计数等）。这些**不是本次死机的原因**
（第四个数据点已证明），仍建议在方便时以独立补丁形式修复或上报上游。

### 若将来要重新追 LTS（入口，按需重启）

> **已被上文 RESOLVED 取代**：本次死机已证明与 LTS 代码无关，无需再二分。
> 下列内容仅在**再次**出现无法用厂商模块解释的 LTS 回归时复用。

1. 分支 `exp/6.6.163-detect1` 存有 **D1 内核**：T1 基线 + 仅锁死检测器
   （`HARDLOCKUP_DETECTOR` buddy 变体、`BOOTPARAM_*_PANIC`、屏蔽 `nosoftlockup`、
   `softlockup_all_cpu_backtrace=1`、`panic_print=TASK_INFO`），无任何 `DEBUG_*`。
   卡死时会先 panic 并把全 CPU 栈写进 pstore，再 warm reboot。
2. 静态审计留下的首要嫌疑：`arch/arm64/mm/fault.c` 新增的 per-VMA-lock 缺页 vendor hooks
   （`3cf00dca4aad` / `8a74f0885234`，含无上限 `goto lock_vma` 重试循环）、
   `mm/vmscan.c` 的回收改动、`kernel/futex/core.c` 的 `handle_futex_death()`。
   6.6.162→6.6.163 合入了一大批 VM/VMA-lock 重构 backport，值得优先查。
3. 需要二分时，LTS 侧请逐个 `6.6.145..6.6.163` 单步合并（不要跨版本），
   每步都用同一份 `gki_defconfig` 并跑 `scripts/abi-guard.py`。

## 10. 每次刷机前的强制检查

```bash
scripts/check-workflows.py   # 只在改了 .github/workflows/ 时需要
scripts/abi-guard.py         # ABI 类型大小是否与已验证构建一致（退出码必须为 0）
od -An -tx1 -j56 -N4 arch/arm64/boot/Image      # 41 52 4d 64
od -An -tx1 -N4 arch/arm64/boot/Image.lz4       # 02 21 4c 18
```

## 11. 已知不可做（避免重复调研）

| 候选 | 原因 |
|---|---|
| `CONFIG_READ_ONLY_THP_FOR_FS=y` | 改 `address_space` 布局，**已致实机变砖** |
| `6d71a9c61604` EEVDF 放置重构 | 需给 `sched_entity` 加字段，破坏 KMI |
| `570c8efd5eb7` sched/psi 优化 | 改 `psi_group_cpu`，在冻结 ABI 中 |
| `90ca9410dab2` uclamp 对齐 | 依赖 6.8+ 的 `sched_delayed` / `ENQUEUE_DELAYED` |
| `d34e798094ca` can_migrate_task 重构 | 依赖 6.8+ 的 `cpumask_first_and_and()` |
| EAS 能耗计算 O(N)→O(1) | 未进 mainline，无验证 |
| `mm/mglru` reclaim loop 重构（15 补丁） | 来自 6.18 世代 mm-stable，跨版本过多 |
| `mm: batch TLB flushing for dirty folios` | 2026-10 提案，未合入 |
| binder CTABS 启发式 | LKML 提案，未合入 |
| 关闭 `CONFIG_INIT_ON_ALLOC_DEFAULT_ON` | 能提速分配，但属 GKI 安全基线 |
| `writeback: Avoid contention on wb->list_lock` | 99 行，改 `struct bdi_writeback`，场景罕见 |
| 整体 merge kernel.org 6.6.162 / 升级 6.18 | 跨 KMI 世代，闭源模块无法加载 |
