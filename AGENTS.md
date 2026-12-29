# AGENTS.md — 项目上下文入口

> 本文件供 AI 助手自动加载。**动手前必读**，尤其是「硬约束」一节。
> 细节见 [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md)（现状台账）与
> [`docs/PATCH-AUDIT.md`](docs/PATCH-AUDIT.md)（补丁审计记录）。

## 1. 项目身份

| 项 | 值 |
|---|---|
| 设备 | 小米 Redmi Turbo 4 / POCO X7 Pro，代号 **rodin** |
| SoC | MediaTek **MT6897** Dimensity 8400 Ultra，8× Cortex-A725（1+3+4） |
| 系统 | HyperOS 3 / HyperOS 4（Android 16 / 17），**GKI** 架构，GKI 世代 `android15-6.6` |
| 内核 | Linux **6.6.166**，arm64，`-mcpu=cortex-a725` |
| 分支 | `bsp-rodin-v-oss-bp`（主构建分支） |
| 基线 | AOSP `android15-6.6-lts`（ACK） |

**GKI 关键事实**：触摸、充电、指纹、摄像头、基带等驱动是**闭源预编译 `.ko`**，
位于 `vendor_dlkm` / `vendor_boot`，我们无法重编。我们只替换 `boot` 分区的 `Image`。

## 2. 硬约束（违反即事故）

1. **禁止改动结构体布局与导出符号原型。**
   `task_struct`、`sched_avg`、`cpufreq_policy`、`module` 等被导出符号引用的结构体，
   任何字段增删改都会改变符号 CRC，导致闭源模块 ABI 错位。
   详见 [`docs/KMI-ABI-CHECK.md`](docs/KMI-ABI-CHECK.md)。
   > 例：`6d71a9c61604`（EEVDF 放置重构）因需给 `struct sched_entity` 新增
   > `rel_deadline` 字段而被**拒绝**，即使性能收益可观。

2. **启用任何 Kconfig 选项前，必须确认它不改变结构体布局。**
   配置项可以偷偷给冻结 ABI 的结构体加字段。
   `CONFIG_READ_ONLY_THP_FOR_FS=y` 就会给 `struct address_space` 加
   `atomic_t nr_thps`（240 → 244 字节），直接导致实机卡在 logo 不动。
   每次改配置或改代码后，**刷机前必须运行**：
   ```bash
   scripts/abi-guard.py            # 对比已验证构建的类型基线
   ```
   详见 [`docs/KMI-ABI-CHECK.md`](docs/KMI-ABI-CHECK.md)。

3. **改 `.github/workflows/` 后必须跑 `scripts/check-workflows.py`。**
   GitHub 不会运行解析失败的 workflow，而是报一个「零 job 的失败 run」，
   事件还是 push，很容易误判成任务失败。更糟的是它会掐断
   `workflow_run` 链，让每日构建和发版静默停摆。
   典型坑：`run: |` 块标量在第一个缩进不足的行处结束，heredoc 内容顶格写
   就会把整个文件拆坏。改用 `echo` 逐行追加。

4. **禁止整体 merge kernel.org stable。**
   只做**精选 cherry-pick**。AOSP ACK 分支携带大量 `ANDROID:` 补丁与
   `vendor_hooks`（`kernel/sched/vendor_hooks.c` 单文件就有 120 个导出点），
   整体合并极易静默丢失，导致能开机但调频/调度失效。

5. **禁止恢复 `preinit/runner.elf`。**
   必须在编译时保持 `-DKSU_NO_PREINIT`。BakaSU 的 preinit 会劫持 PID 1，
   在 HyperOS 上直接 bootloop。该宏定义在：
   - `drivers/kernelsu/tools/code_generation/code_generation.mk`
   - `drivers/kernelsu/tools/code_generation/preinit_runner/preinit_runner.mk`
   - `.github/workflows/sync-resukisu.yml`（同步后自动重新追加，勿删）

6. **BBRv3 + FQ 硬锁不可移除。**
   `net/ipv4/sysctl_net_ipv4.c` 与 `net/core/sysctl_net_core.c` 中的
   sysctl 白名单用于拦截 Android userspace（`init.rc`）覆写，是刻意设计。

