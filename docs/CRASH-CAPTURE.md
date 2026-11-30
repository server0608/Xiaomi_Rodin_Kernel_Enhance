# 死机抓栈内核（crash-capture v4）

> 分支：`exp/6.6.163-debug`
> 基线：`6.6.163` + SUSFS **v2.4.0** + BakaSU **6a9851e0**（KSU_VERSION **35292**）

## 1. 这个内核是为了解决什么

在 `6.6.162/6.6.163 + SUSFS v2.4.0` 上有两个**同时成立**的观测盲区，
导致整机卡死时内核一条有用日志都没留下：

| 盲区 | 事实 | 本内核的修正 |
|---|---|---|
| 检测器全灭 | bootloader cmdline 带 `nosoftlockup`，运行时 `/proc/sys/kernel/watchdog` 读回 `0`，无法从用户态重新打开；`CONFIG_HARDLOCKUP_DETECTOR` 未编入；`hung_task` 超时 120s 比「卡死→看门狗复位」的约 160s 窗口还长 | 忽略 `nosoftlockup`；编入 hard lockup 检测器（arm64 无 PMU NMI 支持时自动退化为 **buddy** 方案）；`hung_task` 30s |
| 采集没追上 | 旧抓取脚本用 `cat /dev/kmsg`，从 ring buffer 最旧一条开始倒灌，断联时只传到 `up=96s`，死机前最后 114 秒（`up=96s → 210s`）一行都没出来 | 改用 `dmesg -w` 流式读取（见 `capture-crash.sh`） |

## 2. 开了哪些检测功能，以及为什么

| 选项 | 作用 |
|---|---|
| `CONFIG_HARDLOCKUP_DETECTOR=y`<br>`CONFIG_BOOTPARAM_HARDLOCKUP_PANIC=y` | 关中断死循环（"硬锁死"）——唯一能抓住「整机静默、看门狗复位」形态的检测器。arm64 本配置下走 **buddy** 变体：每个 CPU 用 softlockup 的 hrtimer 确认下一个 CPU 的计数器是否还在增长 |
| `CONFIG_BOOTPARAM_SOFTLOCKUP_PANIC=y`<br>`sysctl_softlockup_all_cpu_backtrace = 1` | 单核在内核态长时间不让出 CPU（中断仍开）——对应「可运行态 livelock」。触发时**先打印全部 CPU 的栈**再 panic |
| `CONFIG_DEFAULT_HUNG_TASK_TIMEOUT=30`<br>`CONFIG_BOOTPARAM_HUNG_TASK_PANIC=y`<br>`hung_task_all_cpu_backtrace = 1` | `D` 态卡死（锁等待、IO 卡死）。30s 是为了落在看门狗复位窗口之内 |
| `CONFIG_RCU_CPU_STALL_TIMEOUT=10`<br>`CONFIG_RCU_CPU_STALL_CPUTIME=y` | CPU 不再上报 RCU 静止态。本树 `sysctl_panic_on_rcu_stall` 默认已是 **1**，所以 stall 会直接 panic |
| `CONFIG_DEBUG_ATOMIC_SLEEP=y` | 在原子上下文睡眠（最经典的"卡死但无 panic"根因） |
| `CONFIG_DEBUG_PREEMPT=y` | preempt_count / 中断状态不平衡 |
| `CONFIG_DEBUG_LIST=y` | 链表损坏（SUSFS v2.4.0 的 `watch_one_dir()` 双 `path_put()` 会打坏 dentry/mount 链表） |
| `CONFIG_DEBUG_OBJECTS{,_TIMERS,_WORK}=y` | timer / work 的重复初始化、重复入队、使用中释放 |
| `panic_print = PANIC_PRINT_TASK_INFO`<br>`panic_timeout = 3`（本树已有） | panic 时打印全部任务状态；并且本树的 `debug-capture v2` 会在 `kmsg_dump()` **之后、vendor AEE/mrdump notifier 之前** warm reboot，避免厂商 dump 进程把机器彻底挂死、把 pstore 一起带走 |

