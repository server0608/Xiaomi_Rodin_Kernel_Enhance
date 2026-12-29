# 补丁审计记录

> 记录每个候选补丁的**审计结论与理由**，防止后续重复调研或误推翻决定。
> 新增补丁请追加，不要删除历史条目。现状见 [`PROJECT-STATE.md`](PROJECT-STATE.md)。

## 审计方法论

每个候选补丁必须回答四个问题：

1. **上游原文**是什么？逐行比对，不看二手描述。
   ```bash
   curl -fsSL "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/patch/?id=<sha>"
   ```
2. **是否触碰 ABI？** 有没有改结构体布局、导出符号原型、删除导出？
   有 → 直接拒绝，无论收益多大。
3. **依赖链有多长？** 是否需要先移植其它补丁或基础设施？
   依赖长 → 拒绝，维护成本不可控。
4. **在本平台上是否真的生效？** 例如 SMT 相关补丁在 arm64 上无效，
   32 位溢出修复在 arm64 上无效。

只有四条全部通过，才进入"最小化改动 → 构建 → 魔数 → 实机 A/B"。

---

## 已合入

### 补丁 1 — `29922fdfc2a4` Fix cpu_util runnable_avg arithmetic

- **问题**：`cpu_util()` 在 `boost` 路径上的 runnable_avg 算术有误，
  导致 CPU 利用率估算偏高/偏低，影响调频与选核。
- **改动面**：`cpu_util()` 函数体内算术。
- **ABI**：无。
- **结论**：合入，本地 `2659273a6b5d`。

### 补丁 2 — `f2d650618bc7` Allow decaying util_est when util_avg > CPU capa

- **问题**：当 `util_avg` 超过 CPU 容量时，`util_est` 无法衰减，
  历史峰值被长期保留，导致长期运行在过高频点。
- **改动面**：`util_est_update()`。
- **ABI**：无。
- **结论**：合入，本地 `5fe9e53df79a`。**与功耗改善直接相关。**

### 补丁 3 — `4f166adb5cb0` Fix overflow in update_tg_cfs_runnable()

- **问题**：`update_tg_cfs_runnable()` 存在溢出，任务组 runnable 统计失真。
- **改动面**：单函数。
- **ABI**：无。
- **结论**：合入，本地 `fc4e76ae3b8b`。

### 补丁 4 — `72bffbf57c52` Fix initial util_avg calculation

- **问题**：新建实体初始 `util_avg` 计算错误，新任务被错误地判定为重负载。
- **改动面**：`init_entity_runnable_average()`、`post_init_entity_util_avg()`。
- **ABI**：无。
- **结论**：合入，本地 `86c172962385`。

### 补丁 5 — `cdd9e37ed46a` Don't trigger active lb if src_rq->curr is not on_rq

- **问题**：`src_rq->curr` 不在 runqueue 上时仍触发 active load balance，
  造成无谓的迁移开销。
- **改动面**：`load_balance()`。
- **ABI**：无。
- **结论**：合入，本地 `83e09dcf6bc6`。

### 补丁 6 — `50b101f6e586` Check CPU capacity before comparing group types

- **问题**：`update_sd_pick_busiest()` 先比较 `group_type` 再看容量，
  导致容量不足的组被误选为 busiest。
- **改动面**：把容量检查**前移**到 `group_type` 比较之前。
- **ABI**：无。
- **结论**：合入，本地 `34849521a42a`。已在实机验证。

### 补丁 7 — `58eeb2d79b54` Don't double balance_interval for migrate_misfit

- **问题**：`migrate_misfit` 场景下 `balance_interval` 被重复加倍，
  负载均衡响应变慢。
- **改动面**：`load_balance()` 内间隔计算。
- **ABI**：无。
- **结论**：合入，本地 `3ae9af4f0507`。**用户实测功耗下降。**

### 补丁 8 — `7f1a7229718d` Do strict inequality check for busiest misfit group

- **问题**：`group_misfit_task_load` 比较用 `<` 而非 `<=`，
  相等时误判，导致 misfit 组未被正确选中。
- **改动面**：`update_sg_lb_stats()` 一处比较。
- **ABI**：无。
- **结论**：合入，本地 `b1b38d3f725e`。

### 补丁 9 — `d3d663faa1d4` Filter false overloaded_group case for EAS

- **问题**：EAS 下，某 CPU 因 uclamp 限制容量而满载时，`group_overloaded`
  优先级高于 `group_misfit`，导致该组被误选为 busiest，
  阻止了真正的 misfit 迁移。
- **改动面**：`group_is_overloaded()`。
- **ABI**：无。
- **结论**：合入，本地 `f181620517e1`。已发布。

### 补丁 10 — `79443a7e9da3` Explicitly synchronize limits_changed flag

> **2026-11-09 实机核查：本补丁在本设备上不生效。**
> rodin 实际使用的调频器是联发科的 `cpufreq_sugov_ext` 模块
> （`/vendor/lib/modules/cpufreq_sugov_ext.ko`，vermagic
> `6.6.77-android15-8-g358a69b2ec0f-4k`），不是树内的 `schedutil`。
> 实测 `scaling_governor` 为 `sugov_ext`，且 `map_util_perf()` /
> `get_capacity_ref_freq()` 均未导出，模块无法调用。
> 因此这 24 行改动是死代码，**不得在 README 中宣称调频收益**。
> 保留原因：无副作用，且若将来切回 `schedutil` 即生效。

- **问题**：`sugov_should_update_freq()` 中清 `limits_changed` 与
  `cpufreq_driver_resolve_freq()` 读取策略上限之间缺少内存序约束。
  理论上可被重排，导致新的调频上限**长时间不生效**——CPU 卡在低频。
- **改动面**：`READ_ONCE`/`WRITE_ONCE` + `smp_mb()`/`smp_wmb()`。
- **ABI**：无。
- **结论**：合入。与上游 diff 完全一致（+24/−4）。
- **待办**：实机验证重负载下频率跟手性。

### 补丁 11 — `82d6e01a0699` Only update stats for allowed CPUs

- **问题**：`update_sg_wakeup_stats()` 用 `for_each_cpu()` 遍历整个调度组，
  把**亲和性不允许的 CPU** 的 idle 数也算进去。线程频繁 fork 时，
  调度器会选中一个实际拥挤的组，同时真正空闲的组被浪费。
- **改动面**：`for_each_cpu` → `for_each_cpu_and(..., p->cpus_ptr)`，一行。
- **ABI**：无。
- **结论**：合入。Android 上 HAL/cpuset 大量使用亲和性，收益可期。

### 补丁 12 — `4423af84b297` optimize PLACE_LAG when se->vlag is zero

- **问题**：`place_entity()` 中 `vlag == 0` 时，后续 `div_s64` 结果必然为 0，
  属纯浪费。
- **改动面**：条件加 `&& se->vlag`。
- **ABI**：无。
- **结论**：合入。唤醒/入队热路径省一次 64 位除法，语义等价。
- **注意**：上游配套的 `c70fc32f4443` 是修复 `6d71a9c61604` 引入的 WARN，
  我们不移植 `6d71a9c61604`，因此**不需要**它。

### 补丁 13 — `926475806606` Update overutilized detection

- **问题**：`cpu_overutilized()` 传入 `uclamp_rq_get(UCLAMP_MIN)`，但自
  `e5ed0550c04c` 后 `util_fits_cpu()` 在 `uclamp_min > capacity_orig_thermal`
  时返回 `-1`，而 `!(-1) == 0` 本就等同于"未过载"。