7. **单 patch 流程，顺序不可跳步：**
   ```
   上游 diff 审计 → 最小化改动 → 本地构建 → ABI 校验 → 魔数校验 → 实机 A/B → 提交推送
   ```
   **未经实机验证不得提交，不得宣称性能提升。**

   补丁来源只接受**已合入 mainline 或 stable** 的提交。未合入的 RFC / 提案
   一律暂缓——变砖事故后已确立此策略。

8. **不得虚构收益。**
   没有 A/B 数据就不写"提升 X%"。README 措辞保持"反向移植上游修复"。

9. **CI 闸门不得绕过。**
   唯一定时入口是 `nightly-pipeline.yml`（02:37 UTC+8）：
   `sync-lts → sync-bakasu → sync-susfs → sync-nomount → build-and-release`，
   四段同步串行（每段 `if: always()`），构建**最多跑一次**。`scripts/ci-guard.py` 是**硬闸**：
   - `--pre-build`：提交/推送/编译前（关键 Rodin 补丁 + `gki_defconfig` 不变量 +
     `fs/.susfs-upstream-sha` / `fs/nomount/.upstream-meta` 钉子 + `-DKSU_NO_PREINIT`
     + README 一致性 + `ksu_susfs_compat.py` + `check-workflows.py`）；
   - `--post-build <build_dir>`：`make Image Image.lz4` 之后、打包/上传/发 Release 之前
     （实际 `.config`、两个镜像魔数、`vmlinux` 内的 mkp 跳过字符串与 NoMount 子系统、
     冻结 GKI ABI）。

   任何一项失败必须中断流程并开/更新 issue，**不得**用 `continue-on-error`、注释掉
   步骤或 `--strict` 之外的手段“临时绕过”。`scripts/check-workflows.py` 同时强制
   这套 6 工作流架构与 ci-guard 契约（只有编排器可带 `schedule`，子工作流必须同时有
   `workflow_dispatch` + `workflow_call`，改 workflow 后必须跑一次）。

## 3. 构建与校验

```bash
./build-local.sh          # 增量约 1.5 分钟
```

编译后**必须**核对两个魔数，否则刷入即变砖：

| 目标 | 期望字节 | 检查命令 |
|---|---|---|
| `arch/arm64/boot/Image` @0x38 | `41 52 4d 64`（`ARMd`） | `od -An -tx1 -j56 -N4 arch/arm64/boot/Image` |
| `arch/arm64/boot/Image.lz4` | `02 21 4c 18`（LZ4 legacy） | `od -An -tx1 -N4 arch/arm64/boot/Image.lz4` |

工具链：`/home/server0608/toolchains/clang-r596125`（Google Clang 22）。

上面的检查已脚本化，本地构建后直接跑（CI 用同一套）：

```bash
python3 scripts/ci-guard.py --pre-build              # 改动/推送前
python3 scripts/ci-guard.py --post-build <build目录>  # 编译后、打包前
```

## 4. 常用审计命令

```bash
# 我们相对 AOSP 基线的全部改动
git diff --stat aosp/android15-6.6-lts -- kernel/sched/

# 是否落后 AOSP（应为空）
git log --oneline aosp/android15-6.6-lts --not HEAD -- kernel/sched/

# 拉取 LTS 用于精选审计
git fetch --no-tags stable refs/tags/v6.6.162:refs/tags/v6.6.162
git log --oneline v6.6.144..v6.6.162 -- kernel/sched/

# 上游补丁原文
curl -fsSL "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/patch/?id=<sha>"
```

## 5. 环境注意事项

- **设备上装了 Scene（`com.omarea.vtools`）**，root 常驻并主动锁 CPU
  频率下限（limiter `p2` 最低 1.8–2.1 GHz）。排查功耗/性能问题时必须先确认
  它的 scheme，否则会误判成内核问题。详见
  [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md) 第 9.5 节。
- **本机实际调频器是 MTK 的 `cpufreq_sugov_ext` 模块**，不是树内
  `schedutil`。改 `kernel/sched/cpufreq_schedutil.c` 在本设备上无效。