### 刻意**不开**的选项（重要）

`CONFIG_PROVE_LOCKING` / `CONFIG_LOCKDEP` / `CONFIG_DEBUG_SPINLOCK` /
`CONFIG_DEBUG_MUTEXES` / `CONFIG_TRACE_IRQFLAGS`（IRQSOFF/PREEMPT tracer 需要）/
`CONFIG_FUNCTION_TRACER` / `CONFIG_FUNCTION_GRAPH_TRACER`
**全部没有开**，因为它们会改变冻结 ABI 的结构体布局：

| 选项 | 被改动的结构体（实测） |
|---|---|
| `DEBUG_SPINLOCK` | `spinlock_t` 内嵌 owner 信息 |
| `PROVE_LOCKING` | `spinlock_t` / `struct mutex` / `struct wait_queue_head` 增加 `lockdep_map` |
| `TRACE_IRQFLAGS` | `struct task_struct` 增加 `irq_events` / `hardirq_enable_ip` 等 |
| `FUNCTION_GRAPH_TRACER` | **`struct task_struct` +64**（`curr_ret_stack` / `ret_stack` / `ftrace_timestamp` / `trace_overrun` / `tracing_graph_pause`） |
| `FUNCTION_TRACER` | **`struct perf_event` +216**（内嵌 `struct ftrace_ops`）、**`struct module` +64** |

本机 274 个 `/vendor/lib/modules/*.ko` 都是针对冻结布局预编译的，
且 `CONFIG_MODULE_FORCE_LOAD=y` 让内核**不会**拒绝 CRC 不匹配的模块，
所以这些选项会让所有厂商模块字段偏移错位 → 开机就崩，得到的结论毫无意义。

`CONFIG_DEBUG_ATOMIC_SLEEP` / `DEBUG_PREEMPT` / `DEBUG_LIST` / `DEBUG_OBJECTS*`
均为**不改布局**的选项，可以安全开启
（构建脚本会跑 `scripts/abi-guard.py` 复核 10,815 个冻结类型；
本轮已实测：开了 `FUNCTION_TRACER` 后 `struct task_struct` 从 4800 变成 4864，
被 `abi-guard.py` 拦下，所以最终产物里这两个选项都不在）。

## 3. 配套组件

| 组件 | 版本 | 说明 |
|---|---|---|
| 内核 | `6.6.163` | AOSP `android15-6.6-lts` `75935bb82f02` 合并 |
| SUSFS | `v2.4.0`（`f98f082`） | 未降级、未打补丁（先抓崩溃，再谈修复） |
| BakaSU | `6a9851e0`（`v4.2.0-rc3`，`KSU_LOCAL_VERSION 4592`） | `KSU_VERSION = 30000 + 4592 + 700 = 35292` |
| 管理器 APK | `BakaSU_v4.2.0-rc3_35292-arm64-v8a-release.apk` | sha256 `e66aa414f2b9b472be6ac594e67fd36f72989533ec7cab86b970f22fc94ea94e` |
| preinit runner | 禁用 | `-DKSU_NO_PREINIT` 保持，见 `AGENTS.md` |

## 4. 刷入与验证

```bash
# 1. 刷内核（AnyKernel3）
adb reboot bootloader && fastboot flash boot <zip 里的 Image> ...   # 或用你惯用的 AK3 流程

# 2. 开机后确认检测器真的 armed（这是上一轮唯一没做到的事）
adb shell su -c 'cat /proc/sys/kernel/watchdog'            # 期望 1，不能是 0
adb shell su -c 'cat /proc/sys/kernel/watchdog_thresh'     # 期望 10
adb shell su -c 'cat /proc/sys/kernel/softlockup_panic'    # 期望 1
adb shell su -c 'cat /proc/sys/kernel/hung_task_panic'     # 期望 1
adb shell su -c 'cat /proc/sys/kernel/panic_on_rcu_stall'  # 期望 1
adb shell su -c 'cat /proc/sys/kernel/hung_task_timeout_secs'  # 期望 30
adb shell su -c 'dmesg | grep -i "crash-capture-v4"'       # 应看到忽略 nosoftlockup 的提示
```