- **改动面**：删除一次 `uclamp_rq_get()` 调用，`uclamp_min` 改传 `0`。
- **ABI**：无。
- **等价性**：逐分支验证，返回 `-1` 与返回 `fits==1` 经 `!` 后均为 false，**行为完全等价**。
- **结论**：合入，纯热路径微优化（每次 overutilized 检查省一次函数调用）。

### 补丁 15 — `709f34f7c28d` net/sched: fq: add overflow bounds to quantum

- **问题**：`fq_init()` 用 `2 * psched_mtu()` 且无溢出检查。超大 MTU（如 dummy 设备）
  使乘法回绕为 0，`q->quantum == 0`，`fq_dequeue()` 在 qdisc 锁下**死循环**。
- **改动面**：`mtu = clamp_t(u32, psched_mtu(...), 1, 1 << 20)`，
  再 `min_t(u32, N * mtu, 1 << 20)`。
- **ABI**：无。
- **相关性**：本项目硬锁 FQ，且用户态可配置 MTU，故必须修。
- **结论**：合入（本地 `fd63409b669f`）。

### 补丁 16 — `efe8f86c0916` mm/migrate: report RCU-tasks quiescent states

- **问题**：`migrate_pages_batch()` 批量 unmap 期间 `cond_resched()` 在
  PREEMPTION 内核上是 no-op，而被动抢占不算 Tasks-RCU 静默态。
  长批次（如 kcompactd 迁移大量 folio）会成为 RCU-tasks holdout，
  导致 RCU 优雅期停滞数分钟，表现为整机卡死。
- **改动面**：一处 `cond_resched()` → `cond_resched_tasks_rcu_qs()`。
- **ABI**：无。
- **结论**：合入（本地 `4757542649af`）。内存压力下压缩/迁移场景直接受益。


## 来自 6.18 的候选（2026-11-08 审计）

背景：设备锁定在 GKI `android15-6.6` 世代，无法整体升级到 6.12/6.18
（KMI 世代不同，闭源模块无法跨世代加载）。因此只从新内核中**精选**可独立
回移、且不改结构体布局的改进。

### 已合入

#### `8e113df990c9` sched: idle: remove needless memory barrier

- `do_idle()` 的 `while (!need_resched())` 循环里有 `rmb()`。
- 来源是远古 x86 代码（`cpu_idle_map`/`pm_idle`），相关代码早已删除，
  该屏障已无任何需要排序的访问。
- arm64 上 `rmb()` 是 `dmb ishld`，是真实指令。**每次 CPU 进入 idle 都要执行**，
  是手机最高频的路径之一。
- 改动：删除 1 行。
- **结论**：合入。

#### `f90cc919f9e5` sched/balance: Skip unnecessary updates to idle load balancer's flags

- `kick_ilb()` 在请求的 flags 已全部置位时仍会执行 `atomic_fetch_or`，
  甚至发出 IPI。
- 改动：`atomic_fetch_or` 之前先读一次，若 `flags` 已全部置位则直接返回。
- 减少 idle load balance 路径上的原子 RMW 与 IPI。
- **结论**：合入。

### 已在树中（无需重复移植）

| 上游 | 内容 | 说明 |
|---|---|---|
| `50181c0cff31` | sched/pelt: 避免低估任务利用率 | 6.6 用 `dequeued` 而非 `enqueued`，已有等价实现 |
| `23c9519def98` | sched/uclamp: feec() 早退条件修正 | 树内已是 `!task_util_est(p) && p_util_min == 0` |

### 已排除

#### `570c8efd5eb7` sched/psi: Optimize psi_group_change() cpu_clock() usage

- **拒绝理由**：把 `seqcount_t seq` 移出 `struct psi_group_cpu`，
  并调整 `tasks[]` 对齐。**`psi_group_cpu` 在冻结 ABI 中**
  （`android/abi_gki_aarch64.stg` 可查到）。违反第 1 条硬约束。

#### `90ca9410dab2` sched/uclamp: Align uclamp and util_est

- **拒绝理由**：依赖 `p->se.sched_delayed` 与 `ENQUEUE_DELAYED`，
  这是 6.8 引入的 delayed dequeue 机制，6.6 不具备。

#### `d34e798094ca` sched/fair: Refactor can_migrate_task() to eliminate looping

- **拒绝理由**：依赖 `cpumask_first_and_and()`，6.6 无此辅助函数。
  自行补实现会扩大改动面，收益不足以抵消风险。

#### `82e9d0456e06` sched/fair: Avoid re-setting virtual deadline on migrations

- **拒绝理由**：需要 EEVDF `rel_deadline` 字段（`struct sched_entity`），
  与 `6d71a9c61604` 同源问题，破坏 KMI。

#### `2ae891b82695` sched: Reduce the default slice

- **拒绝理由**：本内核 `sysctl_sched_base_slice` 已调为 700us，
  低于上游默认 3ms，无需再降。

#### `872aa4de1888` sched/fair: Use READ_ONCE() to read sg->asym_prefer_cpu

- **暂缓**：属 KCSAN 数据竞争标注，对性能无实质影响。
  且本树 `update_sd_pick_busiest()` 的 `group_asym_packing` 分支结构与
  上游不同，需改写而非直接套用。

### 未采用的方向

- **EAS 能耗计算 O(N)→O(1)**：2026-02 提案，未进 mainline。
- **EAS push task 机制（6 补丁系列）**：改动面大，且引入新的调度路径。
- **sched_ext**：Android GKI 不启用，且与本设备无关。
- **NUMA 相关**：手机单节点，无意义。

---

## 已拒绝

### `CONFIG_READ_ONLY_THP_FOR_FS=y` — **导致实机变砖，已回退**

**事故记录（2026-11-08）**

这个选项看起来只是打开一个 THP 特性，实际上它会改变**冻结 ABI 结构体**的布局：

```c
struct address_space {
	...
	atomic_t		i_mmap_writable;
#ifdef CONFIG_READ_ONLY_THP_FOR_FS
	atomic_t		nr_thps;      /* ← 多出来的字段 */
#endif
	...
} __attribute__((aligned(sizeof(long)))) __randomize_layout;
```

`android/abi_gki_aarch64.stg` 里明确冻结了该结构体：

```
name: "address_space"
definition {
  bytesize: 240        ← 冻结大小
  16 member_id 条目
}
```

启用后变成 244/248 字节。闭源厂商模块按 240 字节编译，
所有字段偏移错位 → 开机过程踩内存 → **卡在品牌 logo 不动**。

**为什么内核没拦住**：`CONFIG_MODULE_FORCE_LOAD=y`，`try_to_force_load()`
无条件返回成功，CRC 不匹配只打 taint 标记，模块照常加载。

**教训**：Kconfig 选项可以改变结构体布局。启用任何新配置前，
必须用 `scripts/abi-guard.py` 比对类型大小。

**结论**：永久拒绝。

### 补丁 14 — MGLRU `lru_gen_use_mm()` 条件写入（暂缓）

- 语义等价性已逐分支验证，无 ABI 影响。
- 但来源是 **2026-11-05 的 RFC，尚未进入 mainline**。
- 在变砖事故后采取保守策略：只接受已合入 mainline/stable 的补丁。
- **结论**：暂缓，待上游合入后再评估。