- **`mt6375-gauge/current_now` 是无效值**（恒定 1200）。真实电流读
  `/sys/class/power_supply/battery/current_now`（单位 µA，需 root）。
- **`web_search` 不要指定 `provider` 参数。** 传了会强制校验对应 API key 而失败；
  只传 `queries: [...]` 即走默认托管通道。
- 拉取 GitHub 受阻时用 `https://gh-proxy.com/` 前缀。
- `drivers/kernelsu/compat/syscall_no.h` 与
  `drivers/kernelsu/tools/code_generation/syscall_no/syscall_no`
  是构建产物，已在 `.gitignore` 中忽略。

## 6. 死机取证优先 / 厂商闭源 blob（2026-12-07 `mkp` 事故教训）

> 背景：`6.6.144 → 6.6.162/163` 后「开相机 20–40 秒整机卡死」。当时先怀疑 LTS 上游
> 数千个提交、准备叠加 `DEBUG_*` 抓栈，方向全错：元凶是 `vendor_boot` 里的闭源
> `mkp.ko`。完整证据链见 [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md) §9.7 与
> [`docs/PATCH-AUDIT.md`](docs/PATCH-AUDIT.md)「6.6.163 LTS 升级批次」。

### 6.1 任何 hard-lockup / panic 重启：先取证，再猜

1. **先拿 `pstore` 与 `oops` 分区**，再动代码：
   ```bash
   adb shell su -M            # 需要 root；否则进 recovery
   adb shell 'ls -l /sys/fs/pstore/'
   adb shell 'cat /sys/fs/pstore/console-ramoops-0' > .local/logs/ramoops.txt
   adb shell 'cat /sys/fs/pstore/console-ramoops'   # 老内核/老 pstore 布局
   adb shell 'cat /proc/last_kmsg' > .local/logs/last_kmsg.txt  # 若存在
   adb pull /dev/block/by-name/oops .local/logs/oops.bin        # 需 su
   ```
   必看字段：`FAR` / `ESR` / `PC` / `LR` / 调用栈，以及**开机阶段的模块加载日志**
   （`insmod`、`module: …` 行）——跳过与强加载的痕迹都在那里。
2. **不要**一上来就堆 `DEBUG_ATOMIC_SLEEP` / `DEBUG_PREEMPT` / `DEBUG_LIST` /
   `DEBUG_OBJECTS*`。本树 `panic_on_oops=1` 且 `kernel/panic.c` 的 debug-capture v2
   会 `emergency_restart()`，厂商驱动的任意 `BUG()` 都变成无限重启，直接失去取证能力
   （2026-11-30 已踩过一次，见 PATCH-AUDIT 附录）。
3. **不要从「LTS 差了几千个提交」开始二分**。先确认故障是否与固定的闭源组件相关，
   再谈上游范围。

### 6.2 延迟 / 非本地 fault → 先怀疑闭源厂商 blob

- `vendor_boot` / `vendor_dlkm` 里的闭源 `.ko`（安全、hypervisor、内存保护类，如
  `mkp`、`mrdump`、`gz_*`）**内嵌的是原厂内核的编译期布局常量**
  （典型：fixmap 窗口、物理地址掩码、页表索引）。
- 本树 `CONFIG_MODULE_FORCE_LOAD=y`，它们会带着 `disagrees about version of symbol`
  强行加载，内核不会拒绝，也不会自动修正偏移。
- LTS 升级只要挪动布局，这些 blob 会在**开机时**就写坏内核结构
  （实例：`swapper_pg_dir[259]` 被写成物理地址字段为 `2^39` 的描述符），
  然后在**毫不相干的子系统**里延迟引爆：
  CamX 首次大量 `vmalloc` → `0xffffffffc0000000` level-0 转换错误 →
  GenieZone EL1 `dabt`（`FAR=0xfedcba9876543210`）→ MTK AP watchdog 硬复位。
- **判据**：症状与某个 userspace 行为（开相机、录屏、大文件拷贝）强相关，但 `pstore`
  为空、无 oops、无内核栈——说明不是内核主动 panic，而是被安全侧 / 看门狗杀死，
  应优先排查「谁在开机时把页表写坏了」。