如果 `watchdog` 仍然是 `0`，说明 patch 没进去或另有 cmdline 参数
（`nowatchdog`），此时用 `nowatchdog` 之外的路径也打不开，需要回来看源码。

## 5. 需要更细的打点时怎么办

`FUNCTION_TRACER` 会撑大 `struct perf_event` / `struct module`，
`FUNCTION_GRAPH_TRACER` 会撑大 `struct task_struct`，两者都被 ABI guard 拦下，
所以**本内核里没有可用的 function/ftrace 打点**（`CONFIG_FTRACE` 本身在基线配置里，
但 `current_tracer` 只能选 `nop`）。

如果确实需要函数级打点，请另开一个「专用诊断内核」，并且只在一个**干净的
测试机/可恢复环境**里刷——那个构建会把 274 个厂商模块的字段偏移全部打乱，
不具备日常可用性。

本内核的信息来源改为：lockup / hung_task / RCU stall 三套检测器的
**全 CPU 栈回溯** + 本树已有的 `debug-capture` 补丁（EL0 SIGILL 打点、
panic 前 pstore dump、vendor notifier 前 warm reboot）。

## 6. 抓取流程

```bash
# 开始采集（会先捞上一轮残留，再核对检测器状态，然后 dmesg -w 流式抓）
/home/server0608/kernel-diag/capture-crash.sh /home/server0608/kernel-diag/dbg1

# 复现：打开相机 / 静置待机
# 手机应该会自己 panic 然后 warm reboot（而不是被 MTK 看门狗冷复位）

# 重启后停止
/home/server0608/kernel-diag/capture-crash.sh /home/server0608/kernel-diag/dbg1 stop

# 再跑一次，把新的 pstore 捞下来
/home/server0608/kernel-diag/capture-crash.sh /home/server0608/kernel-diag/dbg2 stop
```

产物：

| 文件 | 内容 |
|---|---|
| `previous-boot.log` | 上一轮的 `/sys/fs/pstore/*`、`/proc/last_kmsg`、AEE 残留 |
| `detectors.log` | cmdline + 全部检测器 sysctl + pstore 后端 |
| `kmsg-live.log` | `dmesg -w` 实时流（**关键**：不再漏掉死机前的日志） |
| `heartbeat.log` | 每 2s 的 uptime / load / memfree / swapfree / procs_blocked / maxT |
| `post-pstore.log` | 重启后再捞一次的 pstore |

## 7. 判读要点

1. `heartbeat.log` 里最后一行的 `procs_blocked` 与 `maxT`：
   - `procs_blocked=0` 且 `maxT` 冲到 90°C+ → 偏向**可运行态 livelock / 关中断死循环**（softlockup/hardlockup 应该能抓到）
   - `procs_blocked>0` → 偏向**锁等待**（hung_task 30s 应该能抓到）
2. `kmsg-live.log` 尾部应出现下面之一：
   - `Watchdog detected hard LOCKUP on cpu N` + 全 CPU 栈
   - `BUG: soft lockup - CPU#N stuck for 10s!` + `NMI backtrace for cpu N`
   - `INFO: task X:Y blocked for more than 30 seconds`
   - `rcu: INFO: rcu_preempt detected stalls on CPUs/tasks`
   - `list_del corruption` / `ODEBUG: ...` / `BUG: sleeping function called from invalid context`
3. 拿到栈之后，对照
   [`PROJECT-STATE.md`](PROJECT-STATE.md) §9.7 的两条嫌疑线定位：
   - 栈落在 `do_page_fault` / `handle_mm_fault` / `per-vma lock` → 嫌疑线 A
   - 栈落在 `fs/susfs.c` / `fs/namespace.c` / `fs/notify/*` / `selinuxfs.c` → 嫌疑线 B