### `6d71a9c61604` Fix EEVDF entity placement bug causing scheduling lag

- **收益**：修复 EEVDF 放置 bug，社区报告对 6.6 的性能回退有明显改善。
- **拒绝理由**：需要给 `struct sched_entity` 新增 `rel_deadline` 字段，
  并删除 `reweight_eevdf()` 改为 `place_entity()` 重入。
  **结构体布局改变 → KMI 破坏 → 闭源模块 ABI 错位。**
- **代价评估**：收益远小于"随机 panic"的风险。**永久拒绝**，除非换 KMI 世代。

### `c70fc32f4443` Adhere to place_entity() constraints

- **拒绝理由**：纯粹是 `6d71a9c61604` 的配套修复，母补丁不移植则无意义。

### `3167b620815c` Reject misfit pulls onto busy SMT siblings

- **拒绝理由**：依赖 `sched_smt_active()`。arm64（含 MT6897）无 SMT，
  该分支恒不执行，**零收益**。

### `aa436b021e50` Fix rate limit overflow

- **拒绝理由**：`rate_limit_us * NSEC_PER_USEC` 在 32 位 `unsigned long` 上溢出。
  arm64 的 `unsigned long` 为 64 位，**不会溢出**，修复无效。
- **备注**：若将来移植到 32 位平台需重新评估。

---

## 待评估

暂无。后续候选在审计后追加。

---

## 调研过的无效方向

| 方向 | 结论 |
|---|---|
| 整体 merge kernel.org 6.6.162 | 6876 个提交，会丢失 `ANDROID:` 补丁、破坏 vendor_hooks，且 AOSP 未推进。**否决** |
| `sched/fair: Add L2 cache awareness`（SIS_CACHE） | 十余个补丁的系列，改动面大、回归风险高。暂缓 |
| `schedutil` 频率参考 25% margin | 我们的树已包含 `e37617c8e53a`，与主线一致，无需改动 |
| EEVDF `PLACE_LAG` / `RUN_TO_PARITY` 改为 sysctl | 涉及 `sched_feat` 与用户可见接口，收益不确定。暂缓 |

---

## 暂缓 / 隔离的升级批次

### 2026-12-01 结论：`android15-6.6-lts` 6.6.162 及以后**不可用于本机**

整机死机回归已用实机四点对照定死，元凶是 **LTS `6.6.144 → 6.6.162/163`**：

| 组合 | 结果 |
|---|---|
| 6.6.144 + SuSFS v2.3.0 + BakaSU `7b65bde0` | 稳跑 36h+ |
| 6.6.162 + SuSFS v2.4.0 + BakaSU `57b2db60` | 开相机 20–40s 整机卡死 |
| 6.6.163 + SuSFS v2.4.0 + 旧 BakaSU `cac1e793`（零调试选项） | 开相机同样卡死 |
| **6.6.144 + SuSFS v2.4.0 + BakaSU `6a9851e0`** | **完全正常** |

- **SuSFS v2.4.0 与 BakaSU 均无责**，可以作为正式组件保留。
- **LTS 冻结在 6.6.144**；6.6.162/6.6.163 的完整历史保留在实验分支
  `exp/6.6.162-susfs24` / `exp/6.6.163-debug` / `exp/6.6.163-detect1`。
- 恢复 LTS 跟进的前置条件：先用 `exp/6.6.163-detect1` 那版「T1 基线 + 仅锁死检测器」
  内核抓到死机栈，把范围收窄到具体子系统，再考虑单步 6.6.145…6.6.163 合并。
- 详见 [`PROJECT-STATE.md`](PROJECT-STATE.md) §9.7。

### 附：一次自身造成的构建事故（2026-11-30，勿重复）

把 `DEBUG_ATOMIC_SLEEP` / `DEBUG_PREEMPT` / `DEBUG_LIST` / `DEBUG_OBJECTS{,_TIMERS,_WORK}`
一次性全开，配合本树 `panic_on_oops = 1` 与 `kernel/panic.c` 的 debug-capture v2
「panic 后立刻 emergency_restart」，任何厂商驱动的 `BUG()` 都变成无限重启 ——
该包实测**开不了机**。

规则：这四项不要与 `panic_on_oops` 同包堆叠；要开就一次只开一项，
且必须先确认同基线纯净配置能开机。另外 `PROVE_LOCKING` / `DEBUG_SPINLOCK` /
`DEBUG_MUTEXES` / `TRACE_IRQFLAGS` / `FUNCTION_TRACER` / `FUNCTION_GRAPH_TRACER`
会撑大冻结 ABI 类型（`task_struct`、`perf_event`、`module`、`spinlock_t`、`mutex`），
永久禁止开启。

---

## 6.6.163 LTS 升级批次（2026-12-07 合入主分支）

> 本批次的结论**取代**上面「2026-12-01 结论：`android15-6.6-lts` 6.6.162 及以后不可用于本机」
> 一节：当次归因（「元凶是 LTS 变更」）方向正确，但真正的原因是 LTS 变更**间接**触发的
> 厂商模块错配，见下面第 3 条。历史的四点对照数据保留，不删除。

### 1. `android15-6.6-lts` `75935bb82f02`（Linux 6.6.163）

- 合并提交 `352dea56ca96`（`base 487f6697b069` + `75935bb82f02`），6377 个文件、+198355/−94433。
- 合并冲突按「保留本仓库增强、取 LTS 新逻辑」原则逐个复核；`kernel/sched/` 的
  补丁 1–9/11/12/13/16/18/19、`net/sched/sch_fq.c` 补丁 15、BBRv3/FQ 与 MGLRU 硬锁全部保留。
- ABI：`docs/abi-baseline.json` 重新固化为实机验证构建（`6.6.163-403Forbidden-g28713455fa9d`，
  10813 个类型），`scripts/abi-guard.py` 对实机包 vmlinux 复核 **0 处非预期差异**；
  `--use-stg`（AOSP 冻结快照）仅剩 `lib/zstd` 已知的 3 个 `ZSTD_*` 类型差异，与 6.6.144 时一致。

### 2. `net/ipv4/tcp_bbr3_compat.h`：适配 6.6.163 的 3 参数 `__tcp_send_ack()`

- 提交 `33aae94747ae`。6.6.163 把 `__tcp_send_ack(struct sock *, u32 reason)` 改成
  `__tcp_send_ack(struct sock *, u32 reason, u32 priority)`（内核对 ACK 的 TSQ 记账）。
- BBRv3 兼容层是**自带的一份 TCP 栈**，只改调用点会破坏 TSQ 记账，因此适配到新原型并
  传入 BBRv3 自己的优先级语义；不改任何结构体布局或导出符号，ABI 未变。
- 审计结论：**合入**。影响面仅 `tcp_bbr3_compat.h`，`tcp_bbr3` 仍是默认拥塞控制。

### 3. `kernel/module/main.c`：装载期跳过厂商 `mkp`（根因，issue #17）

- 提交 `90a99d59242f`。这一条是 `6.6.162+`「开相机 20–40 秒整机卡死」的**真正根因与修复**。
- 归因链：`mkp.ko`（MediaTek Kernel Patch Protection，闭源）内嵌**原厂内核**的 fixmap
  窗口常量 → 从 6.6.162 起与本树不匹配 → 把 `swapper_pg_dir[259]` 写成物理地址字段为
  `2^39` 的描述符 → 首个大 vmalloc 使用者 CamX 在 `ffffffffc0000000` 触发 level-0 转换错误
  → 安全侧以 `FAR 0xfedcba9876543210` 的 dabt 复位整机。