### 6.3 低成本 A/B：先看 refcount，再在装载器里干净跳过

1. 先 `lsmod` / `cat /sys/module/<name>/refcnt` 看引用计数。
   叶子模块（`refcount=0`）可以安全跳过，不会拖垮其它模块。
2. 用 `kernel/module/main.c` 的 `rodin_skip_module_reason()` 做跳过：
   在 `early_mod_check()` 之后 **返回 `0`**（成功但不加载任何东西），
   **不要返回错误**——原厂首阶段装载器遇到任何失败都会中止整张装载列表。
   同时 `pr_warn` 打出模块名与原因，让下一个人一眼看出「这里是被刻意跳过的」。
3. **双向验证**：跳过 → 不复现；放开 → 复现，才可定案。只做单向不算结论。

## 7. 当前状态速查

- 内核 **6.6.166**（AOSP `android15-6.6-lts` @ `560b5a4e0cc5`，合并提交 `19bb1b3b3744`），主分支 `bsp-rodin-v-oss-bp`。
- 相机死机已修复：`kernel/module/main.c` 装载期跳过厂商 `mkp`（`90a99d59242f`）。
- 已适配 **Droidspaces GKI**（`include/linux/sched.h` 将 `sysvsem`/`sysvshm` 移至 `ANDROID_KABI_RESERVE(6..8)`，`gki_defconfig` 开启 18 项配置，`CFS_BANDWIDTH`/`CGROUP_PIDS`/`DEVTMPFS_MOUNT` 刻意保持关闭；实机 `Droidspaces v7.6.0` 检查 `10/10` MUST、`11/11` RECOMMENDED、`13/15` OPTIONAL）。
- 已合入 backport **28 个**：9 个早期提交 + 8 个 2026-11-08 批次 + 11 个 2026-12-15 第 8/9 批
  （调度、内存/页缓存/ZRAM、网络、arm64，均已实机验证通过）。
- Root/隐藏：BakaSU `177b0144`（**35354**，`v1.0.0`）+ SuSFS **v2.4.0** 内核侧 `94986ea8`
  （上游已自带 `SUS_TYPE_HLIST` 修复、隔离进程 `uid>=90000` 修复、`selinux_hide` 优化、`selinuxfs.c` `READ_ONCE(fake_status)` 修复，
  `symbol_hide` 为**编译期**实现，共 564 项）。
- 内置 **NoMount `v2.4.1`**（`maxsteeel/nomount` `76dd5490`，驱动版本 `24`，`CONFIG_NOMOUNT=y`）：
  VFS 路径重定向，**不改任何结构体与导出符号**。
- 全部通过 `scripts/abi-guard.py` 校验，冻结 `.stg`（3,329 类型，仅允许 `lib/zstd` 3 个已知 `ZSTD_*` 差异）
  + 本地基线（**10961** 类型）均无漂移。
- 最新 CI Release：`v6.6.166-403Forbidden-g4e236119bfe2-20261229-0053`（三资产捆绑：内核 zip + 同提交 manager APK + 匹配的 NoMount metamodule zip）；本地最新实机验证包与回退副本在 `out/` 与 `.local/rollback/`。
- CI 只有一个定时入口 `nightly-pipeline.yml`（02:37 UTC+8），一次构建一个 Release。

完整台账见 [`docs/PROJECT-STATE.md`](docs/PROJECT-STATE.md)。

## 8. 文档维护约定

上下文会被压缩，**文档是唯一可靠记忆**。因此：

1. **状态变了就改 `docs/PROJECT-STATE.md`**——版本、HEAD、补丁清单、待办。
   不要只口头告知，务必写回文件。
2. **审计完一个补丁就追加 `docs/PATCH-AUDIT.md`**——即使是拒绝的也要写，
   否则未来会重复调研同一个补丁。
3. **本文件（`AGENTS.md`）只放硬约束与入口**，保持精简，不要堆细节。
4. **写入前先验证事实**。不确定的数字（版本、SHA、配置项）先查再写，
   宁可写“待确认”也不要写错。
5. 提交时把文档一起提交，保证仓库自描述。