- 上游同源分析：[`omajili-manbu/Xiaomi_Rodin_Kernel_Enhance#17`](https://github.com/omajili-manbu/Xiaomi_Rodin_Kernel_Enhance/issues/17)；
  该 blob 的常量无法从内核侧修正，且 MKP 的设计目的正是杀死 text/rodata 被改动的内核，
  而本树本来就刻意改动这些区域，所以唯一正确的策略是**不运行它**。
- 实现：把原来的 `rodin_skip_builtin_module()` 改写为返回跳过原因字符串的
  `rodin_skip_module_reason()`，`zram`/`zsmalloc`（已内建）与 `mkp` 在 `early_mod_check()`
  之后以 `err == 0` 直接 `goto free_copy`。**`insmod` 依然返回成功**
  （原厂首阶段装载器遇到任何失败都会中止整张装载列表），日志按模块给出准确原因。
- 审计结论：**合入**。仅 `kernel/module/main.c`，不改导出符号与结构体布局，ABI 未变。
  实机验证：跳过 `mkp` → 相机稳定、`6.6.163` 正常开机。

### 4. BakaSU 同步至 `ed3c9830`（`v4.2.0-rc3`，Version Code 35306）

- 提交 `28713455fa9d`。`kernel/` 与 `uapi/` 与上一版（`8b98ae91`）**逐字节一致**，
  两次提交之间只动了用户空间（`ksud` 的 susfs 链接回退、管理器 ProgressiveBlur）。
- 版本钉死：`KSU_LOCAL_VERSION = 4606`，`KSU_VERSION = 30000 + 4606 + 700 = 35306`，
  `KSU_COMMIT_SHA = ed3c9830`，`KSU_TAG_NAME = v4.2.0-rc3`；`-DKSU_NO_PREINIT` 重新落到
  `tools/code_generation/code_generation.mk`，`.github/scripts/ksu_susfs_compat.py` 通过。
- SuSFS 侧沿用 v2.4.0 并保留 `SUS_TYPE_HLIST` 的 `type_value` 键修复（`bf06cb0ce5b4`）。
- 审计结论：**合入**。

---

## 6.6.164 LTS 升级批次（2026-12-09 合入主分支）

> `mkp` 根因修复之后的**第一次常规升级**：LTS + 三个组件同时前进。
> 全程按 `AGENTS.md` §2.7 的流程走：上游 diff 审计 → 最小改动 → 本地构建 →
> ABI 校验（基线 + `--use-stg` 双跑）→ 实机验证 → 提交推送。

### 1. `android15-6.6-lts` `807d8c34a74f`（Linux 6.6.164）

- 合并提交 `52adee3dc567`（`bd18f1d06b67` + `807d8c34a74f`），982 个文件、+22310/−6612。
- 本批内容以驱动与 arm64 勘误为主：`CONFIG_ARM64_ERRATUM_2738461`、
  `CONFIG_ARM64_WORKAROUND_BROKEN_AMU_CORECNT` 随 6.6.164 进入生成的 `.config`
  （纯 arm64 代码路径开关，不碰冻结结构体）；ACK 同时新增 Android `wrapfd`
  子系统（`drivers/android/wrapfd.c` + `CONFIG_ANDROID_WRAPFD`）。
- ABI：与 6.6.163 实机基线相比共 **12 个类型**大小变化，逐个用 `pahole` 确认变化来自
  **上游新增字段**、且**全部不在冻结 ABI 内**（`.stg` 里根本没有这些顶层类型）：
  `acc_dev`、`acc_hid_dev`、`portmaster`（USB gadget/accessory）、
  `wrap_content`/`wrap_content_dmabuf`/`wrap_content_operations`/`wrap_ctx`
  （本批新增的 `wrapfd`）、`bpf_cpu_map_entry`、`dm_dev_internal`、`ovl_sb`、
  `swnode`、`vma_prepare`。例：`wrap_ctx` 新增 `struct list_head event_list`
  （64 → 80 字节），与本仓库补丁和配置无关。
- `--use-stg`（AOSP 冻结快照）复核：3329 个类型里仍只剩 `lib/zstd` 的 3 个
  `ZSTD_*` 已知差异，**无新增冻结 ABI 变化**。
- 基线按实机验证构建刷新为 `6.6.164-403Forbidden-gf384d135169c`（**10845** 个类型；
  比 6.6.163 的 10813 多出的是新子系统带来的新类型，不是既有类型改名）。
- 审计结论：**合入**。实机验证：正常开机、相机正常，用户确认无问题。

### 2. SuSFS 同步至 `d04eb3ae`（v2.4.0 沿用，提交 `284e86dfd09c`）

- 上游 `simonpunk/susfs4ksu` 分支 `gki-android15-6.6` 的 `d04eb3ae`（2026-12-08）。
  树内 uapi 头 `include/linux/susfs{,_def}.h` 与该提交**逐字节一致**，本次只动内核侧。
- **`SUS_TYPE_HLIST` 修复已由上游自己完成**（`4f03042`）：把 `u32 type_value` 存进
  `struct st_susfs_sus_type_hlist` 并在 bucket 遍历里比较。行为与本地的
  `bf06cb0ce5b4` 等价，**本地补丁因此退场**，`ci-guard.py` 的 SUSFS `type_value`
  闸门继续通过。
- `b41077f`「Fix wrong logic for isolated process」：`susfs_is_uid_allowed_for_sus_path()`
  不再把 `uid >= 90000`（隔离进程）视为允许，`sus_paths` 对隔离进程同样隐藏。
- `selinux_hide` / AVC 规则优化（`76117ca`）：`susfs_av_rule_hash()` 改为 xor/rol +
  murmur 收尾、`tclass` 用 `u32`、`SUS_AVD_ALLOWED_HLIST` 18 → 16 桶，且只在判重之后
  才 `kzalloc`（不再为了立刻释放而做一次 `GFP_ATOMIC` 分配）。
- **`symbol_hide` 改为编译期实现**（`58c8f25`/`39ca39c`/`e43c3c6`/`cb89482`）：
  `kernel/kallsyms.c` 撤回运行期 `/proc/kallsyms` 过滤（回到上游 GKI 代码），改由
  `scripts/kallsyms.c` 的 `--ksu-susfs-symbol-hide` 在构建时按前缀把符号从符号表剔除，
  `scripts/link-vmlinux.sh` 在 `CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS=y` 时传该参数。
- 审计结论：**合入**。BakaSU 侧无需改动（它没有该配置的内核侧使用者，且
  `sucompat`/`ksud_integration` 已用 `current_cred()`，不受上游 sucompat cred 泄漏修复影响）。
  四个文件均非 ABI（构建工具 / init 文本 / 静态 helper），ABI 双跑 0 处非预期差异。

### 3. NoMount `v2.3.1`（`6849f00`，驱动 `23`）内置（提交 `e4dbac6589f2`）

- 来源 `maxsteeel/nomount` 标签 `v2.3.1`（`dcd77d0`）+ 唯一一个内核侧修复
  `6849f00`「kernel: resolve virtual backing paths (#129)」：`nm_prepare_rule()` 现在把
  虚拟 backing inode 解包成它被创建时的 backing 路径，而不是直接拒绝规则，并对
  backing inode 做 NULL 检查。
- **ABI 影响为零**：`kernel/src/nomount.h`（`nm_payload`、`NM_CMD_*`、
  `NOMOUNT_BASE_VERSION "23"`）和整个 `userspace/` 与 `v2.3.1` 逐字节一致，所以
  v2.3.1 的 metamodule release 继续兼容；驱动只在 VFS 路径解析处注册 hook，
  **没有改任何结构体、没有改任何导出符号原型**，`--use-stg` 复核无变化。
- 落地：`fs/nomount/{nomount.c,nomount.h,Kconfig,Makefile,LICENSE}`，`fs/Makefile` 加
  `obj-$(CONFIG_NOMOUNT)`，`fs/Kconfig` 在 `endmenu` 前 source。`NOMOUNT` 是 tristate
  且**刻意不带 `default y`**，`arch/arm64/configs/gki_defconfig` 的 `CONFIG_NOMOUNT=y`
  是唯一真源。
- 闸门（`f384d135169c`）：`--pre-build` 校验 `fs/nomount/.upstream-meta` 四键齐全且
  `NOMOUNT_BASE_VERSION` 等于 `fs/nomount/nomount.h` 里的 `#define`；`--post-build`
  校验实际 `.config` 的 `CONFIG_NOMOUNT=y` 与 `vmlinux` 内的 nomount init/错误字符串，
  防止补丁在合并中丢失。
- 审计结论：**合入**。实机验证：`6.6.164 + NoMount v2.3.1` 正常开机，用户确认无问题。

### 4. CI/CD：统一成 6 个工作流的单链流水线（`a59d7659044e`）

- 原来 4 个各自定时、再用 `workflow_run` 串起来的同步会**每夜发 4 个 Release**，其中
  3 个是「只更新了一个组件」的半成品树。
- 现在唯一定时入口是 `nightly-pipeline.yml`（02:20 UTC+8）：
  `sync-lts → sync-bakasu → sync-susfs → sync-nomount → build-and-release`。四段同步
  严格串行、每段 `if: always()`，最后的 `build-kernel` **最多跑一次**，因此每个 Release
  都是四个组件的一致快照。
- `build-kernel.yml` 去掉 `schedule`/`workflow_run`，改为 `workflow_call` +
  `workflow_dispatch`，一次发布三个资产（AnyKernel3 内核包 + 同一提交的 manager APK +
  与树内驱动版本匹配的 NoMount metamodule zip），每个文件都给 SHA-256；Release 说明由
  `scripts/gen-release-notes.py` 生成（可选模型撰写的中文亮点 + 100% 确定性的
  组件/资产/marker 段，模型不可用时自动降级，永不阻塞发版）。
- 新增 `sync-susfs.yml`（改动的 `kernel_patches/*.patch` 会停下并开 review issue，
  不覆盖已合并的树）与 `sync-nomount.yml`（只在 master 的 `NOMOUNT_BASE_VERSION`
  等于最新已发布标签时跟进，内核永不越过已发布 metamodule 的协议版本）。
- `scripts/check-workflows.py` 升级为强制这套架构：只有编排器可带 `schedule`，5 个子
  工作流必须同时有 `workflow_dispatch` + `workflow_call`，同步链必须 `needs` +
  `if: always()`，构建必须 `needs` 全部四段，caller 必须 `secrets: inherit`。
- 本批次没有改动任何仍会影响内核产物的源码（`fs/nomount` 除外），`gki_defconfig`
  只多了 `CONFIG_NOMOUNT=y`。

---

## 第七批：2026-12-15 SuSFS 上游符号表同步（`d04eb3ae` → `d7351e7b`，Issue #1）

- 上游：`simonpunk/susfs4ksu@gki-android15-6.6` 提交 `d7351e7bafb92a4e4ada170c96311ddb7a9b1815`
  （`kernel & KernelSU: Sync with upstrea and update symbol list`）。因变动触及
  `kernel_patches/50_add_susfs_in_gki-android15-6.6.patch`，`sync-susfs.yml` 按设计
  拒绝自动覆写并创建 Issue #1。
- 人工审计结果：**零内核钩子改动、零冻结结构体改动**。`50_add_susfs_in_gki-android15-6.6.patch`
  仅修改宿主机构建工具 `scripts/kallsyms.c` 的编译期隐藏符号名单（520 → 564 项，
  新增 49 个 `susfs_*`/`ksu_*` 符号，移除 `g`/`g_watch` 等 5 个过短或过期名）；
  `fs/susfs.c` 仅将文件内静态变量 `g`/`g_watch` 改名为
  `susfs_fsnotify_group`/`susfs_watch_dir_data_media_0`（`KernelSU/10_enable_susfs_for_ksu.patch`
  仅面向原版 `tiann/KernelSU`，与本树 BakaSU 无关）。
- 验证：本地增量编译通过，`ci-guard.py --pre-build`（11/11）与 `--post-build`（5/5）
  全绿；`abi-guard.py --use-stg`（3264/3329）与基线比对（10,845/10,845）零差异；
  `.tmp_vmlinux.kallsyms2.S` 中残留 `susfs` 符号由 25 个降至 8 个。
- 审计结论：**合入**（同步更新 `fs/.susfs-upstream-sha` 至 `d7351e7b...`）。

---

## 第八批：2026-12-15 主线回移审计批次 8（6 个补丁）

基线与分支：从 `bsp-rodin-v-oss-bp`（`d3eadb1b9841`）新建
`test/6.6.164-backports`（不改动基线分支、不 push）。本节只追加记录，
不改动前七批内容。完整审计材料见 `.local/notes/backport-audit-20261215.md`
与交叉复核 `.local/notes/chatgpt-review-20261215.md`。

### 已合入的 6 个补丁

| # | 本地提交 | 上游提交 | 文件 | 适配说明 |
|---|----------|----------|------|----------|
| 1 | `ac87052e8c94` | `ca13678be3c2a07a903210d92c1ad8f4a9bf1c66` | `mm/vmscan.c` | `shrink_folio_list()` 中保持 `trace_android_vh_folio_trylock_set(folio)` 在 `try_to_unmap()` 之前不变；在其后对 dirty folio 立即 `try_to_unmap_flush_dirty()`，删除 `pageout()` 前的旧 flush 与 5 行注释。修复 stale writable TLB 数据损坏。 |
| 2 | `e4105f61f115` | `3cf41edc2067de9265f9f58b905317723c59a0c7` | `mm/vmscan.c` | `balance_pgdat()` 保留本地 `pgdat->kswapd_failures` 为普通 `int`（不转 `atomic_t`），条件改为 `if (!sc.nr_reclaimed && !boosted)`。避免 boosted reclaim 失败累加导致 kswapd 停止。 |
| 3 | `5dae341e9a61` | `526660b950a425b9d32798703b839e3c08cdf81b` | `mm/vmscan.c` | 适配本地 `try_to_inc_min_seq(struct lruvec *, bool can_swap)` 签名：新增 `seq_inc_flag`，在 `min_seq[type]++` 后置位，在两个 type 循环之后、`if (can_swap)` 合并逻辑之前，若未递增则直接返回 `success`（此时为 false）。 |
| 4 | `2e81681463a4` | `7ef28e8b81426375ddec0f1c1459767cc9b2df2c` | `mm/zsmalloc.c` | 适配 6.6 的 `pool->lock` / `struct page` / `class_stat_dec` / `cache_free_zspage(pool, zspage)` API：拆出 `__free_zspage_lockless()`；`zs_free()` 在锁内 `trylock_zspage` 成功后 `remove_zspage()` 并更新 `ZS_OBJS_ALLOCATED`，解锁后再释放页面并 `atomic_long_sub(pool->pages_allocated)`；失败仍 `kick_deferred_free()`；保留 `free_zspage()` 供 `zs_compact()` / `async_free_zspage()` 使用。不引入 `zpdesc`/per-class lock。 |
| 5 | `3c8fb0992f73` | `c8d7d8951baad1e88a285148ced25a6173a70c00` | `kernel/sched/fair.c` | `update_idle_cpu_scan()` 干净应用上游补丁：`y *= max(llc_weight, 32);` 并加 `y = min_t(u64, y, llc_weight);`，使小 LLC 系统按 32 CPU 规模放大 SIS_UTIL 扫描深度。 |
| 6 | `00296d1d157f` | `fcec2a198957e52f76519be369245cad73d02fb2` | `arch/arm64/lib/{memcmp,strcmp,strlen,strncmp,strnlen}.S` | 干净应用上游补丁，仅删除 `__AARCH64EB__` 大端死代码分支（共 +8/-163）。本地 `gki_defconfig` 未启用 `CONFIG_CPU_BIG_ENDIAN`；构建后对 5 个 `.o` 的 `llvm-objdump -d` 做前后比对，LE 指令逐行一致。 |

### 锁定约束与 ABI 校验

- `arch/arm64/configs/gki_defconfig` 未修改（未打开 DEBUG_SPINLOCK / PROVE_LOCKING / KASAN 等）。
- `android/abi_gki_aarch64.stg` 未修改，未改动任何冻结 GKI 结构体。
- 构建验证：`ci-guard.py --pre-build`、`ksu_susfs_compat.py`、`check-workflows.py`
  通过；增量构建 `Image Image.lz4` 成功且 `kernel.release` 无 `-dirty`；对
  `mm/vmscan.c`、`mm/zsmalloc.c`、`kernel/sched/fair.c`、`arch/arm64/lib/*.S`
  无新增编译告警。
- 构建后 `ci-guard.py --post-build`（5/5，含 `--use-stg`）与
  `scripts/abi-guard.py`（`.stg` 3264/3329，基线 10,845/10,845，0 差异）全部通过。

### ChatGPT 交叉复核结论

- 复核结论：`ca13678be3` / `3cf41edc20` / `526660b950` / `fcec2a1989` 为 PASS；
  `7ef28e8b81` 与 `c8d7d8951b` 为 WARN，需独立专项测试后合入。
- 采纳意见：
  - `ca13678be3`：保留 Android vendor hook 原有顺序，仅移动 flush；
  - `3cf41edc20`：保留普通 `int` 适配，不引入 `atomic_t`；
  - `526660b950`：按上游 `seq_inc_flag` 方案移植，不额外添加跨 type 不变量断言；
  - `7ef28e8b81`：保留“锁内摘除并更新对象统计、锁外释放页面并更新页面统计”两阶段，
    不合并回锁内；确认 `class` 为 `pool->size_class[]` 持久指针、`pages_per_zspage`
    不可变，锁外读取安全；`trylock_zspage` 保持页面锁协议；
  - `c8d7d8951b`：保留上游最小改动，后续需在设备上对调度延迟/待机能耗做 A/B 实测；
  - `fcec2a1989`：保留 5 个 `.S` 目标文件 LE 反汇编前后对比结果。
- 后续建议：按复核意见对 zram 并发读写/压缩迁移/设备销毁与 kswapd boost 场景做
  专项回归测试（测试配置应与发布配置分离，避免 debug/KASAN 影响功耗性能数据）。

### 已排除的 7 个候选（及原因）

1. `74d9aa0d8e98adde5a56e80ab68184244a97f66b` — **SKIP_OR_DEFER**：补丁明确
   只针对传统 active/inactive LRU，`reclaimable_anon_is_low()` 在
   `lru_gen_enabled()` 时直接返回 false；本树硬锁定 MGLRU（`CONFIG_LRU_GEN=y` +
   `CONFIG_LRU_GEN_ENABLED=y` 且拒绝关闭），且已有本地 Android vendor hook
   `trace_android_vh_can_reclaim_anon_pages` 覆盖该场景，实际为运行期 no-op。
2. `3865301dc58aec2ab77651bdbf1e55352f50a608` — **SKIP_OR_DEFER**：优化目标是传统
   LRU 的 `shrink_inactive_list()`/`shrink_active_list()` 与 `lru_note_cost_unlock_irq()`
   锁释放组合；本树 MGLRU eviction 不走这两个扫描入口，且上游后续 `7b9f4e5f8101`
   已整体重构该 API，单独改动 6.6 LRU 锁管理无收益。
3. `306170e7ea66d1f261b03ce5531f7b54f624e367` — **SKIP_OR_DEFER**：目标缺陷在
   `6cbdd9726fb5` 之后的新 MGLRU 代码（`lru_gen_folio_seq`/`folio_set_lru_refs`）；
   6.6.164 不存在这些结构，且本地 `evict_folios()` 已对 rejected folio 清除
   `LRU_REFS_MASK | LRU_REFS_FLAGS`，缺陷不存在。
4. `f7bf5cd5b5f2b13fe2361860880c4e214c08b440` — **CLEAN_PORT（已应用）**：已通过
   Android `android15-6.6-lts` 的 `310bde7082ad` 进入本树基线，
   `lookup_size_class()` 已存在，无需重复移植。
5. `9909b088b1f0b913aa318605544a38bbd25e9abf` — **SKIP_OR_DEFER**：依赖 per-class
   `class->lock` 拆分、`struct zpdesc` 全面转换与 64 位无锁 handle 编码链，6.6.164
   仍是旧 `struct page` + `pool->lock` + `OBJ_TAG_BITS`，非轻量回移，风险过大。
6. `59e88952a82706bb330063353964d8a2525c3428` — **SKIP_OR_DEFER**：依赖
   `9909b088b1` 与 `64bd0197ae0c` 的 `class->lock` 前置，无法独立成立。
7. `ec5ee5417b00278fa050b38d878b76f1365420fb` — **SKIP_OR_DEFER**：需要完整 7 提交
   RCU 系列（含 `736084507faa`/`fb5c815f12b5`/`60b54875bd0b`/`aaca360ebb04`/
   `942b3e8f3f3f`/`318606106c61`/`fde2b18817e4`）；其中前置 `fb5c815f12b5` 将冻结
   结构 `struct rcu_segcblist` 从 120B 扩为 152B，直接破坏
   `android/abi_gki_aarch64.stg`，且与 `CONFIG_RCU_LAZY=y`/`CONFIG_RCU_NOCB_CPU=y`
   路径强耦合，不可拆分为单项移植。

---

## 第九批：2026-12-15 主线回移审计批次 9（5 个补丁）

基线与分支：继续在测试分支 `test/6.6.164-backports`（接第八批尾提交
`f41aeb205674`）上逐项原子合入，不改动基线分支 `bsp-rodin-v-oss-bp`、不 push。
本节只追加记录，不改动前八批内容。完整审计材料见
`.local/notes/backport-audit-batch9-20261215.md` 与交叉复核
`.local/notes/chatgpt-review-batch9-20261215.md`。

### 已合入的 5 个补丁

| # | 本地提交 | 上游提交 | 文件 | 适配说明 |
|---|----------|----------|------|----------|
| 1 | `be14a28f6d67` | `103142868af5a61bc0399ebe71a4dca50d48ff43` | `mm/filemap.c` | `__filemap_add_folio()`：将 `!huge` 的 `NR_FILE_PAGES` / `NR_FILE_THPS` 统计从 `xas_lock_irq` 锁内移出至 `if (xas_error(&xas)) goto error;` 之后、`trace_mm_filemap_add_to_page_cache(folio);` 之前；因脱离锁保护且处于可抢占上下文，将 `__lruvec_stat_mod_folio()` 替换为 IRQ-safe 的 `lruvec_stat_mod_folio()`。 |
| 2 | `26f18ea1fcff` | `e1c345582c97` | `mm/filemap.c` | `filemap_get_read_batch()`：完全按上游修改，进入 `rcu_read_lock()` 前先检查 `if (index > max) return;`；循环内移除冗余 `xas.xa_index > max` 判断（保留 `xa_is_value(folio)` 与 `xas_retry()`）；在 `xas_advance(&xas, folio_next_index(folio) - 1);` 后新增 `if (xas.xa_index >= max) break;`。 |
| 3 | `623cefed0af3` | `32cd1afeca96076bf2408c61f552d98e3de94884` | `mm/filemap.c` | `filemap_get_folios_contig()`：适配 6.6.164 hugetlb 逻辑——在 `rcu_read_lock()` 前增加 `if (*start > end) return 0;`；循环条件移除 `xas.xa_index <= end`；在 `xas_advance(&xas, folio_next_index(folio) - 1);` 后增加 `if (xas.xa_index >= end) break;`；完整保留 6.6 原有 `!folio_batch_add()` 路径及 `update_start:` 路径中的 `folio_test_hugetlb(folio)` 步进与 `out:` 处的 `rcu_read_unlock()` 位置。 |
| 4 | `2b7e9c2eb646` | `a643a82e27eeb681cff6f8c1270eb565579d6157` | `mm/memory.c` | `set_pte_range()`：在 CoW 分支 `VM_BUG_ON_FOLIO(nr != 1, folio);` 之后、`folio_add_new_anon_rmap(folio, vma, addr, RMAP_EXCLUSIVE);` 之前，当 `mm_tlb_flush_pending(vma->vm_mm)` 为真时调用 `flush_tlb_page(vma, addr)`，消除并发 zap 延迟 TLB flush 导致的新旧页映射不一致风险。 |
| 5 | `3d5aae1c9086` | `fca59a2dd0b8ce55ad090707ec425d6d37b8b932` | `net/ipv4/tcp_input.c`, `net/ipv4/tcp_output.c` | 干净应用上游补丁：`tcp_set_xmit_timer()` 在调用 `tcp_schedule_loss_probe(sk, true)` 前增加 `!tcp_sk(sk)->packets_out ||` 短路检查，同时从 `tcp_schedule_loss_probe()` 内移除 `!tp->packets_out ||` 冗余判断（`tcp_write_xmit()` 在 `sent_pkts > 0` 时已保证 `packets_out > 0`）。 |

### 锁定约束与 ABI 校验

- `arch/arm64/configs/gki_defconfig` 未修改。
- `android/abi_gki_aarch64.stg` 未修改，未改动任何冻结 GKI 结构体。
- 构建验证：`ci-guard.py --pre-build`（11/11）、`ksu_susfs_compat.py`、`check-workflows.py`（6/6）通过；增量构建 `Image Image.lz4` 成功且 `kernel.release` 无 `-dirty`；对 `mm/filemap.c`、`mm/memory.c`、`net/ipv4/tcp_input.c`、`net/ipv4/tcp_output.c` 无新增编译告警。
- 构建后 `ci-guard.py --post-build`（5/5，含 `--use-stg` 3264/3329）与 `scripts/abi-guard.py`（基线比对 10,845/10,845，0 差异）全部通过。

### ChatGPT 交叉复核结论

- 复核结论：`103142868a` / `a643a82e27` / `fca59a2dd0` 为 PASS；`e1c345582c` / `32cd1afeca` 为 WARN（提示严格按上游索引边界适配并保留 6.6 hugetlb 处理）；`752a0d1d48` 为 **REJECT**。
- 采纳意见：
  - `103142868a`：确认 `folio` 锁与 page-cache 引用保证 `folio->mapping` / `folio_memcg` 生命周期安全，且统计必须位于 `xas_error(&xas)` 检查之后；使用 IRQ-safe `lruvec_stat_mod_folio()` 换取缩短 `xa_lock` 临界区。
  - `e1c345582c` 与 `32cd1afeca`：保留 `xas_retry()` 路径并在 `xas_advance()` 之后判定 `>= max` / `>= end`；`filemap_get_folios_contig()` 严格保留 6.6 `folio_test_hugetlb(folio)` 步进与现有 RCU 临界区结构。
  - `a643a82e27`：保留在 `folio_add_new_anon_rmap()` 之前 flush，避免在 PTL 下出现 stale TLB 窗口。
  - `fca59a2dd0`：仅在 `tcp_set_xmit_timer()` 保留外部 `packets_out` 判空，不修改 `tcp_write_xmit()`。
  - `752a0d1d48`：采纳 REJECT 意见，不单独合入。

### 已排除的 2 个候选（及原因）

1. `0e05a469c29400eb6e35448ce7318581688a1806` — **ALREADY_APPLIED（no-op）**：其核心改动（costly `__GFP_NORETRY` 清除 `__GFP_DIRECT_RECLAIM`）已通过 Android LTS  cherry-pick `cf9e8e1ae904365e99f8493bf99c308eab573738` 进入本树基线（6.6.164 不存在 `defrag_mode`），无需重复合入。
2. `752a0d1d483e9479f5c59519256fd190139d0b39` — **REJECT / SKIP_OR_DEFER**：仅针对 `flush_tlb_page()` 硬编码 level 3 TTL hint 在上游已被确认存在回归（`b7d9d2e3a8ab`："arm64: mm: __ptep_set_access_flags must hint correct TTL"，hugetlb/THP 路径通过 `pmdp_set_access_flags()` -> `__ptep_set_access_flags()` -> `__flush_tlb_page()` 传入 PMD/PUD 页表项导致 `check_hugetlb_options` 死锁）；同时 6.6.164 缺乏上游新 TLB API（`__do_flush_tlb_range`/`TLBF_*`），单独回移存在真实回归风险，予以排除。

---

## 第十批：2026-12-28 Droidspaces GKI 容器支持适配与 Kbuild 修复

基线：`bsp-rodin-v-oss-bp` @ `32da0d4dfb36`（Linux `6.6.166` + BakaSU `177b0144` / `35354` + SuSFS `v2.4.0` `d7351e7b` + NoMount `v2.4.0` `cd1cc931`）。本节只追加记录，不改动前九批内容。

### 1. Droidspaces GKI 适配

参考规范：`ravindu644/Droidspaces-OSS` 的 `Documentation/Kernel-Configuration.md` 及 `GKI/below-kernel-6.12/`。

- **`include/linux/sched.h`**：按 `001.GKI-below-6.12-fix_sysvipc_kabi_6_7_8.patch` 将 `#ifdef CONFIG_SYSVIPC` 下的 `struct sysv_sem sysvsem`（8 B）与 `struct sysv_shm sysvshm`（16 B）迁入 `ANDROID_KABI_USE(6, ...)` 与 `_ANDROID_KABI_REPLACE(ANDROID_KABI_RESERVE(7); ANDROID_KABI_RESERVE(8), ...)`。经 `pahole` 验证 `nameidata`（2112）→ `last_switch_count`（2120）零移位、`sysvsem` 位于 `3616`、`sysvshm` 位于 `3624`、`task_struct` 总尺寸保持 `4800 B`。Linux `6.6` 已移除 `struct user_struct::mq_bytes`，无需 `002` 补丁。
- **`arch/arm64/configs/gki_defconfig`**：启用 18 项配置：
  - IPC / Namespaces：`CONFIG_SYSVIPC=y`、`CONFIG_POSIX_MQUEUE=y`、`CONFIG_PID_NS=y`、`CONFIG_IPC_NS=y`、`CONFIG_USER_NS=y`
  - Hardware / tmpfs：`CONFIG_DEVTMPFS=y`、`CONFIG_TMPFS_POSIX_ACL=y`、`CONFIG_TMPFS_XATTR=y`
  - Networking（NAT / IPv6 NAT / Macvlan / UFW / Fail2Ban）：`CONFIG_NETFILTER_XT_MATCH_ADDRTYPE=y`、`CONFIG_IP6_NF_NAT=y`、`CONFIG_IP6_NF_TARGET_MASQUERADE=y`、`CONFIG_MACVLAN=y`、`CONFIG_NETFILTER_XT_TARGET_LOG=y`、`CONFIG_NETFILTER_XT_MATCH_RECENT=y`、`CONFIG_IP_SET=y`、`CONFIG_IP_SET_HASH_IP=y`、`CONFIG_IP_SET_HASH_NET=y`、`CONFIG_NETFILTER_XT_SET=y`
- **刻意保持关闭（及原因）**：
  - `CONFIG_CFS_BANDWIDTH`：破坏冻结 GKI ABI 且无 kABI 槽位兜底。
  - `CONFIG_CGROUP_PIDS`：同上，破坏冻结 GKI ABI。
  - `CONFIG_CGROUP_DEVICE`：可选且未开启。
  - `CONFIG_DEVTMPFS_MOUNT`：避免内核在 Android `init` 之前抢先挂载 `/dev`。

### 2. BakaSU `Kbuild` 重复 `git` 查询修复与门禁加固

- **`drivers/kernelsu/Kbuild`**：移除 `0c69edc0fedb` 从上游带入、位于 `KSU_VERSION :=` 之后（`ifeq ($(LOCAL_GIT_EXISTS),1)` 保护之外）的 6 行无条件 `git` 查询块，修复 `KSU_VERSION_FULL` 被内核仓库 tag/sha/dirty 覆盖的问题。
- **`.github/scripts/ksu_pin_version.py`**：同步追加剥离该重复块的逻辑，防止后续 `sync-resukisu` 再次引入。
- **`scripts/ci-guard.py`**：新增 `check_droidspaces_kabi()`（校验 `sysvsem`/`sysvshm` 留在 kABI 6..8）、6 项核心 Droidspaces 必选配置与 3 项禁用配置（`CONFIG_CFS_BANDWIDTH`、`CONFIG_CGROUP_PIDS`、`CONFIG_DEVTMPFS_MOUNT`），并在 `check_ksu_pin()` 中拒绝 `KSU_VERSION :=` 之后的无条件 `$(shell ...)` 覆写。

### 3. 构建、ABI 与实机验证

- 全量构建：`6.6.166-403Forbidden-g32da0d4dfb36-dirty`，0 警告，`Image @0x38 = ARMd`、`Image.lz4 @0x00 = 02 21 4c 18`。
- `vmlinux.symvers` 与已验证 `6.6.165` 对比（共有 `16,827` 符号）：仅 `45` 个上游 `6.6.165 -> 6.6.166` 符号变化（44 个 `nvme_*` + 1 个 `__xfrm_decode_session`），Droidspaces 改动引入的 CRC 变化数为 **0**；6 个本地缓存闭源 MTK `.ko` 的 `kmi-crc-check.py` 结果与 `6.6.165` 零新增差异。
- ABI：`scripts/abi-guard.py --use-stg` **`3264/3329`** 通过（仅 3 个既有 `ZSTD_*` 差异）；本地基线 `docs/abi-baseline.json` 已刷新为 **`10,961`** 类型（`10961/10961` 匹配）。
- 实机检查（`Droidspaces v7.6.0`）：**`[MUST HAVE] 10/10`**、**`[RECOMMENDED] 11/11`**、**`[OPTIONAL] 13/15`**（exit code 0，仅刻意关闭的 `CFS_BANDWIDTH` 与 `CGROUP_PIDS` 提示跳过）。
- 归档回退包：`.local/rollback/1-FLASH-kernel-6.6.166-Droidspaces-NoMount240-SuSFS-d7351e7b-BakaSU35354.zip`（SHA-256：`19b61aaad0a805b1572b1ca6af434a7e9aa26aaf7e9a8b30ed59c89e77e0ff7d`）。

---

## 第十一批：2026-12-29 SuSFS 上游 `94986ea8` 审计与移植（Issue #2）

基线：`bsp-rodin-v-oss-bp` @ `4e236119bfe2`（Linux `6.6.166` + Droidspaces GKI + BakaSU `177b0144`/`35354` + NoMount `v2.4.1` `76dd5490`）。本节只追加记录，不改动前十批内容。

### 审计范围

`simonpunk/susfs4ksu@gki-android15-6.6` `d7351e7b..94986ea8`（共 4 个提交）：
- `08345608` / `5391c3b9` / `07b2a144`：仅修改 `kernel_patches/KernelSU/10_enable_susfs_for_ksu.patch`（针对上游 `tiann/KernelSU`，本树采用原生适配的 BakaSU，不适用）。
- `94986ea8`：`kernel_patches/fs/susfs.c` 与 `kernel_patches/include/linux/susfs*.h` 均**零改动**；`kernel_patches/50_add_susfs_in_gki-android15-6.6.patch` 仅改动 1 个文件 `security/selinux/selinuxfs.c` 的 `sel_open_handle_status()`，将 `fake_status` 读取加上 `READ_ONCE()` / `WRITE_ONCE()`。

### 本树移植细节

- **`security/selinux/selinuxfs.c` (`sel_open_handle_status`)**：
  - 将 `void *data = fake_status; if (data) { filp->private_data = data; ... }` 更新为单次原子读取 `void *data = READ_ONCE(fake_status); if (data) { WRITE_ONCE(filp->private_data, data); ... }`（相比上游 `if (READ_ONCE(fake_status)) { WRITE_ONCE(filp->private_data, fake_status); }` 避免了对 `fake_status` 的重复读取）；
  - 将 `if (!fake_status)` 更新为 `if (!READ_ONCE(fake_status))`，与上游一致。
- **`fs/.susfs-upstream-sha`**：推进至 `94986ea8c162e4ca55ca4be5f4853446cf66e257`。
- **ABI / 结构体影响**：零结构体改动、零导出符号变更。

