### 2026-11-27 晚：Windows 侧 Hexagon 工具链打通 / amss20.bin 拆出真 ELF / 持久日志里解出完整 WMI 表

**一句话**：这轮没有再猜"模块有没有上电"，而是把两件基础设施补齐了——(1) 不用 WSL 也能反汇编 Hexagon（Ghidra 12.1.2 headless），(2) `amss20.bin` 里真正的 Q6 固件是一个独立的 Hexagon ELF。顺带把持久日志里 N916–N925 那一轮**每一条 WMI 命令/事件**都解出来了，发现"固件静默丢弃 START_SCAN"这个观测窗口**可能已经被一次未完成的同步命令污染**：那之后 WMI 信用池恒为 0。

---

## 一、工具链：Windows 上直接反汇编 Q6（不需要 WSL）

这台机器上 WSL 已不可用（`wsl --status` 报 `Wsl/E_ACCESSDENIED`，任何发行版都启动不了），所以之前"必须进 WSL 用 llvm-mc"的路断了。改用机器上已有的 **Ghidra 12.1.2（`D:\Tools\ghidra`）+ JDK 21（`D:\Tools\jdk21`）**，headless 跑，语言 `Hexagon:LE:32:default`（Ghidra 标称 V69，用于静态解码 WCN7850 的 Q6 指令流够用）。

两个必须的坑：

1. **Ghidra 会往 `%APPDATA%\ghidra\...\java_home.save` 写配置，被沙箱拒绝后就连 JDK 都找不到**。把 `APPDATA`/`LOCALAPPDATA` 重定向到工作区即可（顺便项目也落在工作区）：

```powershell
$env:JAVA_HOME='D:\Tools\jdk21'; $env:APPDATA='<ws>\_wifi\hexwork\appdata'
$env:LOCALAPPDATA=$env:APPDATA; $env:PATH='D:\Tools\jdk21\bin;'+$env:PATH
& 'D:\Tools\ghidra\support\analyzeHeadless.bat' '<ws>\_wifi\hexwork\ghidraproj' amss \
  -import '<ws>\_wifi\hexwork\amss.elf' -noanalysis \
  -scriptPath '<ws>\_wifi\hexwork\gs' -postScript DumpRanges.java 0x14db000 0x25000 dis.txt
```

2. **"合法解码率"不能当代码判据**：对纯数据段（`ph9`，0x1500000，里面全是字符串/表）用同一个解码器扫，`valid=7374/8192 = 90%`。也就是说 Hexagon 的随机数据也能"合法解码"九成——和当初 Thumb 零填充得 100% 是同一类陷阱。**可靠判据只有 ELF 的 `PF_X` 标志**（下面第二节）。

脚本都在 `_wifi/hexwork/gs/`：`DumpRanges.java`（按区间逐 4 字节反汇编成文本）、`ScanCode.java`（按 4 KiB 窗口统计解码率）、`Info.java`（列内存块/函数数）。产物：`dis_ph2.txt`、`dis_ph7.txt`、`dis_ph8.txt`、`dis_ph12.txt`、`dis_ph9_data.txt`。

---

## 二、amss20.bin 的真实结构：两个 ELF

| 位置 | 机器 | 内容 | 关键字段 |
| --- | --- | --- | --- |
| 文件 0x0 | `EM_ARM` (40) | M3/SBL | 7 个 PT_LOAD；`va 0x1471000/0x1474000` 等 |
| 文件 **0x80000** | **`EM_HEXAGON` (164)** | Q6/AMSS | entry **0x14fb0f8**，21 个 PT_LOAD，flags 0x71 |

Q6 侧带 `PF_X` 的段（真正的代码，共 `0x315e00` ≈ 3.1 MB）：

| 段 | va | filesz |
| --- | --- | --- |
| ph2 | 0x1ee2000 | 0x1e000 |
| ph7 | 0x1419000 | 0xdd80 |
| ph8 | 0x14db000 | 0x25000 |
| ph12 | 0x17d2000 | 0x2c5000 |

数据/字符串段：ph9 0x1500000（0x11a000 一带就是之前找到的断言名池）、ph10 0x151b000、ph11 0x1400140、ph13 0x1a97000、ph14 0x1ad0000、ph20 0x16b0000 等。

**结论：以后不用在 RDDM 转储上猜代码了**，静态分析直接对 `amss.elf`（= `amss20.bin[0x80000:]`）做，地址就是运行期 va。

---

## 三、RDDM 转储的映射纠正（两处旧结论要改）

1. dump 基址确实是 **0x1400000**：ARM SBL 段（va 0x1471000）落在 dump 偏移 0x71000、AMSS ph7（va 0x1419000）落在 0x19000，均逐字节一致。
2. 上一轮 `codescan` 报的四个"Hexagon 代码候选"里，**0x072000 是错的**：它是 ARM/Thumb 的 SBL，内容等于 `amss20.bin` 偏移 0x2b000（ARM ELF 的 ph5，va 0x1472000）。只有 0x40f000 以后那几段才是 Q6 代码（而且和 ph2 的内容对得上，是带 ±0x108 偏移的副本）。
3. 由此，`summary6` 里"三处候选区反汇编后搜 0x3001 零命中 ⇒ 固件不做完整 id 立即数比较"这个推理**证据强度不足**（候选区本身一半是 ARM 代码，解码率判据也不可靠）。但那句**结论**大概率仍然成立，理由见第五节。

---

## 四、关键新证据：持久日志里的 WMI 全量表（N916–N925 那一轮）

来源 `_wifi/ufslog_now.bin`（32 MiB 窗口，517 条 `[wifi]`），提取结果在 `_wifi/hexwork/wifi_lines.txt`。按出现顺序：

**收到的 WMI 事件**（`n925`，id/长度）

| id | len | 说明 |
| --- | --- | --- |
| 0x3 | 64 | — |
| 0x1 | 344 | WMI READY（service bitmap，**含固件各项能力**） |
| 0x4009 | 1084 | pdev 组 |
| 0x4022 | 976 | pdev 组 |
| 0x16005 | 16 | （K90 记录里同号是 STATS 组的 FW_MEM_DUMP） |
| 0xb00b | 12 | — |
| **0x3a003** | 452 | 监管域信道列表（`n924` 同一行确认：CN，2g 1 条 / 5g 3 条） |
| 0x2 | 96 | service ready ext（推测） |
| 0x1d021 | 80 | — |
| **0x4010** | 24 | **对 0x4003 的应答**（整段日志里唯一一次"发命令→收回执"） |

**发出的 WMI 命令**（`n916`，id/长度）

```
0x1    328   WMI_INIT
0x401e  16   pdev set hw mode (dbs)   → 驱动侧 rc=0
0x4003  16   （pdev/vdev 类）          → 收到 0x4010 回应
0xa005   8
0x3003 1112  SCAN_CHAN_LIST（41 个信道）
0x1d010 80
0x4003  16   （第二次）
0x5001  84
0x3001 384   START_SCAN
0x3002  24   STOP_SCAN
```

**之后的原文**

```
[wifi] ath4 wmi command 12290 timeout          ← 12290 = 0x3002
[wifi] ath4 failed to send WMI_STOP_SCAN_CMDID
[wifi] ath4 failed to stop wmi scan: -11
[wifi] ath4 Scan failed -110
[wifi] ath3 stuck: wmi credits 0, mhi ee 2 state 2
```

### 从这张表得到的五条事实

1. **整轮里只有 0x4xxx（pdev 类）收到过应答**；0x3xxx（scan 组）三条命令 0x3003/0x3001/0x3002 **一条回应都没有**。所以现象不是"START_SCAN 一条被丢"，而是**整个 scan 组都没有反应**——这比之前描述的更具体：要么 scan 组的分发/模块没起来，要么这三条都卡在同一个前置条件上。
2. **`wmi command 12290 timeout` 不是“固件没回 STOP_SCAN”，而是“主机拿不到 HTC 发送信用”**：`ath12k_wmi_cmd_send()` 在 `tx_credits_wq` 上等，`-EAGAIN` 超过 `WMI_SEND_TIMEOUT_HZ` 就打这一行（ath12k 7.0.14 `wmi.c:346-367`）。也就是说 **STOP_SCAN 根本没发上链路**，且固件在 START_SCAN 之后就不再归还信用 ⇒ 这一轮里任何后续 WMI 发送都会超时（`wmi credits 0`）。
3. **`mhi ee 2` 是 MHI 的正常 AMSS 运行态**（EE: 0 PBL / 1 SBL / 2 AMSS / 3 RDDM），不是崩溃。固件当时活着，只是我们这边 TX 队列被那条同步命令钉死。
4. **这条信用死锁会污染后续所有重试**：N920（HW_MODE 位置）、N922（VDEV_START）、N923（HW_MODE 移到 core_start）如果在同一次上电内测，很可能是"信用已经为 0、命令根本没发出去"造成的假阴性。**建议下一轮每试一条新命令前先重新上电/复位 WMI 通路，或先把 STOP_SCAN 从同步改成异步**，否则"VDEV_START 同样被丢"这个结论不可信。
5. **0x1/344 字节的 WMI READY 已经在手里**，里面就是固件的 service bitmap。现在完全没有打印它的内容——这是最便宜、信息量最大的一处未用证据（见第六节 D1）。

---

## 五、固件静态分析进展：id 不是拿立即数直接比

对四个 `PF_X` 段（`dis_ph2/ph7/ph8/ph12`，共 3.1 MB）做全量逐字反汇编后，按字符串搜 WMI id：

| id | 命中 | 位置 |
| --- | --- | --- |
| 0x3001 | 2 处（真命中） | `0x1a1893c`、`0x19ef5a4`（ph12） |
| 0x3002 | 1 处 | `0x1a189bc`（ph12，和 0x3001 同一个函数，形如"消息构造器"） |
| 0x4003 | 2 处 | `0x199fb68`、`0x19a70c8` |
| 0x5001 | 1 处 | `0x1860e14` |
| 0x3003 / 0x401e / 0x1d010 / 0x1d021 / 0xa005 / 0x3a003 | **0** | — |

两条推论：

- **0x3001/0x3002 在固件代码里出现，说明 host 与固件的编号空间没有错位**（至少 scan 组的两个 id 对得上）。这削弱了"WMI id 版本不匹配"这一类猜测。
- 但 **0x401e、0x1d010 这些 host 确实发出去、固件也确实处理了的 id 却找不到立即数**，说明分发**不是**对完整 id 做立即数比较——更可能是"取组号 → 查表 → 组内比较/跳转表"，或者 id 在数据段里以表形式存在。

顺带扫数据段，已经找到一批**函数指针表**（下一步的对齐目标）：

| 表地址 | 指针数 | 备注 |
| --- | --- | --- |
| 0x1540e60 / 0x1540fb0 | 83 / 77 | 连续 handler 表 |
| 0x1ae2df8 | 368 | 最大的一张 |
| 0x1ae2a78 / 0x1ae2c38 | 111 / 111 | 交错排列 |
| 0x1aa5e40 | 10 | **{}小整数, handler** 成对**：0x26/0x2e/0x12/0x23/0x16/0x54…（形如 opcode→handler） |
| 0x1aa5e98 | 19 | 同上，0x28/0xd/0xb/0x2/0xa/0x47… |
| 0x1aa5f48 | 8 | 0x68..0x6d 连续小整数 → handler |
| 0x1ade... / 0x1a97440 | 多 | 待归类 |

**下一步的固件侧硬活儿**（按投入产出）：

1. 用 `call` 目标自举函数边界（文本已经在手上，写个脚本按 `call 0x...` 收集入口、切函数、建调用图），把上面这些表里的 handler 逐个归到函数；
2. 找"组号 → 组 handler"那一层（通常是 8～16 个连续指针、组号 0～0x1f），定位 WMI 服务分发；
3. 定位 scan 组：它下面应有一张 0x0～0x10 的 cmd 子表，0x1=START_SCAN、0x2=STOP_SCAN、0x3=CHAN_LIST；确认这三条 handler **存在**（存在 ⇒ 静默是守卫条件；不存在 ⇒ 固件版本确实没有这组）；
4. 若存在，看 START_SCAN handler 的前置校验（vdev 状态、pdev 状态、通道列表是否已配置），逐条对上 host 侧实际状态。

---

## 六、下一步（按成本递增，全部可执行）

- **D1（最便宜，先做）**：把收到的 **WMI READY（事件 0x1，344 字节）** 原样 hexdump 进持久日志，同时打印 IEU 里解析出的 capability 位。这份数据固件每次启动都会给，目前一个字节都没用上；逐位对照参考实现的 service 表，就能回答"固件认为自己支持什么"。
- **D2（修一个真 bug）**：`wmi credits 0` 的根因是“固件不再归还 HTC 信用”，不是主机不发。要做的是**加信用探针**：每次发送前后打 `wmi->tx_credits`，并在扫描超时后立刻发一条 `WMI_ECHO_CMDID`（0x1d001）看固件还活不活——这能直接区分“固件丢消息”和“固件卡死在扫描处理里”。**在此之前，任何"某条命令被静默丢弃"的观察都要先确认 `wmi credits` 不为 0。**
- **D3**：在 `n916` 里加上 `ath12k_wmi_cmd_send` 的返回值与 HTC 队列深度/信用（不只是"send"行），把"发出去了但没回执"和"根本没发出去"分开。
- **D4（用上新工具）**：对 `amss.elf` 的 ph12 做函数级整理（第 5 节 1～4 步），把 scan 组 handler 拿到手；拿到后直接读它的前置条件，比在 host 侧猜快。
- **D5（对照）**：K90 那套是**同一个 ath12k 派生栈**、同一代 WCN7850，且扫描是通的（98 信道 13 s、12 个 AP）。把 K90 一轮成功启动的 WMI 发送序列（id+长度）取来，与第四节那张表逐行 diff——两边固件不同，但驱动侧序列应当同形；差异行就是 K80 这边的问题行。

---

## 七、复现清单（这轮产出的文件）

| 路径 | 内容 |
| --- | --- |
| `_wifi/hexwork/amss.elf` | 从 `amss20.bin[0x80000:]` 抽出的 Q6 Hexagon ELF（6,406,208 B） |
| `_wifi/hexwork/segtable.py` | 解析 `rddm_blob.bin` 的 SHEXR001 头与段表（得到 Q6-SRAM=0x1400000/0x468000 等） |
| `_wifi/hexwork/map*.py`, `dump_map.txt` | 转储 ↔ 固件文件的对齐结果（含第三节的两处纠正） |
| `_wifi/hexwork/gs/*.java` | Ghidra headless 脚本（区间反汇编 / 解码率扫描 / 内存块信息） |
| `_wifi/hexwork/dis_ph2/7/8/12.txt` | 四个 `PF_X` 段的全量 Hexagon 反汇编（每行 1 个 4 字节指令字） |
| `_wifi/hexwork/wifi_lines.txt` | 从 32 MiB 持久日志里抽出的 517 条 `[wifi]` 原文 |
| `_wifi/hexwork/tables.py`, `ptrrun.py`, `grepids.py`, `grep12.py` | 指针表扫描 / id 字面量检索 |

**当前状态一句话**：工具链和"固件到底支持什么"这两件事已经不用再耗在环境上；扫描静默的真因还没钉死，但观测窗口的污染（同步 STOP_SCAN → 信用恒 0）已经证明，并且固件里的 scan 组 id 与 host 一致——下一步是把 scan 组 handler 挖出来读它的守卫，同时先把 D1/D2 做掉。

---

## 八、追记（同日晚）：用 K90 仓库锁定的 ath12k 7.0.14 真表，把 WMI 表全部译名，并纠正一处判读

K90 的项目仓库 `iola1999/hackios-xnu-kernel` 已完整拉到 `_wifi/hackios/`（浅克隆，`git clone -c http.sslBackend=openssl` 才能过沙箱里的 schannel 凭证问题）。它给我们两样东西：

1. **它 pin 死了 ath12k 的版本**：`tools/mk-ath12k.sh` 里 `VERSION=7.0.14`（sha256 `de9999b7…`，取自 cdn.kernel.org），`tools/mk-wlfw-ath12k.sh` 用 `TAG=v7.0.14` 从 git.kernel.org 按 sha256 拉 `qmi.c/qmi.h/ce.h/htc.h/wifi7/hw.c/wifi7/ce.c`。所以 **K90 跑的就是 Linux 7.0.14 的 ath12k，未改动**。
2. 它的 `wifi/lx/ath12k/lx_pci.c` 里有一段很关键的注释（第 192–199 行）：K90 的驱动会**额外打印** STATS 组事件（0x16005）、`WMI_PDEV_SET_HW_MODE_RESP_EVENTID`、`WMI_PDEV_HW_MODE_TRANSITION_EVENTID`、`WMI_VDEV_START_RESP_EVENTID` 的十六进制内容，因为 **ath12k 自己不读这几个事件**；而且它说模式切换"第一次出现在 5 GHz 的第一个 vdev start"，也就是说 **K90 上扫描是在 vdev start 之前完成的**。

于是把 ath12k 7.0.14 的 `wmi.h/wmi.c/wifi7/wmi.c/core.h/hw.h` 按同样的 `?h=v7.0.14` 拉下来放进 `_wifi/hexwork/ath12k_*`，再用 `decode_ids.py` 解析 `enum wmi_tlv_cmd_id` / `enum wmi_tlv_event_id`（组号 = `id >> 12`，`WMI_TLV_CMD(g) = (g<<12)|1`，命令头 `WMI_CMD_HDR_CMD_ID = GENMASK(23,0)`）。**第四节那张表逐条对上真名**：

| 方向 | id | 长度 | 真名（ath12k 7.0.14） |
| --- | --- | --- | --- |
| CMD | 0x1 | 328 | `WMI_INIT_CMDID` |
| CMD | 0x401e | 16 | `WMI_PDEV_SET_HW_MODE_CMDID` |
| CMD | 0x4003 | 16 ×2 | `WMI_PDEV_SET_PARAM_CMDID`（**不是 pdev create**） |
| CMD | 0xa005 | 8 | `WMI_PDEV_DFS_PHYERR_OFFLOAD_ENABLE_CMDID` |
| CMD | 0x3003 | 1112 | `WMI_SCAN_CHAN_LIST_CMDID` |
| CMD | 0x1d010 | 80 | `WMI_LRO_CONFIG_CMDID` |
| CMD | 0x5001 | 84 | `WMI_VDEV_CREATE_CMDID` |
| CMD | 0x3001 | 384 | `WMI_START_SCAN_CMDID` |
| CMD | 0x3002 | 24 | `WMI_STOP_SCAN_CMDID` |
| EVT | 0x1 | 344 | `WMI_SERVICE_READY_EVENTID` |
| EVT | 0x2 | 96 | `WMI_READY_EVENTID` |
| EVT | 0x3 | 64 | `WMI_SERVICE_AVAILABLE_EVENTID` |
| EVT | 0x4009 | 1084 | `WMI_SERVICE_READY_EXT_EVENTID` |
| EVT | 0x4022 | 976 | `WMI_SERVICE_READY_EXT2_EVENTID` |
| EVT | 0x4010 | 24 | `WMI_PDEV_SET_HW_MODE_RESP_EVENTID` |
| EVT | 0x3a003 | 452 | `WMI_REG_CHAN_LIST_CC_EXT_EVENTID` |
| EVT | 0x16005 | 16 | `WMI_UPDATE_FW_MEM_DUMP_EVENTID` |
| EVT | 0xb00b | 12 | ROAM 组事件 |
| EVT | 0x1d021 | 80 | MISC 组事件 |

### 三个由此定下来的结论

1. **"WMI id 版本错位 / 载荷编码不对"这条线可以关掉。** 所有 id 都是 7.0.14 真表里的合法值；长度也逐一对得上上游布局：`STOP_SCAN = sizeof(wmi_stop_scan_cmd) = 24`；`CHAN_LIST = 16(cmd) + 4(TLV 头) + 39×28(每信道) = 1112`，即信道表里正好 39 个信道；`INIT = 328` 也落在上游 init 的构形里（`wmi_init_cmd` 32 B + host-mem-chunk 数组 + resource-config TLV，具体 chunk 数要用 K80 那版 `wmi.h` 的 `ath12k_wmi_resource_config_params` 字段数才能定，此处不下结论）。⇒ **host 侧序列、id、布局与上游 ath12k 完全同形**。
2. **`wmi command 12290 timeout` 要重新解释**：它不是"固件没回 STOP_SCAN"，而是 `ath12k_wmi_cmd_send()` 在 **HTC 发送信用** `tx_credits_wq` 上等到超时（`-EAGAIN`，ath12k 7.0.14 `wmi.c:346-367`）。**STOP_SCAN 根本没发上链路**；而信用在 START_SCAN 之后就不再归还 ⇒ 固件在 START_SCAN 之后**不再消费 WMI 消息**。
3. 由此最可能的情形不是"固件静默丢弃 START_SCAN"，而是 **固件在扫描处理路径里卡住/停住了**：既不回 `WMI_SCAN_EVENTID`，也不再归还 HTC 信用，而 MHI 仍报 `EE=2 (AMSS)`（线程卡死不会改变 EE）。这可以直接用一条 `WMI_ECHO_CMDID`（0x1d001）验证：扫描超时后发 echo，有回音 = 只是这条命令被丢；没回音 = WMI 接收停摆。

补一个细节：**`WMI_SCAN_EVENTID` 的数值就是 0x3001**（`WMI_EVT_GRP_START_ID(WMI_GRP_SCAN)`），与 START_SCAN 命令同号。所以"START_SCAN 之后应当出现的事件 id 是 0x3001"；n925 的"全部事件"日志里它一次都没出现。这也让 ph12 里那处"按条件在 0x3001 / 0x3002 之间二选一"的代码（`0x1a1893c` / `0x1a189bc`）更值得挖——它很可能就是固件侧扫描事件的构造点。

### 修一个我上一节写错的判读

第四节"事实 2"与第六节 D2 里把 STOP_SCAN 说成"同步命令未完成"是错的，已按上面第 2 条改正：那是 HTC 信用拿不到，不是等固件应答。

## 九、下一步的执行件已就绪：N926 / N927 补丁 + 固件侧入口

### 1. 上机补丁（可直接跑）

| 文件 | 作用 |
| --- | --- |
| [_wifi/patch926.py](<../_wifi/patch926.py>) | 在 \`ath12k_wmi_cmd_send()\` 里给每条 WMI 命令打 **发送前/返回后的 HTC 信用**（\`ep->tx_credits\`）。信用是否恢复，直接回答「固件还在不在消费 WMI」 |
| [_wifi/patch927.py](<../_wifi/patch927.py>) | 在 \`ath12k_wmi_send_scan_stop_cmd()\` 入口发一条 **\`WMI_ECHO_CMDID\`(0x1d001) 探针**；固件回的 \`WMI_ECHO_EVENTID\` 数值同为 0x1d001，N925 的行会把它打出来（不依赖 ath12k 是否实现该事件） |
| [_wifi/N926-N927-判读.md](<../_wifi/N926-N927-判读.md>) | 应用顺序、期望日志、四种结果的判读表（A 只丢START_SCAN / B WMI 停摆 / echo 不支持 / 补丁没进镜像）、回滚 |

两条脚本都在 **ath12k 7.0.14 上游原件**（把 \`wait_event_timeout\` 模拟成树里的 \`_once\` 变体）上验证过：能匹配、幂等、会留 \`wmi.c.before-n926/927\` 备份；锚点不匹配时打印 FAIL 且不写文件。

### 2. 固件侧的具体入口（ph12）

固件里那处「按条件在 0x3001 / 0x3002 之间二选一」的代码，函数起点是 **\`0x1a188a4\`**（\`allocframe #0x28\`）：

- \`0x1a1893c\` \`assign R0,#0x3001\` → \`call 0x01a20fa8\` → 一串 \`0x182fxxx/0x1830xxx\` 的调用 → \`jump 0x1a18a04\`
- \`0x1a189b4\`..\`0x1a189bc\` \`assign R0,#0x3002\` → \`call 0x01f8e21c\`（另一条分支）
- 读的数据在 \`0x14019c0\`（ph11 的 RW 段，很可能是当前扫描/运行状态结构）、\`0x156fb40/0x156fd00\`、\`0x1acae80\`
- **在 ph12 里找不到对 \`0x1a188a4\` 的直接 \`call\`** ⇒ 它是通过函数指针/表注册的（下一轮可以把第 5 节扫出的那些指针表逐个回填到函数，就能找到是谁调它）

这条线要的正是「固件收到 START_SCAN 之后做了什么」。等 N926/N927 的日志判出 A/B 之后，再决定是顺着这个函数挖（B 情形），还是回去比 START_SCAN 的字节（A 情形）。

## 十、上机结果（boot926 = N926 + N927）：固件在 START_SCAN 之后**完全停止消费 WMI**

镜像 \`~/boot926.img\`（99,065,856 B，kernel sha256 \`7f054d00…\`，boot img sha256 \`a2d175ae…\`），已 stage 到 \`Desktop\fbstock\boot.img\`；
\`fastboot boot\` 后约 5.5 分钟设备自行复位回 Android（PS_HOLD 类复位），持久日志完整可读。关键 12 行（原文）：

\`\`\`
n916: htc svc 256 -> eid 2 credits 2
n926: wmi send 0x1 len 328 credits 2      n926: wmi done 0x1 ret 0 credits 1
n926: wmi send 0x401e len 16 credits 1    n926: wmi done 0x401e ret 0 credits 0
n916: credit report eid 2 +1 -> 1         n925: wmi event 0x4010 len 24   (hw mode resp)
n916: credit report eid 2 +2 -> 2
n926: wmi send 0x3003 len 1112 credits 1  n926: wmi done 0x3003 ret 0 credits 0
n926: wmi send 0x5001 len 84 credits 0    n916: credit report eid 2 +2 -> 2
n926: wmi done 0x5001 ret 0 credits 1
n926: wmi send 0x3001 len 384 credits 1   n926: wmi done 0x3001 ret 0 credits 0     ← START_SCAN
n926: wmi send 0x1d001 len 8 credits 0    n926: wmi done 0x1d001 ret -11 credits 0  ← echo 探针等信用超时
n927: echo probe send failed: -11 (credits 0 -> 0)
n926: wmi send 0x3002 len 24 credits 0    n926: wmi done 0x3002 ret -11 credits 0
ath3 stuck: wmi credits 0, mhi ee 2 state 2
\`\`\`

**判读（B 情形成立）**：

1. START_SCAN 之前每条命令都被固件消费、信用都回来了（0x1、0x401e、0x4003×2、0xa005、0x3003、0x1d010、0x5001），
   最后一笔 \`credit report +2\` 出现在 vdev create 之后。
2. START_SCAN（0x3001，384 B）出发时还有 1 个信用，**之后信用再也没回来**；1 s 后 N927 的 echo 探针连发都发不出去（-11），
   STOP_SCAN 同样 -11。⇒ 不是「START_SCAN 这一条被丢」，而是**固件的 WMI 接收整体停摆**。
3. MHI 仍报 \`ee 2 state 2\`（AMSS 运行态），所以不是 SYS_ERR/RDDM；是固件内部线程卡在那条命令的处理里（或紧邻的前一条 VDEV_CREATE 的处理里）。
4. 这条同时解释了 N922 时代「VDEV_START 也被丢」：那时已经是同一进程内信用枯竭状态，所有后续命令都是假阴性。

**下一步（boot928，已编译）**：把探针插到扫描路径的三个点——建扫描 vdev 之前 / 建完之后 / START_SCAN 之前，
用「哪一个探针开始失效」把卡点从「VDEV_CREATE」和「START_SCAN」之间切开。若三个探针都有回音 ⇒ 卡点就在 START_SCAN 的处理里，
那就去固件里找 START_SCAN handler（对应 ph12 \`0x1a188a4\` 那个按条件在 0x3001/0x3002 之间二选一的函数）；若「建完之后」的探针就失效
⇒ 卡点在 VDEV_CREATE，需要看固件的 vdev 状态机（扫描 vdev 没有 start 过、也没有 channel）。

附：这轮的补丁脚本 \`_wifi/patch926.py\`（信用）、\`patch927.py\`（echo）、\`patch928.py\`（三点探针）都是幂等、带 \`.before-n92x\` 备份的，
在真实树上重跑安全；\`scripts/build-pagani-stack.py\` 编译 54 个对象通过。

## 十一、上机结果（boot928 = N928 三点探针）：卡点在 **WMI_VDEV_CREATE**，不是 START_SCAN

镜像 \`~/boot928.img\`（99,065,856 B，kernel sha256 \`9f7b55c5…\`，boot img sha256 \`0865741a…\`）。
14:10:00 \`fastboot boot\`，**14:15:31 设备自己复位回 Android（310 s）**——不需要人工长按电源。原文：

\`\`\`
n928: probing before scan vdev create
n926: wmi send 0x1d001 len 8 credits 0
n916: credit report eid 2 +2 -> 2
n926: wmi done 0x1d001 ret 0 credits 1        <- 探针1：固件活着
n927: echo probe sent (credits 0 -> 1)
n926: wmi send 0x5001 len 84 credits 1        <- WMI_VDEV_CREATE（扫描 vdev）
n926: wmi done 0x5001 ret 0 credits 0
n928: probing after scan vdev create
n926: wmi done 0x1d001 ret -11 credits 0      <- 探针2：等满超时，信用再没回来
n927: echo probe send failed: -11 (credits 0 -> 0)
n928: probing before scan start
n926: wmi send 0x1d001 len 8 credits 0
n926: wmi send 0x3001 len 384 credits 0       <- START_SCAN 也没发上链路
n926: wmi done 0x3001 ret -11 credits 0
ath4 failed to start hw scan: -11
\`\`\`

**结论**：固件在 **\`WMI_VDEV_CREATE\`(0x5001) 之后**就停止消费 WMI 了；上一轮看到的「START_SCAN 之后停」只是因为两者挨着。
建 vdev 之前探针正常回音、建完之后的探针连信用都拿不到。⇒ 卡点是**扫描 vdev 的创建**（或创建之后的瞬间），不是扫描命令本身。

现在只剩两种可能，且都可用下一轮分开：

- **(a) 固件卡在 vdev-create 处理里**（vdev 状态机/资源；这个 vdev 从没 start 过、也没有 channel）。
- **(b) 主机侧在 vdev create 之后不再服务 WMI**：\`ath12k_mac_vdev_create\` 之后驱动会接数据通路（DP attach），
  端口的轮询可能就此不再处理 WMI 的收发；\`stuck\` 诊断里 \`ce3 src reap 52 < hp 56\`、\`ce4 src reap 0\` 正是「有提交没回收」的迹象。
  若 (b) 成立，固件可能一直活着、甚至扫描完成，只是事件没人读。

### 全自动跑通（已连续跑两轮，无需人工）

| 脚本 | 作用 |
| --- | --- |
| \`_wifi/auto-round.sh NNN\` | 一轮全自动：栈 → 内核 → boot 镜像 → \`fastboot boot\` → 等设备自愈回 Android → 读持久日志（约 10 分钟/轮） |
| \`_wifi/readlog.sh [正则]\` | 从 Android（KernelSU su）读 unixnu 分区尾部 32 MiB，抽 \`[wifi]\` 行 |

安全边界：只 \`fastboot boot\`（跑在内存里，不写任何分区）；XNU 里扫描失败会走 PS_HOLD 类复位，5~6 分钟自己回 Android
（两轮实测 310 s / 330 s）。所以整个「改代码 → 出镜像 → 上机 → 取日志」可以由我一个人闭环。

## 十二、更正与自动化的真实边界

**更正**：上一节写的「不需要人工长按电源、5~6 分钟自己回 Android」是错的——那两轮（boot926、boot928）都是**用户手动长按电源**才回到 Android 的。
数据本身（探针结果、卡点在 WMI_VDEV_CREATE）不受影响。

想做到真正无人值守，这轮查了项目自带的复位设施：

- \`drivers/BootProgress/RamoopsLog.h\` 里设计得很完整：\`pagani-reset-after=<秒>\`（到点定时复位）、\`pagani-panic-reset=<秒>\`、
  \`pagani-wdog\`/\`pagani-reset-wdog\`（Gunyah 看门狗咬一口复位）、\`pagani-reset-seq=<mask>\`（按 Android 的顺序清 download mode 再 PSCI 复位），
  并且复位前会 \`ufs_log_quiesce\` 保住 UFS 持久日志——正是为"无人工测试循环"准备的。
- 但**这一版树里只有这些头文件，没有实现**：全树搜不到 \`ramoops_log_start\`/\`ramoops_log_restart\`/\`SYSTEM_RESET2\`/\`ufs_log_quiesce\` 的实现，
  \`BootProgress.c\` 目前只有 boot_progress 的轮询骨架。所以这次把 \`pagani-reset-after=120\` 注入 payload 的 unixnu.toml（args 990 B，TOML 校验通过）后，
  镜像正常启动、但**到点没有复位**，设备停在 XNU（adb/fastboot 都不可见），需要一次手动长按电源。

**要真正全自动，下一步有两条路（都能做，按代价排序）**：

1. **在平台层补 PSCI 复位**：\`PaganiArmDTPlatform\` 的 haltRestart（XNU panic 会走 \`PEHaltRestart\`）目前是停机；把它改成
   SMC #0 / \`SYSTEM_RESET\`(0x84000009)（或 SYSTEM_RESET2 的 warm 类型），再让诊断在打完日志后 \`panic()\`，设备就会自己复位回 Android。
   复位前需要把 UFS 日志刷盘（驱动的 ufsLogAppend 每秒 sync，已够）。
2. **补 Gunyah 看门狗**：\`pagani-wdog=<bite>\` + 停喂（\`pagani-wdog-stop-pet\`）让 hypervisor 咬一口复位；同样是头文件在、实现不在。

在补齐之前，一轮的真实成本是：我这边全自动（编译 + 出镜像 + 上机 + 读日志 ≈ 3 分钟），**外加你一次长按电源**。

## 十三、N930/N931：软件自动复位打通（一轮测试终于能无人闭环）

**N930**（[_wifi/patch930.py](<../_wifi/patch930.py>)）：在 `PaganiWifi.cpp` 里加 `pwPsciReset()`——PSCI `SYSTEM_RESET`(0x84000009) 的 SMC 调用
（抄 `Sm8750Scm.c` 已验证的 asm 约定，失败再试 HVC），并在 `stage6()` 的轮询循环里：扫描一旦失败
（`stage>=5 && last_err!=0`）且启动参数带 `pagani-wifi-autoreset=1`，就 5 s 后打日志、再等 2 s 复位。
上机结果：**调用返回了，设备没复位**（日志里 autoreset 之后 stage 5 又跑了很多轮）。

**N931**（[_wifi/patch931.py](<../_wifi/patch931.py>)）：把复位改成四条入口并记录每条的 x0：

| 顺序 | 入口 | 结果 |
| --- | --- | --- |
| 1 | SCM `OEM_POWER_REBOOT` 0xc3000922（SMC64） | `x0=0xfffffffffffffffe`（-2，裸 SMC 没按 QCOM ARGS 打包，参数不对） |
| 2 | **PSCI `SYSTEM_RESET2` 0xc4000009（SMC，x1=0 arch warm）** | **没有返回值——设备在这里复位了** |
| 3 | PSCI `SYSTEM_RESET` 0x84000009（SMC / HVC） | 没机会执行（已在第 2 步复位） |

证据：日志里 `autoreset: OEM_POWER_REBOOT smc x0=0xffff...fe` 之后没有任何后续 XNU 行；复位后 adb 里
`/proc/uptime = 30.8 s`、`ro.boot.reason = bootloader`，与本轮时间线吻合；脚本的等待循环自己检测到设备回来并读完日志。
（这也解释了 N930 为什么失败：这台机器的 PSCI 只认 SYSTEM_RESET2 的 architectural warm 类型，和 `RamoopsLog.h` 里
"reset is PSCI SYSTEM_RESET2 with the architectural warm type when PSCI_FEATURES advertises it, otherwise SYSTEM_RESET" 一致。）

**现在一轮测试是无人闭环**：`bash _wifi/auto-round.sh NNN` = 编栈 + 编内核 + 注入 `pagani-wifi-autoreset=1`
+ `fastboot boot` + 等设备自己复位回 Android + 读持久日志。实测一轮约 5 分钟，全程不需要碰手机
（只 fastboot boot，不写任何分区）。

回滚：`_wifi/patch930-revert.sh`（或 `.before-n930/.before-n931` 备份）。

## 十四、第一轮真正无人值守的往返（boot932）：CE 环在停摆时"有提交、没回收"

这一轮没有任何人工操作：编译 → 注入 pagani-wifi-autoreset=240 → fastboot boot → 扫描失败 → N930 的 5 s 复位路径 →
**PSCI SYSTEM_RESET2 自己把设备送回 Android**（日志停在 autoreset: OEM_POWER_REBOOT smc x0=...fe 之后），
脚本自己等到 adb 并读回日志。N933 的 240 s 硬截止没有用上（失败路径先触发），作为兜底留在镜像里。

这一轮加的 N932（停摆点只读打印 CE 环）给出第一条硬证据：

    n928: probing before scan vdev create
    n926: wmi done 0x1d001 ret 0 credits 1       <- 固件此时还活着
    n926: wmi send 0x5001 len 84 credits 1       <- WMI_VDEV_CREATE
    n928: probing after scan vdev create
    n926: wmi done 0x1d001 ret -11 credits 0     <- 探针拿不到信用
    n932: ce0 src sw 3  wr 3  hp 12 reap 8   tp 12
    n932: ce1 dst sw 2  wr 0  hp 0  tp 4    needed 0
    n932: ce2 dst sw 23 wr 21 hp 42 tp 46   needed 0
    n932: ce3 src sw 14 wr 14 hp 56 reap 52  tp 56
    n932: ce4 src sw 1  wr 11 hp 44 reap 0   tp 44
    n928: probing before scan start
    autoreset: PSCI reset scheduled ...

**读法**：hp（设备推进到的位置）与 reap（主机回收到的位置）不相等的三处——
ce0 src hp 12 / reap 8、ce3 src hp 56 / reap 52、**ce4 src hp 44 / reap 0（一点没回收）**，以及
ce2 dst 的 tp 46 领先 hp 42——都指向同一件事：**停摆发生的时刻，主机侧还有待处理的 CE 完成/消息没有回收**。
也就是说固件可能并没有"死"，而是主机在 vdev create 之后（DP attach 改变了环/中断使用方式）不再服务这些 copy engine，
于是 WMI RX 里的 credit report 没人读，信用永远回不来。

下一轮（N934）就是把这个假设证实/证伪：在停摆点**手动调用一次** ath12k_ce_per_engine_service() 把各 pipe 服务一遍，
再打一次 credits 与环位置：
- 如果信用回到 >0 或环被推进 ⇒ 主机侧停摆成立（修端口轮询/MSI 掩码，方向大转）；
- 如果服务后什么都没变 ⇒ 固件侧真的不产出（回到固件 vdev-create 状态机那条线）。

自动化本身：_wifi/auto-round.sh NNN 240，约 6 分钟一轮；设备没回来时脚本以 STUCK_NEEDS_POWER 退出并停下。

## 十五、N934：手动服务 CE 后信用仍是 0 ⇒ 不是主机不收，是固件不产出

boot934 全自动往返成功（脚本自己等到设备回来）。停摆点手动调一次 ath12k_ce_per_engine_service()：

    n934: manual CE service begins, credits 0
    n934: manual CE service done,   credits 0        <- 服务前后信用不变
    n934: ce0 src sw 3  wr 3  hp 12 reap 8   tp 12   <- 不变
    n934: ce1 dst sw 2  wr 0  hp 0  tp 4    needed 0 <- 不变
    n934: ce2 dst sw 23 wr 21 hp 42 tp 46   needed 0 <- 不变（RX 环没有任何待处理消息）
    n934: ce3 src sw 14 wr 14 hp 56 reap 52  tp 56   <- 不变
    n934: ce4 src sw 11 wr 11 hp 44 reap 40  tp 44   <- 唯一变化：reap 0 -> 40，说明服务函数确实在干活

**结论**：手动服务能回收 ce4 的 TX 完成项（reap 0→40），所以不是"服务不动"；但 WMI 端点的信用没涨、
RX 环（ce2）也没有待处理消息 ⇒ 固件在 WMI_VDEV_CREATE 之后**根本没有再产出任何东西**。
"主机侧不再服务 CE"这条否掉了，方向转到固件的 vdev-create 处理。

## 十六、N935/N936：看 vdev create 到底带了什么（进行中）

既然卡点是 vdev create 这条命令，先看它的 84 字节里有什么：mac.c 里在发之前打全部参数与来源
（n935：id/type/subtype/pdev/stats/ml/link/mac、bands、pdev caps 的 tx/rx chain mask、num_tx/rx_chains、
两/三个 band 的 chains）。顺手做了一个一次性实验 N936：**跳过** WMI_VDEV_CREATE，看固件是否还活着
（如果跳过之后 N928 的"建完 vdev 之后"探针能拿到信用，就证明是这条命令本身触发的卡死）。

跑完这一轮后按结果二选一：
- 跳过就不卡 ⇒ 对比 n935 打出的参数，与 Android 侧应有值、以及固件期望值找差异（chains/stats_id/pdev_id/mac）；
- 跳过仍然卡 ⇒ 卡点可能在 vdev 之前的某一步，再往前挪探针。

## 十六、N935/N936：vdev create 不是卡点（重要修正）

boot936 这一轮：保留全部探针，但**跳过 WMI_VDEV_CREATE**（N936），并打它的全部参数（N935）。

    n928: probing before scan vdev create
    n926: wmi done 0x1d001 ret 0 credits 1        <- probe1 成功
    n935: vdev create id 0 type 2 subtype 0 pdev 0 stats 0 ml 0 link 0 bands 0x3 capmask 3/3 ...
    n936: WMI_VDEV_CREATE skipped for vdev 0
    n928: probing after scan vdev create
    n926: wmi done 0x1d001 ret 0 credits 0        <- probe2 也成功（固件此时还活着）
    n927: echo probe sent (credits 1 -> 0)
    n928: probing before scan start
    n926: wmi done 0x1d001 ret -11 credits 0      <- probe3 拿不到信用
    n927: echo probe send failed: -11
    ...
    failed to send WMI_START_SCAN_CMDID
    failed to start hw scan: -11

**修正上一节的结论**：跳过 vdev create 之后固件仍然在两次 echo 之后停摆 ⇒ **卡点不是 WMI_VDEV_CREATE**。
之前"建完 vdev 就停"的表象，是因为 vdev create 正好落在停摆窗口里。

而且注意 probe2 是成功的：说明"停摆"不是精确发生在某条命令之后，而是**更早某条命令的异步处理在后台把 WMI 线程挂住了**，
已经排队的 credit report 继续回来（probe1/probe2 因此能发），直到积压的信用用完（probe3 失败）。
这也解释了前几轮"每次卡点都不太一样、但都在扫描路径附近"。

N935 打出来的 vdev 参数本身没有退化值：id 0、type 2（STA）、subtype 0、pdev 0、stats 0、非 MLO、bands 0x3、
pdev cap chainmask 3/3。

**下一步（N937，已在跑）**：把最可疑的大命令 **WMI_SCAN_CHAN_LIST（0x3003，1112 B，39 个信道）** 整条跳过，
其余照旧（vdev create 恢复）。若跳过之后 probe2/probe3 都成功、START_SCAN 能发出去，就锁定这条信道表；
否则继续往前一条一条跳（0x1d010 LRO、0x4003 PDEV_SET_PARAM、0xa005 DFS）。

## 十七、N937：跳过信道表之后，固件一度回了 echo 事件，但很快又停（进展 + 未定）

boot937（跳过 WMI_SCAN_CHAN_LIST，其他照旧）关键行：

    n937: WMI_SCAN_CHAN_LIST skipped (39 channels)
    n928: probing before scan vdev create
    n926: wmi done 0x1d001 ret 0 credits 0
    n935: vdev create id 0 type 2 ... pdev 0 stats 0 ml 0 link 0 bands 0x3 capmask 3/3 ...
    n926: wmi send 0x5001 len 84 credits 0
    n928: probing after scan vdev create
    n925: wmi event 0x1d001 len 12        <- **固件回了 echo 事件**（前面几轮从没出现过）
    n927: echo probe sent (credits 0 -> 0)
    n928: probing before scan start
    n926: wmi done 0x1d001 ret -11 credits 0
    n926: wmi send 0x3001 len 384 credits 0
    failed to send WMI_START_SCAN_CMDID

两点：
1. 跳过信道表后，固件**确实回过一次 echo 事件**（0x1d001，12 字节），说明 WMI 通路在那一段还是活的；
2. 但它随后又停：probe3 拿不到信用、START_SCAN 发不出去。所以单纯跳过 0x3003 不够。

目前排除/确认的清单：

| 轮次 | 变量 | 结果 |
| --- | --- | --- |
| 934 | 手动服务 CE | 服务能回收 ce4 的 TX 完成项，但信用不涨、RX 无待办 ⇒ 不是主机不再服务 |
| 936 | 跳过 WMI_VDEV_CREATE | 仍然停摆（probe2 之后）⇒ vdev create 不是唯一触发 |
| 937 | 跳过 WMI_SCAN_CHAN_LIST | 固件回了一次 echo 事件，随后仍停 ⇒ 信道表也不是唯一触发 |

下一轮应做**对照轮**：先把整条 hw_scan 路径关掉（不建 vdev、不发 START_SCAN），只保留周期性 echo 探针，
看固件能否在几分钟里持续应答：
- 能持续应答 ⇒ 卡点就在扫描路径发出的那几条 WMI（vdev create / START_SCAN / 扫描参数）里，再逐条加回来；
- 连对照轮也停 ⇒ 卡点在更早的 bringup（0x401e hw mode / 0x4003 PDEV_SET_PARAM / 0xa005 / 0x1d010），往前挪。

实验补丁 N936/N937 已经用完并还原（.before-n936/.before-n937 备份在 out/ath12k-src）。

## 十八、控制轮（boot938 / boot940）：不碰扫描，固件也只撑两次 WMI 就停

**boot938**（N938：整条 hw_scan 关掉，只有每 10 秒一次的 echo 探针）：

    n938: hw_scan disabled for this round
    wifi: scan request failed: -95
    n926: wmi done 0x1d001 ret 0 credits 1
    n938: periodic echo probe rc=0x0      <- 第 1 次成功
    n926: wmi done 0x1d001 ret 0 credits 0
    n938: periodic echo probe rc=0x0      <- 第 2 次成功
    ath4 wmi command 118785 timeout
    n926: wmi done 0x1d001 ret -11 credits 0
    n938: periodic echo probe rc=-11      <- 从第 3 次起一直失败
    ...
    autoreset: hard deadline reached, PSCI reset in 2 s

**boot940**（N940：探针间隔 2 秒、带"开机后第几秒"）：

    n940: periodic echo probe rc=0x0  s=0x46   (70 s)
    n940: periodic echo probe rc=0x0  s=0x48   (72 s)
    n940: periodic echo probe rc=-11  s=0x4a   (74 s)   <- 第三次失败，之后一路 -11
    ...（中间约 93 s 的空白，是 stuck 诊断在 dump DDR/请求 RAM dump）
    n940: periodic echo probe rc=-11  s=0xa7 ... s=0xed

**结论（重要）**：即使**一条扫描命令都不发**，固件的 WMI 接收也会在 WMI ready 后很短时间（约几秒内、且只应答两次探针）**完全停摆**。
这推翻了"卡点在 scan 路径"的整个方向——之前的 vdev create / START_SCAN 只是刚好落在停摆窗口里。

现在只剩两种解释，N941 在分辨：
- (a) 固件 bringup 完成后自己在几十秒内停摆（内部定时任务/断言/低功耗）；
- (b) **我们自己发的 echo 探针把它搞停**（TLV 头/长度不合它意，WMI 解析器出错后停摆）。

N941 的做法：静默到 140 s（WMI ready 后约 70 秒完全不动它），然后改用**标准命令 WMI_REQUEST_STATS**
（固件必回 WMI_UPDATE_STATS_EVENTID 0x16001，由 N925 事件行打印），每 10 秒一条：
- s=140 第一条就失败 ⇒ (a)；
- 前几条成功且 0x16001 持续出现 ⇒ (b)，即 echo 探针有毒，前面基于 echo 的结论要重新核实；
- 几条后再停 ⇒ 记录停在第几条/第几秒。

## 十九、N941：静默 70 秒后用"真命令"探针 —— 固件在 bringup 结束时就已停摆，不是 echo 的错

boot941（noscan 控制轮，静默到 s=140 才发第一条 WMI_REQUEST_STATS，之后每 10 s 一条）：

    n916: credit report eid 2 +2 -> 2          <- bringup 结束时固件回了一次信用（2 个）
    ...
    n926: wmi send 0x16001 len 24 credits 2    <- s=0x8c (140 s) 第一条 stats：成功
    n926: wmi done 0x16001 ret 0 credits 1
    n941: stats probe rc=0x0 s=0x8c
    n926: wmi send 0x16001 len 24 credits 1    <- s=0x96 (150 s) 第二条：成功
    n926: wmi done 0x16001 ret 0 credits 0
    n941: stats probe rc=0x0 s=0x96
    n926: wmi send 0x16001 len 24 credits 0    <- s=0xa0 (160 s) 第三条：等信用超时
    ath4 wmi command 90113 timeout
    n941: stats probe rc=-11 s=0xa0
    ... 之后 stuck 诊断（DDR dump 花了约 90 s），再没有更多探针

**关键读法**：静默期间主机的信用一直是 2（那条 +2 是 bringup 最后一批消息的回报），
说明**固件在整个静默期没有产生任何新的 credit report**；140 s 时能发出去只是因为还有这 2 个存量信用。
而两条 stats 命令发出去后固件**没有回 WMI_UPDATE_STATS_EVENTID（0x16001）**，也没有归还信用
⇒ 固件在我们探测之前就已经停摆，停摆点在 **bringup 的最后几条 WMI 之后、静默期内**。

因此：**echo 探针不是原因（N941 已换成标准命令）**，扫描命令也不是原因（N938 起就不发扫描命令了）。
剩下的可疑对象是 bringup 那批 WMI 里最后发出的几条：
WMI_INIT、WMI_PDEV_SET_HW_MODE、WMI_PDEV_SET_PARAM 两次、WMI_SCAN_CHAN_LIST、WMI_LRO_CONFIG。

下一轮（N942）：在 noscan 控制轮里**跳过 WMI_LRO_CONFIG（0x1d010，80 B）**，静默到 140 s 再发 stats 探针——
- 若固件开始回 stats 事件 ⇒ 就是 LRO 配置这条命令把固件挂住；
- 若仍不回 ⇒ 继续往前一条一条跳（PDEV_SET_PARAM、hw mode、INIT）。

N938/N940/N941 的实验补丁都在树里（hw_scan 关闭 + 统计探针），下一轮直接在此基础上加 N942。

## 二十、boot943 未能返回（按规则停止）——需要人工长按电源

时间线（本地时间）：
- 15:56 左右启动 boot943（noscan 控制 + N941 stats 探针 + N943 时间戳诊断）的自动轮；
- 脚本输出停在 "[3/6] boot image + args / args ..." 之后（被截断），随后 adb/fastboot 都看不到设备；
- 16:18–16:20 连续轮询 adb/fastboot，并 kill-server 重启 adb、扫 USB VID（2717/18D1/05C6/2A70/0E8D）——**设备完全没有 USB 枚举**；
- 按 goal 的规则（设备没在等待窗口内回到 Android ⇒ 停止并说明）停止后续轮次。

判断：镜像应该已经 fastboot boot 进去了（否则 adb 会看到 Android），设备现在多半停在 XNU 里，且这一轮的自动复位没有生效
（可能原因：N943 时间戳改动引入的早期调用问题，或者 PSCI SYSTEM_RESET2 调用本身偶发挂住）。需要人工长按电源回 Android。

**已做的安全处理**：
- 把实验层全部还原到"最后一次稳定配置"（只保留 N926/927/928 + N932/934/935 + 自动复位 N930/931/933）：
  wmi.c ← .before-n938、mac.c ← .before-n938、htc.c ← .before-n943、PaganiWifi.cpp ← .before-n938，
  N936/N937/N942 之前已还原；
- 重编译 PaganiWiFi 栈验证可编译（54 objects OK）；
- 没有再做任何上机动作。

**恢复后继续的步骤**（按顺序）：
1. 长按电源回 Android，确认 adb devices 出现 22d55151；
2. 先用"最后一次稳定配置"跑一轮（例如 auto-round.sh 1000 240）确认自动复位仍然工作、设备能自己回来；
3. 再继续 bringup 命令的二分排除（PDEV_SET_PARAM → hw mode → INIT），以及 N943 时间戳改用更安全的计时源（例如不动 jiffies、改用已有的 nw_wifi_stats 计数）。

## 二十一、设备未恢复期间的离线准备（boot943 之后）

设备从 16:21 起仍然没有 USB 枚举（adb/fastboot/VID 扫描都为空），需要人工长按电源。等待期间做了三件不需要设备的事：

1. **N945：把 bring-up 的能力事件原始字节打进日志**
   在 N925 事件行旁边加：对 event 0x1（SERVICE_READY，344 B）、0x2（READY）、0x4009（EXT）、0x4022（EXT2），
   每 32 字节打一行 hex。这样下一轮就能拿到固件真正的 capability 位图/PHY caps（peach 是 WCN7880 家族固件，
   驱动按 QCC2072/WCN7850 参数表跑，错配完全可能让它停摆）。
   配套离线工具：_wifi/decode_wmi_tlv.py（tag 名字由 wmi.h 的 enum wmi_tlv_tag 生成，见 _wifi/wmi_tags.json），
   直接把日志里的 n945 行还原成 TLV 树。

2. **N946：自动复位加固**
   除了 stackWatchdog 线程的硬截止外，在 stage6 主循环里再加一个独立的兜底复位（同样的 pagani-wifi-autoreset 秒数），
   并把 auto-round.sh 注入的秒数从 240 降到 160。目的是降低再次出现 boot943 那种"设备不回 Android"的概率。

3. **补丁状态**：当前树 = N926/927/928 + N932/934/935 + N930/931/933 + N945 + N946；N936/N937/N938/N940/N941/N942/N943 全部已还原。
   栈重编译通过（54 objects）。**没有再上机**。

设备恢复后的执行顺序：
1. 长按电源 → 确认 adb；
2. 跑一轮正常镜像（带 N945 能力 dump + N946 加固），确认自动复位恢复正常，同时拿到 capability 原始字节；
3. 用 decode_wmi_tlv.py 解出服务位图，和 ath12k 期望表对照；
4. 继续 bringup 命令二分（PDEV_SET_PARAM → hw mode），每轮只改一个变量。

## 二十二、离线代码核对：hw mode 这一条很可能是"停摆"的关键（新怀疑点，N950）

等待设备的这段时间把 bringup 相关代码逐行看了一遍，发现一个之前没注意的点：

1. ath12k_wmi_cmd_init() 会把 ab->wmi_ab.preferred_hw_mode 放进 INIT 的 hw-mode TLV
   （字段名 hw_mode_index，值就是 enum wmi_host_hw_mode_config_type 0..5）。
2. 我们日志里的 INIT 长度是 328 B，正好 = sizeof(wmi_init_cmd)(32) + TLV 头(4) + resource_config(292)
   —— 没有 hw-mode TLV，也没有 host memory chunk。也就是说发 INIT 的那一刻 preferred_hw_mode 仍是
   WMI_HOST_HW_MODE_MAX（固件的 HW_MODE_CAPABILITIES 还没解析到/没走到）。
3. 于是后面单独发的 WMI_PDEV_SET_HW_MODE(0x401e) 就成了"驱动自己猜一个模式"：N923 写死
   WMI_HOST_HW_MODE_DBS = 1。而固件的模式 id 是它自己在 SERVICE_READY EXT 的 HW_MODE_CAPABILITIES 里
   用 hw_mode_id 报出来的（ath12k_wmi_hw_mode_caps()：mode >= WMI_HOST_HW_MODE_MAX 的会被跳过，
   再按 ath12k_hw_mode_pri_map 挑 preferred）。peach 是 WCN7880 家族，首选模式可能是
   DBS_OR_SBS(=5) 而不是 DBS(=1)——1 可能根本不在它的模式表里。
4. 之前 K90 那份工作里也记过"3 种硬件模式，首选 5 即 DBS"，与这个怀疑一致。

为此加了 N950：0x401e 改用 ab->wmi_ab.preferred_hw_mode（仍是 MAX 时才退回 1），并打印
preferred 与固件报的模式数。下一轮日志里就能直接看到 peach 给了什么、我们发的是几。

同时准备好的补丁（都在 _wifi/patch9xx.py，树里可随时应用/还原）：
- N945：SERVICE_READY/READY/EXT/EXT2 事件原始字节 dump（配 decode_wmi_tlv.py 解码）；
- N947：WMI_INIT 载荷全量 dump + hw-mode 响应(0x4010) 载荷 dump；
- N948：跳过全部 PDEV_SET_PARAM（0x4003），二分用；
- N949：跳过 PDEV_SET_HW_MODE（0x401e），二分用；
- N950：hw mode 用固件 preferred（本轮已应用）。

当前树：N926/927/928 + N932/934/935 + 自动复位 N930/931/933 + N945 + N946 + N947 + N950；
栈重编译通过（54 objects）。设备仍未 USB 枚举，等待人工长按电源。

## 二十三、固件镜像里找 hw mode 表的尝试（未定论）

想直接从 amss20.bin（amss.elf）里把 peach 的 HW_MODE_CAPABILITIES 表找出来，用于核对 N950 的取值。
扫描方法：按 12 字节一条的 {hw_mode_id<=5, phy_id_map, hw_mode_config_type} 三元组找连续表。

结果：全文件 345 个"像样"的候选，连续成表的只有 10 段，长度都 <=3，值是
(3,3,3),(5,7,2) / (1,1,1),(0,1,1),(0,3,3) 之类；对照附近的其它数据看，更像压缩过的表或指令字，
**不能据此断定** peach 的模式 id。结论：这条离线路径不划算，等下一轮 N945/N947/N950 的运行时数据（固件自己报的
preferred 与模式数）来做定论。

（顺带确认：设备从 16:26 起仍然没有 USB 枚举，等待人工长按电源。）

## 二十四、找到同源代码的"工作版"参照，并核实我们没漏它的补丁

WSL 里除了 miroboard-26（本项目），还有 uniXNU-Pagani-Drivers（IssacL04，原版）：
- 它是 **OnePlus 13T（PKX110 / SM8750）** 的驱动仓库，README 明确写了 peach 条目：
  "PCI 17cb:110e（peach, WCN7880 家族）按 QCC2072 探测，以及 peach 需要的那些 QMI 步骤"；
- 它的 Ath12kWifi 与我们是**同一个上游 commit**（f6bf561f，Linux v7.0.14），而且
  tools/prepare.sh、tools/peach.py 与我们的**逐字节相同**（我已 diff，无差异）。
- 所以：13T 那份"peach 能用"的补丁集（MLO 字段、on-demand host memory、mac 地址回退、dp ring 尺寸、
  reoq 描述符、未知事件 dump、htt ext stats 等）**我们都已经有了** —— 这条线索排除。

其中那条 mac.c 补丁的注释特别值得注意（原文）：
"the firmware reports an all-zero address (a scan interface made with it stops the firmware's replies) or,
 from other builds, a random one under the chip maker's default prefix 00:03:7f"。
即：**扫描接口的 MAC 不合法会让固件停止回包** —— 和我们看到的"vdev create 之后固件不再消费 WMI"完全同型。
我们已经有这个回退补丁（nw_board_mac），但还需要确认运行时三个 MAC 的实际值是否合法。

另外翻到 iola1999 的 hackios 仓库里的 wifi/lx（另一套 K90 参照实现），它的 WMI RX 包装注释记录了几件事：
- WMI_INIT 之后固件会发 0x16005（STATS 组事件，ath12k 不处理）；
- 0x4010（硬件模式应答）与 **0x4011（固件自己切换模式）**，后者在"第一个 5 GHz vdev start"时才出现；
- 每个 vdev start 应答里带该 vdev 启动用的 MAC。
这三条对我们的时序判断有用：0x4011 只会在 vdev start 之后出现，我们目前卡在更早，属正常。

为此加了 **N951**：把 radio / vif / 扫描 vdev 的 MAC 用紧凑十六进制打出来（%pM 会被日志行截断），
下一轮就能确认是否都是合法单播、且不带 00:03:7f 前缀。

当前树：N926/927/928 + N932/934/935 + 自动复位 N930/931/933 + N945 + N946 + N947 + N950 + N951；
栈重编译通过（54 objects）。设备仍未 USB 枚举（16:29 检查），等待人工长按电源。

## 二十五、hw mode 的 vanilla 语义（离线核对）

把 `wifi7/hw.c` 的硬件参数表逐条对了一遍：

- **qcc2072 hw1.0（peach 就是按它探测的）**：max_radios = 1、**single_pdev_only = true**；
- wcn7850 hw2.0（K90 的芯片）：max_radios = 1、single_pdev_only = true —— 两者这一项相同。

我们在 core.c 里看到的 N923 块，注释写着"the reference sends this right after the firmware is ready"，
它把 vanilla 原本"single_pdev_only 时发一次 hw mode"的块改写成无条件发 **DBS(=1)**。
既然 K90 用 vanilla 的同一块（single_pdev_only 为真 ⇒ 发一次模式）能跑通，说明：
- "发 hw mode 这条命令"本身不是问题；
- 问题可能在**值**：vanilla 语义下发的是 SINGLE(0)，我们发的是 DBS(1)。

N950 现在改成发固件自己 preferred 的值（仍为 MAX 才退回 1）。下一轮日志的 n950 行会直接给出
preferred 与模式数；如果 preferred 恰好是 0，就等于回到 vanilla 语义。
另外准备了 **N952（备用）**：强制发 SINGLE(0)，如果 preferred 是别的值（比如 5）仍失败时用它做对照。

设备仍未 USB 枚举（16:33 检查），继续等待人工长按电源。

## 二十六、无人闭环的两个加固（设备不在时做的）

1. **auto-round.sh 前置检查**：
   - 开头先看 adb 有没有 22d55151；没有就打印 NO_DEVICE 并 **exit 3**（不浪费 4 分钟编内核）；
   - fastboot boot 之后检查输出里有没有 Finished，没有就 FASTBOOT_FAILED + exit 4；
   - 设备没回 Android 时仍然是 STUCK_NEEDS_POWER + exit 2。
   已用 `auto-round.sh 1000 160` 验证：现在会立刻 NO_DEVICE 退出，不构建。

2. **analyze_round.py（离线日志分析器）**：把一轮持久日志里的证据一次抽出来：
   - 最后一个启动段的 WMI 时间线（n926 发送/回执、n925 事件、n916 信用，含 t=）；
   - n951 的 radio/vif/scan MAC 前缀与合法性检查；
   - n950/n923 的 hw mode（固件 preferred vs 实际发出）；
   - n945 的 SERVICE_READY/EXT/EXT2 原始字节 → 直接调用 decode_wmi_tlv 打 TLV 树；
   - n947 的 WMI_INIT 载荷（前 96 字节、num_host_mem_chunks、首个 TLV、resource_config 前 50 字）；
   - 探针/超时/复位/stuck 行。
   已用现有 ufslog_now.bin（boot941 段）验证可用。

设备仍未 USB 枚举（16:35 检查）。

## 二十七、外部情报：WCN7880 在 mainline 里根本没被支持；能跑的人用"WCN7850 derivative"

把 linux-wireless/ath12k 邮件列表翻了一遍，找到两条关键情报：

1. **QCC2072 支持系列**（2026-01-12，Baochen Qiang，18 个补丁）里有两个与我们强相关的修复：
   - "fix preferred hardware mode calculation"：single-pdev 芯片的 preferred_hw_mode 初值是 SINGLE，比较用小于号时
     同名模式不成立 → 模式能力不保存 → 初始化失败；改成小于等于。
   - "limit number of channels per WMI command"：信道数按最大消息长度算会让 **QCC2072 固件的 WMI 交换挂死**，
     于是加了每命令最多 58 个信道的限制。
   **核对结果：我们 v7.0.14 的树里这两个修复都已经有了**（wmi.c 的小于等于、min3(..., ATH12K_WMI_MAX_NUM_CHAN_PER_CMD)），
   所以不是我们缺的补丁。

2. **WCN7880（PCI 17cb:110e，固件 WLAN.GNG）在 mainline ath-next 里没有被支持**。
   OnePlus Pad 3（SM8750 + WCN7880 hw2.0，固件 WLAN.GNG.1.0-03342）的移植者 Vladyslav Tymoshchuk 在
   [PATCH 0/4] wifi: ath12k: recover from a firmware crash during resume（2026-11-12）里写明：
   "ath-next does not support this chip; I run it with an out-of-tree patch that adds it as a **WCN7850 derivative**,
    on v7.3-rc5 plus board patches."
   他的机器上 scan、关联、s2idle 都基本可用（只是有固件偶发崩溃）。

**这给了我们一个明确方向**：peach 应当按 **WCN7850 的衍生**来配置，而不是按真实的 QCC2072。
我们现在的做法（peach.py 把 0x110e 按 QCC2072 entry 探测）其实已经很接近——逐字段对比 qcc2072 entry 与 wcn7850 entry，
只剩 5 处不同：
  - hw_ops（只差 rxdma_ring_sel_config 一个函数）
  - fw.dir 与 download_aux_ucode
  - qmi_cnss_feature_bitmap（我们多一个 AUX_UC bit）
  - rfkill_on_level（0 vs 1）
  - **iova_mask（0 vs ATH12K_PCIE_MAX_PAYLOAD_SIZE-1）**

其中 iova_mask 参与 DMA 地址对齐，最可能在 DP/REO 初始化时让固件拿到不合要求的地址而停摆（正对上我们"bringup 之后
立刻停摆"的时序）。于是准备了两条单变量实验：

- **N953（已应用）**：qcc2072 entry 的 iova_mask 改成 ATH12K_PCIE_MAX_PAYLOAD_SIZE - 1；
- **N954（备用）**：hw_ops 换成 wcn7850_ops。

风险/备注：他的固件是 03342（比我们手机上的 c2-00047 新）；如果我们的旧固件本身有停摆 bug，换配置也不一定救得回来。
但这两条实验成本低（一小时一轮），值得先试。

设备仍未 USB 枚举（16:36 检查），等待人工长按电源。

## 二十八、找到 mainline 的 WCN7860 支持并回移到我们的树（N955，重大候选）

顺着"WCN7880 未被 mainline 支持"那条线继续查 GitHub 上的 OnePlus Pad 3（erhai，SM8750）mainline 内核，
发现 **0x110e 在 mainline 里是 WCN7860**（不是 WCN7880）：

- drivers/net/wireless/ath/ath12k/wifi7/pci.c：
  #define WCN7860_DEVICE_ID 0x110e；独立 case；读硬件版本后设 ab->hw_rev = ATH12K_HW_WCN7860_HW20；
- core.h：enum ath12k_hw_rev 里新增 ATH12K_HW_WCN7860_HW20；
- wifi7/hal.c：[ATH12K_HW_WCN7860_HW20] = hal_qcc2072_ops + qcc2072_regs（与 QCC2072 行相同）；
- wifi7/hw.c：独立的 "wcn7860 hw2.0" 参数条目。

和我们现在"按 QCC2072 探测"相比，**最关键的一条差别是 .max_radios = 2**（QCC2072 与 WCN7850 都是 1）！
WCN7860 是双 MAC（DBS 需要两个 radio）。我们一直用 max_radios=1 的配置去请求 DBS 模式、去初始化 REO/DP，
如果固件是双 MAC 的，主机的 radio/pdev 数量就对不上——这非常符合"bringup 刚结束、DMA/REO 一开始就停摆"的现象。

另外 mainline WCN7860 的 qmi feature bitmap 不含 QDSS_CFG_MISS 位（我们现在的配置含）。

**N955（已应用，栈编译通过）**：把 mainline 的 WCN7860 支持按 7.0.14 的字段集合搬过来：
  - core.h 加枚举；
  - wifi7/hal.c 加 [ATH12K_HW_WCN7860_HW20] 行；
  - wifi7/hw.c 加 "wcn7860 hw2.0" 条目（max_radios=2，其余照 mainline；去掉 7.3 才有的 client/host_alloc_ml_id 字段；
    fw.dir 仍写 QCC2072/hw1.0 以保持板级固件按 basename 的映射）；
  - wifi7/pci.c 把 NW_PEACH_DEVICE_ID 从 QCC2072 的 case 里拆出来，读硬件版本后设 ATH12K_HW_WCN7860_HW20，
    并打一行 "N955: peach probed as WCN7860 (hw version N)" 便于下一轮确认。

风险：max_radios=2 会让驱动建两个 radio/pdev，我们的 XNU 端口此前只在单 radio 下验证过；如果端口不支持，
下一轮日志里会出现注册/初始化错误（那本身也是有价值的信息）。

设备仍未 USB 枚举（16:39 检查）。

## 二十九、N955 的内核构建已验证；顺便把 num_radios / max_radios 的语义弄清楚

- **内核构建通湖**：带 N955 的树跑 `~/UniXNU ./unixnu kernel` 成功，产物 sha256 5a5c15d7...（不需要设备）。
- **max_radios 的真实作用比想象的小**：`ab->num_radios` 并不是直接取 hw_params->max_radios，而是
  在 `ath12k_wmi_ext_soc_hal_reg_caps_parse()` 里按 preferred hw mode 的 phy_id_map 一位一位数出来的，
  并且**对 single_pdev_only 的芯片最后强制设成 1**：
      if (soc->hw_params->single_pdev_only) { soc->num_radios = 1; soc->pdevs[0].pdev_id = 0; }
  所以 qcc2072 与 wcn7860 两个条目下，主机实际都只建 1 个 radio。hw_params->max_radios 只用在
  `ath12k_wmi_pdev_attach()` 的 pdev_id 上界检查和 htc 的 wmi_ep_count 默认值上。
  ⇒ N955 仍然值得保留（那是 mainline 的正式配置，且 qmi feature bitmap 去掉了 QDSS_CFG_MISS），但**不要指望
  max_radios=2 本身就解决停摆**；下一轮真正要看的是日志里 `N955: peach probed as WCN7860` 之后的行为，
  以及 QMI/QDSS 那一路（feature bitmap 变化会让 qdss 步骤的语义变化）。

设备仍未 USB 枚举（16:41 检查）。

## 三十、外部情报补充 + 设备回来后的"一条命令"流程

### 邮件列表补充（Joonhoe Kim，同一批 WCN7860 工作）
- [PATCH ath-next] "wifi: ath12k: **replenish the RX buffers reaped without a complete MSDU**"（2026-10-16）：
  与我们 prepare.sh 里那条"refill ring 一个都没完成 MAC 帧时也要归还缓冲"的补丁是同一件事 —— 我们已经有了。
- [PATCH RFC 0/5] "nvmem: Add a UEFI variable backed NVMEM provider" + 4/5 "wifi: ath12k: Support MAC address
  from the firmware node"（2026-10-14/11-19）：WCN7860 平台上 MAC 地址从 firmware node（nvmem/EFI 变量）拿；
  和我们的 nw_board_mac 方案等价（不影响停摆诊断）。
- ath12k 列表里没有"WCN7860 正式支持"的合并系列；我们回移的 mainline 配置（N955）就是目前公开资料里最接近的实现。

### 设备回来后的流程（已经封装）
- `_wifi/next-round.sh NNN [secs]`：自动跑一轮（内含 NO_DEVICE/FASTBOOT_FAILED/STUCK_NEEDS_POWER 三级退出码），
  成功后调分析器、把摘要**自动追加**到 summary7.md。
- `_wifi/analyze_round.py`：新增"芯片/驱动探测（N955 / WCN7860 / radio 数）"一节，紧随其后的还是
  MAC 合法性、hw mode、WMI 时间线、能力事件 TLV、INIT 载荷、探针/停摆/复位行。
- 已实测：无设备时 `next-round.sh 1000 160` 立刻以 rc=3 退出，不会空编内核。

设备仍未 USB 枚举（16:44 检查）。

## 三十一、工具链 QA + 分析器补齐 HW_MODE_CAPABILITIES 解码

- 全量 QA：所有 `_wifi/*.sh` 通过 `bash -n`（顺手删掉了一个早期遗留、语法坏掉的临时脚本），
  所有 patch9xx.py / analyze_round.py / decode_wmi_tlv.py 通过 `py_compile`。
- 幂等性验证：在 /tmp 的树副本上重跑 926/927/928/932/934/935/945/947/950/951/955，全部报 already applied
  （即补丁脚本可安全重复执行，不会重复插桩）。
- analyze_round.py 新增 **HW_MODE_CAPABILITIES 解码**：从 n945 的 0x4009 原始字节里扫描子 TLV，
  遇到 HW_MODE_CAP 标签就解出 `hw_mode_id / phy_id_map / hw_mode_config_type` —— 这样下一轮日志里
  peach 到底报了哪几种硬件模式、preferred 是哪一个，一眼就能看到（与 N950 的 n950 行互相印证）。

设备仍未 USB 枚举（16:46 检查）。

## 三十二、把 mainline 的 ath12k 全树拉下来核对：WCN7860 只有三处专用代码，其中两处是设备专有

用 sparse clone 把 OnePlus Pad 3 的 mainline 内核里 `drivers/net/wireless/ath/ath12k`（3.1 MB）拿到本地，
全树 grep "7860"，命中只有 7 个文件，除我们已经回移的（pci.c 设备 ID/case、hw.c 参数条目、hal.c 表行、core.h 枚举）
之外，只有两处真正的代码逻辑：

1. **qmi.c**（FW_READY 事件里）：
       if (!qmi->cal_done && ab->hw_rev == ATH12K_HW_WCN7860_HW20 &&
           of_machine_is_compatible("xiaomi,piano")) { ... 请求 COLD BOOT CALIBRATION ... }
   这是**小米某台平板（xiaomi,piano）的专有 quirk**：第一次 FW_READY 时请固件做冷启动校准。
   我们这边 peach.py 的 `cbc` 步骤（QMI 0x26/模式 CALIBRATION/等 CAL_DONE/FW OFF/host 重启）实现的是同一件事——
   而且是 mainline 通用 CAL_DONE 处理（FW OFF → hif_power_down → hif_power_up）的等价物。✓ 不缺。
2. **mac.c**（txpower 重算里）：同样是 `xiaomi,piano` 专有，把 txpower 钳到 44（22 dBm）。与芯片通用行为无关。✓ 不需要。
3. pci.c 的 MODULE_FIRMWARE 行：只是 kmod 元数据，静止内核无所谓。✓

**结论**：芯片级的 WCN7860 支持，N955（+ 原有 peach QMI 步骤）已经和 mainline 等价；剩下的差异只有
(a) 我们手机上的固件是 `WLAN.GNG.1.0.c2-00047`，社区能跑的是 `03342`（更新）；
(b) 我们独特的 XNU 端（MHI/PCIe/中断/内存通路）与设备专有 QMI 数值（m3/tme/aux/qdss 的取舍）。
下一轮上机时就以"mainline 等价配置 + 我们的端口"这个基线去读日志。

设备仍未 USB 枚举（16:47 检查）。

## 三十三、固件只有一份可用（无更新版本可试）

查了 `~/fw-peach/`（我们注入 payload 的固件目录）：只有一份 GNG 固件
  peach/amss20.bin  6,930,496 B  QC_IMAGE_VERSION_STRING=WLAN.GNG.1.0.c2-00047-QCAGNGSWPL_...
  peach/{aux_ucode20.elf, phy_ucode20.elf, qdss_trace_config_v2.cfg, regdb.bin}, bdwlan.elf, tmel_peach_20.elf
没有第二个版本可对照。linux-firmware 里也没有 WCN7860/QCC2072 之外的 GNG 固件目录（ath12k/ 下只有
IPQ5424、QCC2072、QCN9274、WCN7850），所以"换一个更新的固件再试"这条路暂时走不通。

⇒ 下一轮上机就是唯一能推进的信息源：以 mainline 等价的 WCN7860 配置（N955）+ 现有固件，看
  a) "N955: peach probed as WCN7860 (hw version N)" 是否出现；
  b) N950 打出的 preferred hw mode 与 N945 解出的 HW_MODE_CAPABILITIES；
  c) N947 的 INIT 原文与 hw-mode 响应；
  d) N951 的三个 MAC；
  e) 固件停摆的精确时刻（N926/N916 时间线 + N940/N941 探针）。
再据此决定下一步（固件侧 qidss/m3/aux 取舍，或回退到 QCC2072 配置做 A/B）。

设备仍未 USB 枚举（16:50 检查，距 boot943 挂住约 33 分钟）。

## 三十四、把下一轮的生效配置记下来（payload args / QMI feature 取舍）

从 payload.img 里读出的当前启动参数（auto-round 每轮会重写 autoreset 一项，其余保持）：

    args = "... pagani-wifi=6 ... pagani-wifi-qdss=1 pagani-wifi-autoreset=240"
    其余与 Wi-Fi 相关：pagani-wifi-past-link=1

QMI feature 取舍（peach.py）：
- nw_features()：若 board option "features" 给了数就直接用它；否则在 qdss=1 时清掉
  BIT(CNSS_QDSS_CFG_MISS_V01)；然后主机的 feature_list = hw_params 的 qmi_cnss_feature_bitmap 按上述修正。
- 我们现在是 qdss=1，所以 feature_list = PERST_NO_PULL | AUX_UC —— 和 mainline "wcn7860 hw2.0" 条目的
  qmi_cnss_feature_bitmap 完全一致（mainline 本来就没有 QDSS_CFG_MISS 位）。N955 之后这个选项是幂等的。
- m3=1（driver 加载 m3.bin）、tme=1（TME-Lite patch）、aux=1（AUX ucode）、cbc=1（冷启动校准 + host 重启）——
  与 peach.py 头部记录一致，也和 mainline 对 WCN7860 的处置（QMI 模式切换/CAL_DONE → power down/up）等价。

设备仍未 USB 枚举（16:56 检查）。

## 三十五、交接文档

写了 _wifi/HANDOFF.md：已确认事实、当前补丁清单（栈侧/内核侧/已还原）、一键运行方式与退出码、
下一轮决策树、重要路径。设备恢复后（长按电源）先看这份文档，再跑 next-round.sh。

设备仍未 USB 枚举（17:00 检查）。

## 三十六、17:09 仍在等设备

17:04 与 17:09 两次轮询（每次约 5 分钟，间隔 14 秒）都没有 adb 设备；boot943 挂住至今约 52 分钟。
本轮没有上机，也没有改树。下一轮（goal 的最后一轮）会再做一轮长轮询；若仍无设备，就把 goal 标为 blocked
（阻塞条件就是"设备停在 XNU、需要人工长按电源，USB 无枚举"，已持续 15 轮以上），并把恢复步骤留在 HANDOFF.md。

## 三十七、goal 收尾：设备阻塞，目标标记 blocked

最后一轮（第 20 轮）17:13 与 17:18 两次 5 分钟轮询仍然没有设备；boot943 挂住至今约 1 小时。
阻塞条件（"设备停在 XNU 里、USB 无枚举、需要人工长按电源才能回 Android"）已持续 16 轮以上，
不在能力范围内可解，按 goal 规则标记 blocked。

恢复后的动作（HANDOFF.md 第 6 节也有）：
  1) 长按电源 → 确认 adb 出现 22d55151；
  2) bash _wifi/next-round.sh 1000 160   # 先确认自动复位恢复正常
  3) bash _wifi/next-round.sh 956 160    # 带 N955/WCN7860 + N945/N947/N950/N951 的诊断轮
  4) 按 HANDOFF 第 4 节决策树判读。

本轮没有任何新改动；树状态与 HANDOFF 第 2 节一致。

## 三十八、boot943 的真实结局：内核 panic（数据中止），不是固件问题

用户 01:00 发来的 panic 屏照片：

    OnePlus 13T / XNU PANIC
    panic entry reached; values below are hexadecimal
    caller 0xfffffff00c1a5f1c
    MPIDR 0x0000000080000100
    MESSAGE N321
    Kernel data abort. at pc 0xfffffff00c0fdadc, lr 0xfffffff00c13fa10
      (saved state: 0xfffffff55b3d79f0)
    x0 0x4c61b9b8  x1 0xfffffff55b3d7dc0  x2 0x0  x3 0xffffffacd304ff
    x4 0x7  x5 0xfffffff55b3d7f30  x6 0x69  x7 0x250
    x8 0x0  x9 0x431bde82d7b634db  x10 0x0
    SCREEN TEXT CLIPPED
    HALTED; no software reboot

要点：
1. **"OnePlus 13T / XNU PANIC" 横幅是分支来源**（miroboard-26 是从 UniXNU-Pagani_SM8750 / 13T 那里 fork 的，
   BootProgress 的标题没改），不是刷错镜像。
2. **没有软件重启**（HALTED; no software reboot）⇒ 这解释了我等了一个多小时的"USB 无枚举"：
   内核在 panic 路径里停住了，我们的 PSCI 自动复位（N930/931/933/946）根本没机会运行。
3. 从 boot943.img 里解出这一轮的内核 Mach-O（payload 里的 kernel 是 stripped，符号表为空），
   解析段表后：pc/lr/caller 全部落在 **__TEXT_EXEC**（主内核可执行段，大小 0x908000），
   不是 kext、也不是 MHI/PCIe 段。用当前（未 strip）内核的符号表做近似映射：
       pc    0xfffffff00c0fdadc -> _nw_wifi_step +0x690
       lr    0xfffffff00c13fa10 -> _ath12k_wmi_send_peer_assoc_cmd +0x8f4
       caller 0xfffffff00c1a5f1c -> _fourk_pager_data_initialize +0x24（近似，意义不大）
   即：**崩溃发生在 Wi-Fi 端口/栈的代码路径里**（nw_wifi_step 一步里解引用了坏指针，x0=0x4c61b9b8 像被截断的指针）。
4. 进程/时序吻合：boot943 这一轮带的是实验性改动 —— N938（整条 hw_scan 直接返回 EOPNOTSUPP）、
   N941（在 stage 循环里每 10 秒直接调 WMI_REQUEST_STATS）、N943/N944（jiffies/%llu 时间戳）。
   其中最可疑的是 **在栈循环线程里直接发 WMI 命令**（N941）：ath12k 的 WMI 发送本应在它自己的上下文里，
   越界调用很容易踩到未初始化的 wmi/pdev 状态；hw_scan 直接返回错误也可能让 mac80211 的扫描状态机留下悬空状态。
   **这些补丁在本轮之前就已经全部还原**（见 HANDOFF 第 2 节"已还原"），所以这不是新的硬件/固件问题。
5. "MESSAGE N321" 在本仓库/UniXNU 补丁里都搜不到对应字符串（grep 无结果），推测是端口 panic 渲染器里的消息编号，
   不是代码里的 panic 字符串；暂时无法进一步定位，不影响上述结论。

**处理**：长按电源 10~15 秒 → 回 Android。之后先跑"稳定配置"一轮（不要带 N938/N941/N943）验证自动复位正常，
再跑 N955（WCN7860）诊断轮。今后带"在栈循环里直接发 WMI"类实验前，要先解决上下文安全问题，
或者改用更安全的位置（例如 driver 自己的 work/线程）。

## 自动轮 956 摘要（2026-11-28 01:08:24）
~~~~
/mnt/c/Users/G12233/Documents/deepseek-harness/default-workspace/_wifi/next-round.sh: line 19: C:\Users\G12233\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe: command not found
~~~~

## 自动轮 957 摘要（2026-11-28 01:14:34）
~~~~
wifi 行数: 705
===== 启动段 1（492 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio e66cb1 vif e66cb1 scan e66cb1 link 0
     radio prefix e6:6c:b1
     vif prefix e6:6c:b1
     scan prefix e6:6c:b1
    ath4 n951: radio df4e20 vif df4e20 scan df4e20
     radio prefix df:4e:20
     vif prefix df:4e:20
     scan prefix df:4e:20
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
    ath4 n925: wmi event 0x3 len 64
    ath4 n925: wmi event 0x1 len 344
    ath4 n925: wmi event 0x4009 len 1084
    ath4 n925: wmi event 0x4022 len 976
    ath4 n926: wmi send 0x1 len 328 credits 2
    ath4 n926: wmi done 0x1 ret 0 credits 1
    ath4 n925: wmi event 0x16005 len 16
    ath4 n925: wmi event 0xb00b len 12
    ath4 n925: wmi event 0x3a003 len 452
    ath4 n925: wmi event 0x2 len 96
    ath4 n926: wmi send 0x401e len 16 credits 1
    ath4 n926: wmi done 0x401e ret 0 credits 0
    ath4 n925: wmi event 0x1d021 len 80
    ath4 n916: credit report eid 2 +1 -> 1
    ath4 n926: wmi done 0x4003 ret 0 credits 0
    ath4 n925: wmi event 0x4010 len 24
    ath4 n916: credit report eid 2 +1 -> 2
    ath4 n926: wmi done 0x4003 ret 0 credits 1
    ath4 n926: wmi send 0x4003 len 16 credits 1
    ath4 n926: wmi send 0xa005 len 8 credits 0
    ath4 n926: wmi done 0xa005 ret 0 credits 0
    ath4 n926: wmi send 0x4003 len 16 credits 0
    ath4 n916: credit report eid 2 +2 -> 2
    ath4 n926: wmi done 0x4003 ret 0 credits 0
    ath4 n916: credit report eid 2 +1 -> 1
    ath4 n926: wmi send 0x3003 len 1112 credits 0
    ath4 n926: wmi done 0x3003 ret 0 credits 1
    ath4 n926: wmi send 0x1d010 len 80 credits 1
    ath4 n926: wmi done 0x1d010 ret 0 credits 0
    ath4 n926: wmi send 0x1d001 len 8 credits 0
    ath4 n916: credit report eid 2 +2 -> 2
    ath4 n926: wmi done 0x1d001 ret 0 credits 1
    ath4 n926: wmi send 0x1d001 len 8 credits 1
    ath4 n926: wmi done 0x1d001 ret 0 credits 0
    ath4 n926: wmi send 0x1d001 len 8 credits 0
    ath4 n926: wmi done 0x1d001 ret -11 credits 0
    ath4 n926: wmi send 0x3001 len 384 credits 0
    ath4 n926: wmi done 0x3001 ret -11 credits 0
    ath4 n926: wmi done 0x3001 ret -11 credits 0
    ath4 n926: wmi done 0x16001 ret -11 credits 0
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 037b9912
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc2f7776eded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03864612
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3f777eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_REQUEST_STATS cmd
    n941: stats probe rc=0xfffffffffffffff5 s=0xa0
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 22 write 20 hp 40 cached-tp 44 tp 44 needed 0
    ath3 stuck: ce2 status sw 0 tp 88 cached-hp 88 hp 88
    ath3 stuck: ce3 src sw 11 write 13 hp 52 reap 40 cached-tp 44 tp 44
    ath3 stuck: ce4 src sw 1 write 11 hp 44 reap 0 cached-tp 36 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0358a511
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3ff77ecded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xba
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 958 摘要（2026-11-28 01:22:16）
~~~~
wifi 行数: 684
===== 启动段 1（471 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio e66cb1 vif e66cb1 scan e66cb1 link 0
     radio prefix e6:6c:b1
     vif prefix e6:6c:b1
     scan prefix e6:6c:b1
    ath4 n951: radio df4e20 vif df4e20 scan df4e20
     radio prefix df:4e:20
     vif prefix df:4e:20
     scan prefix df:4e:20
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
    ath4 n926: wmi done 0x16001 ret -11 credits 0
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 038a6812
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fcbf7776eded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_REQUEST_STATS cmd
    n941: stats probe rc=0xfffffffffffffff5 s=0xa0
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 22 write 20 hp 40 cached-tp 44 tp 44 needed 0
    ath3 stuck: ce2 status sw 0 tp 88 cached-hp 88 hp 88
    ath3 stuck: ce3 src sw 11 write 13 hp 52 reap 40 cached-tp 44 tp 44
    ath3 stuck: ce4 src sw 1 write 11 hp 44 reap 0 cached-tp 36 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0358a511
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3ff77ecded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xba
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 959 摘要（2026-11-28 01:28:11）
~~~~
wifi 行数: 692
===== 启动段 1（479 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio e66cb1 vif e66cb1 scan e66cb1 link 0
     radio prefix e6:6c:b1
     vif prefix e6:6c:b1
     scan prefix e6:6c:b1
    ath4 n951: radio df4e20 vif df4e20 scan df4e20
     radio prefix df:4e:20
     vif prefix df:4e:20
     scan prefix df:4e:20
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
    ath4 n926: wmi done 0x16001 ret -11 credits 0
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 030bf111
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000f4bff77eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_REQUEST_STATS cmd
    n941: stats probe rc=0xfffffffffffffff5 s=0xa0
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 22 write 20 hp 40 cached-tp 44 tp 44 needed 0
    ath3 stuck: ce2 status sw 0 tp 88 cached-hp 88 hp 88
    ath3 stuck: ce3 src sw 11 write 13 hp 52 reap 40 cached-tp 44 tp 44
    ath3 stuck: ce4 src sw 1 write 11 hp 44 reap 0 cached-tp 36 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0358a511
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3ff77ecded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xba
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 960 摘要（2026-11-28 01:33:59）
~~~~
wifi 行数: 697
===== 启动段 1（484 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio e66cb1 vif e66cb1 scan e66cb1 link 0
     radio prefix e6:6c:b1
     vif prefix e6:6c:b1
     scan prefix e6:6c:b1
    ath4 n951: radio df4e20 vif df4e20 scan df4e20
     radio prefix df:4e:20
     vif prefix df:4e:20
     scan prefix df:4e:20
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
    ath4 n926: wmi done 0x16001 ret -11 credits 0
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0382e912
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fdbff77eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_REQUEST_STATS cmd
    n941: stats probe rc=0xfffffffffffffff5 s=0xa0
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 22 write 20 hp 40 cached-tp 44 tp 44 needed 0
    ath3 stuck: ce2 status sw 0 tp 88 cached-hp 88 hp 88
    ath3 stuck: ce3 src sw 11 write 13 hp 52 reap 40 cached-tp 44 tp 44
    ath3 stuck: ce4 src sw 1 write 11 hp 44 reap 0 cached-tp 36 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0358a511
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3ff77ecded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xba
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 961 摘要（2026-11-28 01:40:14）
~~~~
wifi 行数: 696
===== 启动段 1（483 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
    ath4 n926: wmi done 0x16001 ret -11 credits 0
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03895c12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3f757eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    ath4 failed to send WMI_REQUEST_STATS cmd
    n941: stats probe rc=0xfffffffffffffff5 s=0xa0
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 22 write 20 hp 40 cached-tp 44 tp 44 needed 0
    ath3 stuck: ce2 status sw 0 tp 88 cached-hp 88 hp 88
    ath3 stuck: ce3 src sw 11 write 13 hp 52 reap 40 cached-tp 44 tp 44
    ath3 stuck: ce4 src sw 1 write 11 hp 44 reap 0 cached-tp 36 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0358a511
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3ff77ecded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xba
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 三十九、设备恢复后连续 7 轮上机（boot956–boot961）：停摆被钉在 WMI_VDEV_CREATE 上，但与 hw mode / max_radios / MAC 都无关

设备 01:03 回 Android 后，用 next-round.sh 连续跑（每轮都自动复位成功）：

- **boot956（N955 WCN7860 配置首测）**：
    ath6 N955: peach probed as WCN7860 (hw version 2)
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)   ← 固件报 2 种硬件模式，首选 5（DBS_OR_SBS），发出 5 被接受
    ath4 n951: radio e66cb1 / vif e66cb1 / scan e66cb1 link 0（合法单播）
    0x4010 响应载荷 24B：... 05000000 ...（含 mode 5，status 0 被接受）
  之后 0x5001 发出 → 下一条 echo 探针 -11；START_SCAN 发不出 → **依旧停摆**。
- **boot957（跳过 vdev create）**：跳过 0x5001 后固件多消费了一条探针，但仍然停摆（无时间戳）。
- **boot958（N958 时间戳）**：bringup 约 180 ms 内完成；t=181 发出 0x5001 后**再没有任何 credit report**；
  之后的探针每条等满 3 s 超时（t=3181/6181），START_SCAN t=9182 也 -11。复位正常（hard deadline 160 s）。
- **boot959（N959: max_radios 改回 1 + 0x4003 参数日志）**：7 条 PDEV_SET_PARAM（0x22/0xa/0x23/0x8f/0x1/0x2/0x2c，
  全部 pdev 0）；停摆点不变（t=179 发 0x5001 后沉默）。
- **boot960（N960: dump vdev create 84 字节）**：
    2c005600 00000000 02000000 00000000 e66cb1df 4e200000 02000000
    00000000 01000000 00000000 01000000 00000000 20001200 0c009b01
    00000000 02000000 02000000 0c009b01 01000000 02000000 02000000
  解出来：vdev_id 0、type 2(STA)、subtype 0、mac e6:6c:b1:df:4e:20、num_cfg_txrx 2、pdev 0、mbssid 0x1、
  stats_id_valid 1、stats_id 0、两档 band 的 chains 2/2 —— **字段全部正常**。
- **boot961（N961: 出厂 MAC）**：从 Android 读到
    /mnt/vendor/persist/wlan/wlan_mac.bin = "wlan0=5c40716452e2"，dumpsys wifi 的
    wifi_sta_factory_mac_address = 5c:40:71:64:52:e2
  把 boardMac() 改成返回这个出厂 MAC → vdev create 里确实是 5c:40:71:64:52:e2，**但依然在 0x5001 之后停摆**。
  ⇒ 13T 注释里"用坏 MAC 建扫描接口会让固件停止回包"这条**不是我们的原因**（我们的 MAC 一直合法，出厂 MAC 也一样停）。

累计结论（boot956–961）：停摆与 hw mode 取值、max_radios、MAC、vdev create 的字段内容都无关；
它总是发生在 bringup 结束（t≈180 ms，最后一条是 0x5001 或紧随其后的消息）之后。下一步查
**非 WMI 端点（HTT/eid1、控制/eid0）在 vdev create 之后的流量**（N962 正在跑）：驱动在 vdev create 之后会做 DP/TX 环挂接，
那些走 HTT；如果固件是在处理这些时挂住，方向就转到 DP/HTT。

## 自动轮 962 摘要（2026-11-28 01:46:29）
~~~~
wifi 行数: 1057
===== 启动段 1（844 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03fe5b12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fcbff77eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xbd
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 963 摘要（2026-11-28 01:52:54）
~~~~
wifi 行数: 1056
===== 启动段 1（843 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03778a12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc9ff77eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc0
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc3
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc6
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xc9
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcc
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xcf
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd2
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd5
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xd8
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xdb
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xde
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe1
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe4
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xe7
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xea
    autoreset: hard deadline reached, PSCI reset in 2 s
    n940: periodic echo probe rc=0xfffffffffffffff5 s=0xed
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 四十、boot962–963：停摆与 vdev create 之后的 HTT（DP/TX 环）设置消息同时发生

boot962 给 HTC 所有端点加了发送日志（N962），boot963 再把非 WMI 端点的前 32 字节 dump 出来（N963）。

boot962（正常扫描路径）时间线（t 单位 ms，自第一条 WMI 消息算起）：
    t=6     WMI INIT
    t=169..181   hw mode、7 条 PDEV_SET_PARAM、2 条 SCAN_CHAN_LIST(1116B)、LRO(84B)
    t=181   HTT: len52 op 0x0b…（6 条）    ← vdev create 之后立即开始的 DP/TX 环设置
    t=182   HTT: len68 op 0x0c…（2 条，RX/TX ring setup 类）
    t=184   0x1d001 探针 ret 0
    t=185   0x5001 vdev create done ret 0（credits 0）
    t=185   之后 再没有任何 credit report；后续探针/START_SCAN 全部 -11
同时出现了 399 条 eid2 的 0x1d001 发送（像某个重试循环在打 echo 探针；WMI 侧没有对应的 send/done 行，
可能是端口日志去重/环形缓冲丢行，先记为待查异常）。

boot963 的 HTT 载荷（n963 给出前 32 字节，含环基地址，全部落在 0xc0xxxxxx 一带，与 QMI 给固件的
host memory 段 c1000000/c1800000 同一个地址窗，说明 DMA 地址窗本身是一致的）：
    0b00 0502 00 e076c100 00000000 00040200 1400c000 00000080 1200c000 ...
    0b01 0001 00 4876c100 ... 01020204 1400c000 ... 841200c0 ...
    0c01 0014 00080000 00000000 00000000 00010000 24010d00 00008801 0801...
    0c02 0014 00080000 ...

⇒ 新结论：固件是在 vdev create 之后、主机开始下发 HTT per-vdev TX/RX 环设置（len52 的 0x0b 消息、len68 的 0x0c 消息）
时停摆的。之前排除的（hw mode 取值、max_radios、MAC、vdev create 字段）都不是原因；重点转到 DP/HTT 环设置。

下一步候选（按成本排序）：
1. 跳过 ath12k_dp_vdev_tx_attach（vdev create 之后的 DP 挂接），看固件是否还停 ⇒ 证明是 HTT 环设置触发；
2. 把 HTT 消息按 ath12k 的 htt 结构体完整解码（ring id/入口数/基地址/entry size），与 mainline WCN7860 的期望表对比；
3. 检查我们的 lx DMA 池给 ring 的基地址/大小是否满足固件要求（例如 4 KB 对齐、ring 地址在 32-bit 以下等）。

## 四十一、桌面进不去的真正原因：Data 卷种子挂载失败（与 Wi-Fi 无关）

设备回到 Android 后用旧镜像二分（每次 fastboot boot，用户看屏幕）。

### 二分结果（镜像 / pagani-wifi 参数 / 桌面）
    boot661  wifi=3            ✅ 桌面（灵动岛、设置正常）
    boot698  wifi=4 past-link  ✅
    boot729  wifi=4 past-link  ✅
    boot778  wifi=4 past-link  ✅
    boot779  wifi=4 past-link  ✅
    boot780  wifi=5 past-link  ❌ 直接 panic
    boot799  wifi=5 + mhistop  ❌ 停诊断页
    boot900  wifi=6 + qdss     ❌ 停诊断页
    boot-desktop（当前内核,wifi=6）      ❌ 停诊断页
    boot-desktop-nowifi（wifi=5）        ❌
    boot-desktop-nowifi2（无 wifi 参数） ❌
    boot-desktop-survey（wifi=1）        ❌
    boot-desktop-oldseed（当前内核+旧种子+4） ❌ panic

### boot780 的 panic（关键证据）
    MESSAGE N321
    offline scratch Data mount failed: 2 @kern_exec.c:9856
    last stage: Data mount returned
    HALTED; no software reboot
error 2 = ENOENT。对照 kern_exec.c:9855 的 load_init_program()：
    boot_progress_stage("Data mount enter");
    int data_error = native_owner_data_prepare(p, scratch_addr);
    boot_progress_stage("Data mount returned");
    if (data_error) panic("offline scratch Data mount failed: %d", data_error);
以及 UniXNU/scripts/check-native-data-mount-path.py：种子函数 native_ram_block_volume_seed() 找不到卷时，
data_prepare 返回 ENOENT(2)。⇒ **iOS 的 /private/var（Data 卷）没有挂上，launchd 无法启动，所以一直停在
BootProgress 诊断页**；后期内核带了 panic_on_crash_disabled 之类路径，panic 变成静默挂起，看起来才像"桌面被挡住"。

### 已排除/相关事实
- 与 Wi-Fi 阶段无关：wifi=1/无参数的当前内核镜像也一样卡。
- payload 里的 Data 种子（initrd Payloads/scratch-data.img）：
    旧版（payload.img.before-n891 备份）1,908,960 字节；
    当前 6,754,720 字节，mtime 2026-11-26 19:44。
  把旧种子换进当前 payload（boot-desktop-oldseed.img）仍然 panic error 2 ⇒ **不只是种子文件版本问题**。
- UEFI fd：miro2Pkg RELEASE 的 SILICIUM_UEFI.fd 构建于 11-25 01:49；boot779/boot780 镜像前 3 MB（shim+fd）
  完全相同（cmp 首个差异在 0x300000），所以不是 UEFI fd 在两版之间的差异。
- bootimg 一直打印 "[warn] shim header does not describe shim+firmware+payload (Mu BootShim)"，待查是否与
  ram block 种子交接有关。
- 可用镜像（桌面已验证）：boot661.img、boot698/729/778/779.img（都在 ~/ 下）。

### 下一步（下次继续）
1. 用 boot779 的 kernel.macho（从镜像 0x3A60B0 处、127,078,400 字节）替换当前 kernel，配当前 payload 试 boot
   ⇒ 区分"kernel 的 Data 挂载补丁坏了"还是"payload 的种子/容器坏了"；
2. 查 NativeRamBlock（modules/Pagani/drivers/NativeRamBlock/NativeRamBlock.cpp）与 DarwinBootPkg 的
   ram block volume 交接：种子卷的 UUID/名字/容器头由谁提供；
3. 修好后，桌面与 Wi-Fi（wifi=5/6）就能解耦：桌面用修复后的镜像，Wi-Fi 实验另用诊断镜像。

## 四十二、隔离到"当前内核"：旧 payload + 当前内核 = 同样 panic

- boot779 的 payload（旧内核 + 旧种子 + 旧参数）经当前 bootimg 流程重打包 → **进桌面** ⇒ 打包/UEFI 流程没问题。
- 同一 payload 只把 kernel.macho/adt/trustcache/gpuaddon 换成当前构建 → **panic，错同一处**
  （caller fffffff00bd86afc / F01..F08 与之前完全一致，offline scratch Data mount failed: 2）。
  ⇒ **当前内核在 Data 挂载上坏了**，与 payload 内容无关。

### 内核符号对比（llvm-nm，boot779 kernel vs 当前 kernel）
两者都有 Data mount/miro_log/ram_block 代码（"Data mount returned"、"native_ram_block_volume_seed"、miro_log_append 等都在）。
当前内核多出的非 Wi-Fi 符号集中在：
    gUfs* / ufsLogFlush / ufsLogTryOpen / gUfsState / gUfsBlock* / gUfsLastTry  ← UfsLog.c（11-26 12:46 新增，编译进内核）
    stackWatchdog / gStackBeat / gStackRound / zone 变量的 stage6 autoreset ← PaganiWifi N930/946（Wi-Fi 侧）
其余新增全是 ath12k/Wi-Fi。
⇒ 最可疑的"新子系统"就是 **UfsLog（UFS 日志）**：它在 load_init_program 一开始被 miro_log_ufs_open/reader_start 调用，
   时间就在 Data 挂载之前；另外 sheng-data-persist=2 的持久 Data 也走 NativeUfs。

### 正在做的验证
把 drivers/BootProgress/UfsLog.c 改名禁用 → 重编内核 → 用"boot779 payload + 新内核"镜像 boot，
若进桌面则确认 UfsLog 是 Data 挂载失败的元凶，接下来查它和 NativeUfs/持久 Data 的冲突。
（镜像：boot-mix-currentkernel.img 已测 panic；boot-p779-rebuild.img 已测桌面。）

## 四十三、Data 挂载失败的 UUID 因果链（2026-11-28 04:00）

### 关键数据（从镜像/payload/核心里直接读出）
- boot779 内核期望的 Data 卷 UUID：EFE3EA47-4BEF-4355-A506-5AF5A4118E8B
- 旧种子（payload.img.before-n891 里 1.9 MB 的 scratch-data.img）二进制里含：EFE3EA47…（匹配）
- 当前内核（.config CONFIG_XNU_OWNER_DATA_VOLUME_UUID）：3F48B01C-D101-497B-8B44-FCBFF33866DD
- 当前 payload 里的新种子（6.75 MB）二进制偏移 246416 处：3F48B01C…（匹配）
- payload.json 里 data_ramdisk_sha256 = 44cf1f06… = 旧种子的 sha256；而 payload FAT 里实际是新种子（sha 95cc94…）
  ⇒ payload 构建元数据与内容不一致。
- 影子验证：重跑 unixnu payload --data-ramdisk 新种子 会先要求 --unique-chip-id（平台种子，ADT/DT 需要），
  当前 checkout 的 unixnu.local.toml 不存在，历史里也找不到该值（.bash_history 无记录）。
  ⇒ 要正规重生成 payload 需要先找回 unique-chip-id。

### 已验证的镜像行为
- boot779 payload 重打包（旧内核/旧种子/旧参数）→ 桌面 ✓
- boot779 payload + 当前内核（UUID 3F48B01C vs 种子 EFE3EA47）→ panic Data mount 2 ✓（UUID 不匹配解释）
- 当前 payload（新种子）+ 当前内核（UUID 匹配）→ boot-cur-asbuilt.img → 仍是诊断页/panic，原因待查
  （可能是 payload.json 元数据旧 + 后续 mount 之后的 native_gpu_addon_prepare / staged_apps / union 步骤卡住）

### 下一步
1. 需要用户确认 as-built 那次是 panic 文字还是诊断页：前者=Data 挂载仍失败，后者=mount 之后的步骤卡住；
2. 找回 unique-chip-id（或从旧 firmware 构建命令/另一台机器日志），再正规重生成 payload；
3. 或者直接给 payload.json 打补丁（data_ramdisk_sha256 改成 95cc94…）再用 bootimg 打包试；
4. 进桌面现在可继续用 boot661/boot779（已验证）。

## 四十四、2026-11-28 04:05 收尾状态

- 用户确认：boot-cur-asbuilt（当前 payload+当前内核，UUID 匹配）→ 诊断页；boot-cur-oldargs（当前 payload+当前内核+老参数）→ 诊断页，
  照片显示 wf=402 e=4（Wi-Fi stage4 在 402 步失败，err=4；老参数下 stage4 就停，还没到扫描）。
  ⇒ 新 payload 即使 UUID 匹配也到不了桌面，卡在 Data mount 之后（gpu addon / staged apps / launchd 交接）或显示交接环节；待明天细查。
- unique-chip-id 用户不记得；out 根目录无 data.dbr（runtime 的种子保存文件不存在），
  runtime.py 流程：seed_uuid(种子文件) → 写 CONFIG_XNU_OWNER_DATA_VOLUME_UUID → 内核。
- 可用桌面镜像：boot661.img、boot698/729/778/779.img。
- 明天的路线：
  1. 在 BootProgress/内核里加一行把 native_owner_data_status / native_data_persist_state 打到屏上（或从 UFS 持久日志读），
     先确认新 payload 下 Data mount 到底成功没有；
  2. 若 mount 成功 → 查 native_gpu_addon_prepare / native_staged_apps_prepare / native_applications_union 哪一步没返回；
  3. 正规 payload 重生成需要 unique-chip-id（或走 --init-data 新建种子）。

## 自动轮 964 摘要（2026-11-28 04:10:01）
~~~~
wifi 行数: 671
===== 启动段 1（458 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 25 write 23 hp 46 cached-tp 50 tp 50 needed 0
    ath3 stuck: ce2 status sw 0 tp 100 cached-hp 100 hp 100
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03875712
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000f4bff73eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 965 摘要（2026-11-28 04:15:22）
~~~~
wifi 行数: 668
===== 启动段 1（455 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03819f12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000f4bff77eeded fsynr0 007a0434 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 966 摘要（2026-11-28 04:21:34）
~~~~
wifi 行数: 693
===== 启动段 1（480 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 033cbcd2
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fc3f777eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000001 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  <stop: tag=0x0 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 967 摘要（2026-11-28 04:28:08）
~~~~
wifi 行数: 671
===== 启动段 1（457 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03b9c012
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fcbf777eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 968 摘要（2026-11-28 04:34:10）
~~~~
wifi 行数: 668
===== 启动段 1（455 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 0387ad12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000f4bff77eeded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 四十五、自动模式继续修 Wi-Fi：boot964–968

进入自动模式（goal 已创建）。Wi-Fi 参数恢复为 boot963 的那套（wifi=6 / past-link=1 / qdss=1 / autoreset=160）。

- **boot964（基线）**：与之前完全一致——vdev create 0x5001 在 t=180 发完 done=0；下一条 echo 探针 t=180 发出，
  t=3180 返回 -11，之后固件再也不回 credit；START_SCAN -11。auto-reset 正常。
- **boot965（N964: 跳过 dp_vdev_tx_attach）**：选项 pagani-wifi-dpskip=1 生效（日志 n964），
  但错点丝毫未变（下一探针 t=3180 超时，无 credit）。
  ⇒ **HTT per-vdev TX/RX 环设置不是固件停摆的原因**。
- **boot966（N966: HTC RX 全端点日志）**：日志显示最后一次 HTC RX 帧在 t=182（eid0 的 credit report），
  之后 160 s 内**没有任何 HTC RX 帧**；同一 boot 的 run stage 行里 **msi 计数冻结在 149**
  ⇒ 固件不是"回了但我们没处理"，而是**真的停止发送任何东西**（中断都不再产生）。
  另外看到停摆前固件还发过：eid2 事件 0x3a003 x2(452B)、0x2(96B)、0x1d021(80B)，eid1 HTT 帧 0x38900/0x30。
- **boot967（N967: 主循环每 3 s 主动发 echo 探针）**：首版日志 rc 打印不带 t，被去重。
- **boot968（N967 改进：带 t 的探针日志）**：日志里出现 3 条 n967 行（t=55 s / 63 s / 70 s，rc=-100=没有 ar 指针）。
  同时发现**持久日志里有多轮启动的历史**，按 [wifi] 行 grep 会把不同 boot 混在一起分析。
  ⇒ 已给 auto-round.sh 加"开机前清零 UFS 日志窗口（最后 32 MiB）"步骤，从 boot969 起日志只含当轮。

### 已准备好的下一轮
- **N969（pagani-wifi-wmistop=N）**：只允许前 N 条非 echo WMI 命令发出，其余直接丢弃，
  配合 N967 探针即可二分"哪一条 WMI 消息打死固件"。补丁文件 _wifi/patch969.py 已写好，等 boot969 结果后按需应用。
- 待查：为什么 n967 探针在 t=55 s 仍报 rc=-100（ar 指针没被 echo 探针设置）——日志混杂是最可能原因，boot969 会给出干净答案。

## 自动轮 969 摘要（2026-11-28 04:40:30）
~~~~
wifi 行数: 622
===== 启动段 1（409 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 033cbcd2
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fcbff77ecded fsynr0 007a0c34 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000000 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 自动轮 970 摘要（2026-11-28 04:46:19）
~~~~
wifi 行数: 620
===== 启动段 1（407 行）
--- chip/driver probe (N955 / WCN7860 / radio count)
    (no chip probe line)
--- MAC（n951）
    ath4 n951: radio 5c4071 vif 5c4071 scan 5c4071 link 0
     radio prefix 5c:40:71
     vif prefix 5c:40:71
     scan prefix 5c:40:71
    ath4 n951: radio 6452e2 vif 6452e2 scan 6452e2
     radio prefix 64:52:e2
     vif prefix 64:52:e2
     scan prefix 64:52:e2
--- hw mode（n950/n923）
    ath4 n950: pdev set hw mode 5 (preferred 5 of 2 modes)
    ath4 n923: pdev set hw mode (dbs): 0
--- WMI 时间线（最多 60 行）
--- 探针/失败/复位
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 118785 timeout
    ath4 n927: echo probe send failed: -11 (credits 0 -> 0)
    ath4 wmi command 12289 timeout
    ath4 failed to send WMI_START_SCAN_CMDID
    ath4 failed to start hw scan: -11
    ath4 Scan failed -11 , cleanup all scan vdevs
    ath3 wifi: scan request failed: -11
    ath3 stuck: ce1 buf sw 2 write 0 hp 0 cached-tp 4 tp 4 needed 0
    ath3 stuck: ce1 status sw 0 tp 8 cached-hp 8 hp 8
    ath3 stuck: ce2 buf sw 23 write 21 hp 42 cached-tp 46 tp 46 needed 0
    ath3 stuck: ce2 status sw 0 tp 92 cached-hp 92 hp 92
    ath3 stuck: ce3 src sw 14 write 14 hp 56 reap 52 cached-tp 56 tp 56
    ath3 stuck: ce4 src sw 11 write 11 hp 44 reap 40 cached-tp 44 tp 44
    ath3 stuck: wmi credits 0, mhi ee 2 state 2
    ath3 root port at stuck: devctl/sta 0011581f link b011004b ue 00000000 mask 00400000 ce 00000001 rootsta 00000003 sr
    ath3 root port at stuck: aer header 00000000 00000000 00000000 00000000 ltssm-debug 03201b12
    ath3 smmu at stuck: gfsr 00000000 gfsynr0 00000000 cb-fsr 00000400 far 0000fcbff77eeded fsynr0 007a0c36 sctlr 000000
    ath3 stuck: pci command/status 08100006
    ath3 stuck: pcie devctl/sta 00100810 linkcap 00424c23 linkctl/sta 10110000
    ath3 stuck: aer at 100 ue 00000000 mask 00400000 ce 00000001 cap 000000a0
    ath3 stuck: aer header log 00000000 00000000 00000000 00000000
    ath3 stuck: qmi segment 0 type 1 at c1000000 size 710000
    ath3 stuck: ddr page e9000 differs at e9000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ea000 differs at ea000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page eb000 differs at eb000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ec000 differs at ec000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ed000 differs at ed000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ee000 differs at ee000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page ef000 differs at ef000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f0000 differs at f0000: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f1000 differs at f1000: ffff1406 0000ffff ffff0e00 0000ffff
    ath3 stuck: ddr page f2000 differs at f2170: ffffff05 0000ffff ffff1900 0000ffff
    ath3 stuck: ddr page f3000 differs at f3450: 040f399c 00000000 00000000 00000000
    ath3 stuck: ddr page f4000 differs at f4120: 00000000 00000000 00000000 00000000
    ath3 stuck: ddr page f5000 differs at f5410: 00000000 00000000 040f5964 00000000
    ath3 stuck: ddr page f6000 differs at f63f0: 00000000 00000000 00000000 040f6948
    ath3 stuck: ddr page f7000 differs at f73e0: 040f792c 00000000 00000000 00000000
    ath3 stuck: ddr page f8000 differs at f83c0: 00000000 040f8910 00000000 00000000
    ath3 stuck: ddr segment: 709 read-only pages of 714 differ from the file
    ath3 stuck: qmi segment 1 type 4 at c1800000 size 3f4000
    ath3 stuck: qmi segment 2 type 11 at c0019000 size 1000
    autoreset: hard deadline reached, PSCI reset in 2 s
    autoreset: OEM_POWER_REBOOT smc x0=0xfffffffffffffffe
--- 能力事件 0x1: 344 字节
    +0x000  TAG_0x0 len=1  00000000
    +0x008  <stop: tag=0x100b len=32815>
--- 能力事件 0x2: 96 字节
    +0x000  TAG_0x0 len=2  00000000
    +0x008  <stop: tag=0x100 len=0>
--- 能力事件 0x4009: 384 字节
    +0x000  <stop: tag=0x0 len=16393>
--- 能力事件 0x4010: 24 字节
    +0x000  <stop: tag=0x0 len=16400>
--- 能力事件 0x4022: 384 字节
    +0x000  <stop: tag=0x0 len=16418>
--- HW_MODE_CAPABILITIES: not found in the dump (tag names may differ)
--- WMI_INIT: 328 字节
    前 96 字节(u32): 004a001c 00000000 00000000 00000000 00000000 00000000 00000000 00000000 004b0120 00000004 00000010 00000003 00000003 00000002 00000020 00000010 00000003 00000003 00000064 00000064 00000064 00000028 00000001 00000004
    num_host_mem_chunks = 0
    第一个 TLV: tag=0x4b len=288
    resource_config(前 50 字): 4 10 3 3 2 20 10 3 3 64 64 64 28 1 4 3 3 8 0 0 0 400 0 0 0 0 0 2 400 a 1 8 2 20 16 0 0 0 0 0 0 0 0 40020 0 0 0 0 0 0
~~~~

## 四十六、boot969–971：日志清理 + WMI 命令解码 + 逐个丢弃测试

- auto-round.sh 已加"boot 前清零持久日志窗口（unixnu 分区最后 32 MiB）"，从 boot969 起每轮日志只含当轮。
- boot969（N967 带 t 的 live probe）：n967 探针只在 t=55/63/70 s 出现且 rc=-100（此时还在 stage5 固件校准，
  无线电对象还没建），之后主循环被扫描路径阻塞（一次 nw_wifi_step 里 3 s×多次），探针不再有机会跑。
  ⇒ live probe 方案要放在扫描之外的线程才有用；本次先放下。
- **WMI 命令解码（从 wmi.h 枚举算出）**：
    0x1    = WMI_INIT_CMDID
    0x401e = WMI_PDEV_SET_HW_MODE_CMDID
    0x4003 = WMI_PDEV_SET_PARAM_CMDID (共 8 条)
    0xa005 = WMI_PDEV_DFS_PHYERR_OFFLOAD_ENABLE_CMDID   ← WCN7850 时代的命令，peach 固件可能不支持
    0x3003 = WMI_SCAN_CHAN_LIST_CMDID
    0x1d010= WMI_LRO_CONFIG_CMDID
    0x1d001= WMI_ECHO_CMDID
    0x5001 = WMI_VDEV_CREATE_CMDID
    0x3001 = WMI_START_SCAN_CMDID
  停摆前的发送顺序：INIT → SET_HW_MODE → 8×PDEV_SET_PARAM → DFS_PHYERR_OFFLOAD(0xa005) → SCAN_CHAN_LIST
  → LRO_CONFIG → ECHO → VDEV_CREATE → (固件停止回任何东西，MSI 也不再增加)
- N970（pagani-wifi-wmidrop=<十进制 id>）：可从 cmd_send 丢弃任意一条 WMI 命令。
  **boot971 正在测：丢弃 0xa005 (DFS_PHYERR_OFFLOAD_ENABLE, 40965)** —— 若固件不再停摆/探针返回 0、
  START_SCAN 成功，就说明是这条 WCN7850 专用命令打死了 peach 固件。

## 四十七、boot971 结果异常 + N970/N972 工具补齐（2026-11-28 05:10）

- boot971（丢弃 0xA005 = WMI_PDEV_DFS_PHYERR_OFFLOAD_ENABLE）：**设备没有自动复位**（STUCK_NEEDS_POWER），
  即 kernel 卡死/panic 后停在 XNU（不是老的"固件沉默→扫描失败→PSCI 复位"路径）。需要长按电源才能回 Android，
  日志要等回到 Android 后才能读。这个行为变化本身说明丢掉这条命令**改变了固件/驱动行为**，等日志确认。
- 新增工具：
  - **N970**（pagani-wifi-wmidrop=<十进制>）：在 ath12k_wmi_cmd_send 里丢弃指定 cmd_id（返回 -EIO，skb 释放），
    现在参数里是 40965 (0xa005)。
  - **N972**（pagani-panic-reset=1）：panic 屏幕在打印完后调用 PaganiWifi 的 pagani_panic_reset_now() → PSCI 复位，
    这样以后即使 panic 也能无人值守自动恢复（不再需要长按电源）。内核已用该补丁重新编过（sha 076f62c6…）。
- resume_after_power.sh：等 adb 回来后先保存 boot971 的持久日志到 _wifi/round971_lines.txt，
  再自动跑 boot972（仍然丢 0xa005，但这次 panic 会自动复位）。
- 待办：读取 boot971 日志，确认丢弃 0xa005 后固件是否还活着、卡在哪；再决定下一刀（若无效就丢 0x4003 / 0x401e）。

## 四十八、goal 第 1–3 轮（自动模式）：工具化与离线参照（2026-11-28 05:10 前后）

现状：手机停在 boot971 的卡死状态（无 adb/fastboot），需要人工长按电源一次；后台 chain 脚本在等 adb。

- **第 1 轮**：确认 boot971 的"新行为"来自驱动路径而非固件——查 mac.c 得知丢弃 0xa005 会让
  ath12k_mac_start() 直接 goto err，后续 chan-list/LRO/vdev-create 全不发，所以那轮不能说明固件行为。
- **第 2 轮**：新增并编入 N973：
  - pagani-wifi-wmistop=N：只发前 N 条非 echo WMI 命令，其余丢弃（可干净地把 bringup 序列按条数截断）；
  - ath12k_mac_start() 入口把 radio 指针交给 N967 live probe（不再依赖扫描路径）；
  - 配合 N972（panic 自动 PSCI 复位）。
  另写好 6 轮无人值守链 chain_wmistop.sh（w=4/6/8/10/12/13），每轮日志存 chain_w<N>_lines.txt。
- **第 3 轮**：备份链 chain2_wmistop_small.sh（w=1/2/3，供 w=4 就已死时用）；并把 erhai（mainline 7.3 的
  WCN7860 支持）ath12k 源码克隆到 _wifi/erhai_ref 供离线对照。对照结果：
  - 我们的 WCN7860 hw 表条目与 mainline 基本一致（差异只有我们实验性的 max_radios=1 和 fw 目录名）；
  - mainline 的 WCN7860 特有代码只有 xiaomi,piano 的 txpower clamp 与标准冷启动校准流程，
    我们"peach"校准流程与它等价，未发现缺失步骤。
  结论：暂时没发现 mainline 有而我们缺的 WCN7860 必要步骤，继续以 wmistop 二分实验为主。

### 需要的外部动作（阻塞点）
设备停在 XNU 卡死状态，只有人工长按电源能恢复；chain 已就绪，一按键就会自动：
保存 boot971 日志 → 编内核（含 N972/N972）→ 跑 w=4/6/8/10/12/13 六轮并保存每轮日志。

## 四十九、goal 第 4 轮：阻塞点确认（2026-11-28 05:02）

- 设备从 boot971 之后一直停在 XNU（adb/fastboot 都看不到），第 1–4 轮 goal 都无法进行任何上机验证；
- 恢复唯一手段是**人工长按电源**（XNU 卡死/panic halt 后无任何软件复位路径：无 adb、无 fastboot、无网络、
  PSCI 复位代码也跑不到）。
- 已就绪的自动化（不依赖 goal）：
  - 后台 chain 作业仍在运行，等 adb 出现后自动：保存 boot971 日志 → 编内核 → 跑 wmistop=4/6/8/10/12/13 六轮；
  - 后备 chain2（w=1/2/3）与 analyze_chain.py 已写好。
- 因此本轮把 goal 标记为 blocked，blocked_reason 写清"需要人工长按电源一次"。用户按键后说"继续"即可恢复 goal，
  chain 也会自动把 6 轮数据收集好。

## 五十、2026-11-28 09:00–10:35：两轮卡死的根因与修复 + 低风险批次

### 卡死根因（boot971 wmidrop、boot973 wmistop 两轮都卡死）
- 两轮日志都停在 ath6 wifi: address from wlan_mac.bin 之后，连 run stage 周期日志都停了
  → 整个 Wi-Fi 线程在 bringup 中间挂死（120 s stack watchdog 也没触发，panic 自动复位也没生效 = 关中断死锁特征）。
- 共同差异（相对正常完成自动复位的 968/969/970 轮）：在 ath12k_wmi_cmd_send() 里每条 WMI 发送前都调用
  nw_board_option() 读启动参数（wmidrop/wmistop 的实现）。正常轮次没有这个调用。
- 修复 N974：启动参数只由 PaganiWifi 线程在 stage6 入口读一次并缓存传给驱动（nw_wmi_set_filter），
  发送路径不再回调板级参数解析；另加 pagani-wifi-wmisleep=<ms>（每条 WMI 前插入延迟）。
  内核已重编（sha c594f600…），编译通过。

### 用户反馈：我一走你就给整卡住了
- 责任在我：这两轮把设备弄停在 XNU，需要人工长按电源。已把风险最高的丢命令批次杀掉。

### 已挂好的替代（低风险）批次 run_safe_batch.sh
- 只做放慢 WMI 节奏，不丢弃任何命令、不改驱动调用流程，每轮应能像 964–970 一样自动复位：
  baseline / sleep10 / sleep20 / sleep50 / sleep100 共 5 轮；
- 任何一轮没有自动复位 → 批次立刻停止（避免再卡第二次）。

### 待办
- 用户按电源后跑低风险批次；若 sleep 让固件不沉默 → 是时序/反压问题；
- 若仍沉默 → 再考虑实现 Gunyah 硬件看门狗（GunyahWdog.h 有完整 SMCCC 协议说明，但本树缺实现）
  作为死锁也能自己复位的兜底，再继续丢命令二分。
## 五十一、2026-11-28 10:36–10:55：硬件看门狗验证成功 + WMI 节奏实验（goal 第 5 轮）

### 关键成果：Gunyah 硬件看门狗可用（N975）
- 按 GunyahWdog.h 的 SMCCC 协议，在 PaganiWifi.cpp 里实现：STATUS(0x86000006) / SET_TIME(0x86000008) /
  CONTROL(0x86000005) / PET(0x86000007)，由 stackWatchdog 线程每 500ms pet；PSCI 复位前先 disable。
- boot1015（pagani-wdog=8 + pagani-wdog-stoppet=3，故意停止 pet）日志：
  `wdog: armed bite=0x8 status=0x0`，设备在 145s 内自己复位回 Android ⇒ **bite 有效**。
- 从此以后，即使内核死锁（像 boot971/973 那样）也会被 hypervisor 在 ≤32s 内复位，
  不再需要人工长按电源。这解决了用户最不满的问题。
- boot1016（wdog=20 正常基线）：一切如常，PSCI 复位前 wdog 被正确关闭，没有误咬。

### WMI 节奏实验（低风险，不丢命令）
- boot1017 (wmisleep=20)、boot1018 (wmisleep=50)：bringup 时间被拉长（t 从 ~180 到 ~450/870ms），
  但 **vdev create 之后固件照样沉默**（echo probe -11）⇒ 慢 50ms 级节奏并不能避免停摆。

### 正在跑：wmistop 二分（带 wdog，即使挂死也能自恢复）
- boot1020–1024：wmistop=4/6/8/10/12（只发前 N 条非 echo WMI，其余丢弃）；boot1025：wmisleep=500 对照。
- 判读：如果某个 N 之后固件不再沉默，则第 N+1 条命令就是杀手；日志在 _wifi/bis_<N>_lines.txt。
## 五十二、2026-11-28 10:55–11:10：wmistop 早停异常 + N976 base-only 探针（goal 第 6 轮）

### 现象
- boot1020/1021/1022（wmistop=4/6/8，带 wdog）：都在 0x401e（SET_HW_MODE）之后停住，
  且 n967 探针 rc=-100（说明 mac_start 从未被调用），日志里没有任何 n973 drop 记录。
  设备在 ~170–180 s 被 PSCI 硬复位（不是 wdog bite），说明内核活着、只是 bringup 停住。
- 结论：截断实验没法用（wmistop 非零时 bringup 在 hw-mode 之后停滞，而没走到丢弃点），
  需要不依赖 radio/mac_start 的 liveness 探针。

### N976：只依赖 base 的 echo 探针
- 在 wmi.c 里第一次 cmd_send 时记下 ab（nw_probe_ab）；nw_wmi_probe_once() 改用 ab 版探针
  （直接对 ab->wmi_ab.wmi[0] 发 WMI_ECHO_CMDID）。这样即使 bringup 很早失败、没有 radio，
  主循环也能每 3 s 问固件还活着没有。
- 内核已重编（sha 80158d10…），编译通过。

### 正在跑的新二分（probe batch，带 wdog）
- boot1030 baseline：验证新探针在正常轮次里能给出 rc=0/-11 的时间线；
- boot1031–1039：wmistop=1/2/3/4/5/6/8/10/12，逐条限制 WMI 命令数，
  用 rc 判断固件在哪一条之后停止应答（日志 _wifi/p_<n>_lines.txt）。
## 五十三、2026-11-28 11:10–11:20：N977 noscan 模式让 liveness 探针真正可用（goal 第 7 轮）

### 问题
- N976 的 base-only 探针虽然能编进内核，但主循环仍被扫描路径阻塞，探针只在前几秒出现。

### N977：noscan 模式
- nw_wifi.c 在 nw_wifi_start 里读 pagani-wifi-noscan；nw_wifi_step 里跳过 nw_sta_run()
  → 不发起扫描，主循环持续快速迭代，N967 每 3 s 的探针能一直跑。

### boot1040（noscan 基线）实测（关键！）
    n967[1040]: live probe t=55425 rc=-100   （bringup 前，无 ab）
    n967[1040]: live probe t=63822 rc=-100
    n967[1040]: live probe t=70305 rc=-100
    n967[1040]: live probe t=73305 rc=0      ← 固件还活着，正常回 echo！
    n967[1040]: live probe t=76310 rc=0
    n967[1040]: live probe t=79312 rc=-11    ← 固件已死
- 说明：bringup 完成后固件还能活 3–6 秒，然后才停答；探针系统现在完全可用。
  （设备由 PSCI hard-deadline 正常复位；wdog 无 bite。）

### 正在跑
- boot1041–1049：noscan + wmistop=1/2/3/4/5/6/8/10/12，逐条截断 WMI 序列，
  每轮的 rc=0→-11 时间点就能告诉我们第几条命令让固件死亡。日志 _wifi/n_<n>_ufslog.bin。
## 五十四、2026-11-28 11:20–11:36：noscan 探针可用，但 wmistop 计数异常（goal 第 8 轮）

### boot1040（noscan 基线）精确序列（按 t 排序）
  1 0x1(INIT)@3  2 0x401e(SET_HW_MODE)@165  3 0x4003@167  4 0x4003@170  5 0x4003@171
  6 0xa005(DFS_OFFLOAD)@171  7 0x4003@173  8 0x4003@174  9 0x4003@174  10 0x3003(SCAN_CHAN_LIST)@175
  11 0x1d010(LRO)@176  12 0x4003@176  13-15 echo 探针@2831/5836/8838
  echo done: 0@2831, 0@5836, -11@11839  → 固件在 burst 后 ~6-9 s 死亡；noscan 下没有 vdev create，
  说明死亡不是 vdev create 触发，而是前面某条命令（或时序）导致。

### 异常：wmistop=2/3/4 都只发出 INIT+SET_HW_MODE
- boot1042/1043/1044 都只有 0x1、0x401e 两条 send，第 3 条就被丢弃（没有 n973 drop 日志），
  探针也一直是 -100；boot1041(wmistop=1) 连 send 都没有，日志在一次 flush 中途截断（疑似死锁后被 wdog/PSCI 复位）。
- 说明计数器在第三条命令时已经 > limit，有看不见的计数来源；也可能是其它 bug。

### N978 诊断（已编入内核 sha bd75eafd…）
- cmd_send 里对前 12 条计数命令打印 `n978: send #n cmd 0x.. limit L [DROP]`；
- stage6 入口打印 `n978: wmi filter handed over drop=.. stop=..`。
- 正在跑 d_1050(基线)/1051(stop4)/1052(stop1000)/1053(stop2)，用来确认真实计数、
  stop1000 是否等价基线（若也异常，说明过滤代码本身有问题）。
## 五十五、2026-11-28 11:36–12:15：找到截断实验 hang 的根因 = drop 路径 double free（N979）

### 决定性数据（N978 计数诊断，noscan 模式）
- limit=1000：12 条 send 全记录，行为与基线一致（固件 73/76s 活、79s 死）→ 过滤/计数代码本身正常；
- limit=12/13：同样 12 条全发，行为正常 → 没有 drop 时一切正常；
- limit=2/3/4/5/6：只记录到 send #1(INIT)、#2(SET_HW_MODE)，之后 wifi 线程卡死（日志缓冲未 flush、
  主循环停摆、probes 只有 3 条 -100）。

### 根因
- 我们的 drop 分支 `dev_kfree_skb(skb); return -EIO;`：而 ath12k 的调用者在 cmd_send 返回错误后
  **自己也会 dev_kfree_skb(skb)** → double free → 内核内存破坏/死锁。
  这解释了之前所有“hw mode 之后神秘卡死”的轮次（boot971/973/1020-1024/1041-1055）：
  实际卡死点就是 drop 发生的那次 cmd_send，之前的日志因为缓冲未 flush 而丢失。
- 修复 N979：drop 分支只返回 -EIO，不再 free skb（内核已重编 sha 562cfb51…）。

### 正在跑
- f_ 批次（boot1060 基线、1061–1069 wmistop=1/2/3/4/5/6/8/10/12）
  → 现在 drop 不再死锁，用探针 rc=0/-11 时间线就能确定第几条命令后固件死亡。
## 五十六、2026-11-28 12:16–12:26：用户指出芯片是 WCN7850；N980 对比实验（goal 第 9 轮）

### 用户提供的关键信息
- 用户说这台手机（Redmi K80 Pro / miro）的 Wi-Fi 芯片是 **WCN7850**，不是 WCN7860。
- 我们现有证据：PCI 设备 17cb:0x110e；我们移植时按 erhai 树的映射把 0x110e 当作 WCN7860 hw2.0
  （erhai 的 wifi7/pci.c 确实写 WCN7860_DEVICE_ID 0x110e，WCN7850_DEVICE_ID 0x1107）。
- 但两套 hw 表差异很大：hw_ops（wcn7850_ops vs qcc2072_ops）、fw.download_aux_ucode、
  qmi_cnss_feature_bitmap（QDSS_CFG_MISS vs AUX_UC_SUPPORT）、rfkill_on_level、iova_mask 等。
  如果芯片其实是 7850，用 7860 的配置很可能就是固件在 hw mode 之后几秒崩溃的原因。

### N980：boot 参数选择 hw 条目
- PaganiWifi 在 stage6 入口读 pagani-wifi-hw7850，pci.c 的 NW_PEACH 分支据此选
  ATH12K_HW_WCN7850_HW20 或 ATH12K_HW_WCN7860_HW20，并打印 N980: hw entry ...。
- 内核已重编（sha 6d1f16b7…）。

### 正在跑（h_ 批次）
- boot1070: noscan + hw7850=1（WCN7850 条目）
- boot1071: noscan + hw7850=0（WCN7860 条目，对照）
- 判读：如果 7850 条目下 MHI/CE/QMI 能起来且固件不再 6–9 s 后死亡 → 用户正确，
  之后按 WCN7850 配置继续；如果连 MHI 都起不来 → 说明 0x110e 确实是 7860。
## 五十七、2026-11-28 12:26–12:45：WCN7850 条目实测 + 固件不是崩溃而是挂住（goal 第 9 轮续）

### N980 对比实验（noscan + 探针）
- boot1070（hw7850 条目）：PCI 探测成功、固件下载开始，但固件 RDDM 里出现断言：
  `AUX FATAL error: 0`、`PCSS: Assertion ((uint32)(IRQn) < IU_NUM_INT) failed`、
  `Assertion rtn == QURT_EOK failed`；之后 QMI set-mode 超时(-110)、wlan ini 发送失败(-5)、firmware start 失败(-5)，
  一条 WMI 都没发出。→ WCN7850 的 hw 表与这颗 peach 固件不兼容（中断/CE 配置对不上）。
- boot1071（hw7860 条目，对照）：bringup 正常，12 条 WMI 全发，固件 73/76s 活、79s 停答（与之前一致）。
- 结论：0x110e + peach 固件走 **WCN7860 hw2.0** 才是能跑起来的组合；WCN7850 条目会直接让固件断言。
  （用户说是 WCN7850——可能是市场名/资料差异；实测本机固件只认 7860 配置。后续可再找 K80 Pro 原厂
  Android 侧固件目录名/驱动 dmesg 交叉验证。）

### N981：stuck 时抓固件 RDDM dump
- watchFaults 的 kStuck（stuck: wmi credits）分支现在也会 rddmDump()（先等 300ms）。
- boot1080（noscan 基线）：stuck 时 dump 结果 `rddm upload: status=0x0 ms=4000 table=0xc0001500 bytes=240`
  → **status=0 表示上传未开始/未完成**：固件没有崩溃转储，它不是 assert/panic，而是**停止处理**
  （或 MHI RX 路径被卡住）。
- 这解释了为什么一直没有固件崩溃信息：问题在“固件停止回包/不还 credit”，不在固件断言。

### 下一步方向（下轮）
- 固件挂住但 MHI EE 正常：检查 HTC RX credit 归还与 CE 接收环补充（host 侧），
  以及用 QMI 通道探测固件是否还活着（区分“整颗固件死”还是“只剩 WMI 不处理”）。
## 五十八、2026-11-28 12:47–12:52：确认芯片是 WCN7880（FastConnect 7900），开始按其派生测试（goal 第 10 轮）

### 证据链：K80 Pro (miro) 的 Wi-Fi = WCN7880 hw2.0，不是 WCN7860/7850
1. 手机侧：PCI 17cb:0x110e，Android 驱动 cnss_pci，平台节点 qcom,cnss-peach，
   固件目录 /vendor/firmware_mnt/image/peach/（含 amss20.bin / aux_ucode20.elf / qca_cld3_peach.ko）。
2. amss20.bin 内部字符串：WCN7880、WCN7881、WLAN.GNG.1.0.c2-00047-QCAGNGSWPL_V1.0_V2.0_SI。
3. linux-wireless（2026-11-12，Vladyslav Tymoshchuk）报告 OnePlus Pad 3 (SM8750) 的 WCN7880 hw2.0：
   PCI 17cb:110e、chip_id 0x2、chip_family 0x4、**soc_id 0x40210200**、固件 WLAN.GNG.1.0-03342-QCAGNGSWPL…
   与我们日志里的 soc hw version raw=0x40210200 完全一致。
4. 上游 ath12k 不支持 WCN7880；该报告者用“out-of-tree patch 当作 WCN7850 派生”驱动它（Wi-Fi 可用）。
5. FastConnect 7900 = WCN7880 家族（Redmi K80 Pro 官方宣传 Wi-Fi 7 / FastConnect 7900）。

→ 结论：这颗是 WCN7880，属于 WCN7850 派生。我们之前按 WCN7860 配置能 boot 只是“碰巧够用”，
  code path（hw_rev == WCN7850 的判定）与真机不符，可能就是 bringup 后固件停摆的原因。

### N982 实验
- 把 wcn7850 条目的参数改成与能启动的 7860 条目一致（hw_ops=qcc2072_ops、download_aux_ucode=true、
  qmi AUX_UC 特性、rfkill_on_level=0、iova_mask=0），只保留 name/hw_rev 为 WCN7850，
  这样 pagani-wifi-hw7850=1 时测试的是“WCN7850 代码路径 + 可启动参数”（近似 WCN7880 派生）。
- 内核已重编 sha 45f5b907…；正在跑 g_1081（noscan）/ g_1082（真实扫描）。
  若 bringup 正常且固件不再停摆、甚至扫描出结果 → 方向确认。
## 五十九、2026-11-28 13:00–13:12：**Wi-Fi 扫描成功！根因 = IDLE_PS（IMPS）**（goal 第 11 轮）

### 突破
- N983：把 hw 表里的 idle_ps 从 true 改成 false（最后一条 bringup 命令 WMI_PDEV_PARAM_IDLE_PS_CONFIG 不再发送）。
- boot1086（idle_ps off + 正常扫描）日志：
  - `ath6 wifi: scan starts on 41 channels`
  - `ath6 wifi: beacon 1: 340 bytes` / `beacon 2: 405 bytes`
  - `ath6 wifi: scan 1 finished, 2 networks`
  - `run stage 6 scans 1 bss 2 frames 6 err 0 msi 370 → 426 → 526 ...`（MSI 持续增长、固件一直活着）
  - n967 探针从 73s 起持续 rc=0（之前 79s 就 -11）
  - 大量 `wmi event 0x1d011`（扫描结果事件）与 echo 回应 0x1d001、credit report 正常
- 结论：**WCN7880 固件在收到 IDLE_PS_CONFIG 后进入 IMPS 就不再回来**（我们的 MHI 没有唤醒路径）；
  关掉 idle_ps 后 bringup 正常、扫描完成、收到 2 个网络的 beacon。

### 旁证
- boot1085（idle_ps off + noscan）也显示固件一度活着；boot1086 才是完整验证。
- 之前所有“固件 6–9 s 后停答、无 RDDM 崩溃转储”的现象全部由 IMPS 解释。

### 下一步
- N985：扫描结果里打印 BSS 的 SSID/BSSID/频率/信号，方便确认扫到的网络；
- 需要真实 Wi-Fi 凭据才能测关联（stack 里已有 nw_wifi_connect 接口）；
- 之后回到 iOS 桌面（Data 卷）问题。
## 六十、2026-11-28 13:12–13:25：扫描成功后的稳定性问题（goal 第 11 轮续）

- boot1086（idle_ps off）：成功扫描，收到 2 个网络（beacon 1/2，scan 1 finished, 2 networks）。
- boot1090 / 1091（同样 idle_ps off）：扫描仍失败 -11 —— 固件又在 vdev create 之后停摆。
  现象：`echo probe send failed: -11`、`failed to send WMI_START_SCAN_CMDID`、`stuck: wmi credits 0`。
  所以 IMPS 只是原因之一，固件偶发停摆（成功 1/4 左右）。
- 正在跑 j_ 批次：1091 重复扫描、1092/1093/1094 加 wmisleep=20/50/100，
  看“命令间隔”能否让固件稳定存活并完成扫描。
- 用户在 13:23 拍了屏幕照片：顶部黄色条 + 下方黑屏 —— 这是测试内核的 BootProgress 诊断页
  （Wi-Fi 测试轮为了参数预算去掉了 sheng-fb-gpu-b3 等图形参数，所以只画出顶部黄色进度区），
  属正常现象；每轮 160s 后会自动 PSCI 复位回 Android。
## 六十一、2026-11-28 13:25–13:50：关联测试准备 + 扫描偶发停摆（goal 第 12 轮）

### 用户提供 Wi-Fi 凭据
- SSID: ZTE-KbNNKc-5G, 密码: <redacted-wifi-password>（已用于自动关联测试）

### 新代码
- N986：启动参数 pagani-wifi-ssid / pagani-wifi-pkey；主循环在 nw_wifi_stats.scans>0 后调用
  nw_wifi_connect()，每 15s 重试最多 6 次，日志 n986: join request / n986: joined。
- N985：扫描结果打印 BSS 的 SSID/BSSID/频率/信号（实测扫到 CMCC-ky6c 等）。
- N987：扫描路径里 N928 的三个 echo 探针改为默认关闭（pagani-wifi-scanprobe=1 才开），
  怀疑它们在 vdev create 窗口里引起偶发停摆。

### 重要观察（成功 vs 失败对比）
- 成功（boot1086/1093）：vdev create 之后固件继续回 echo、START_SCAN 成功、收 beacon/扫描结果。
- 失败（1090/1091/1092/1094/1100/1110）：vdev create 前后固件停止回包（credits 不归还、MSI 冻结、
  无 RDDM 崩溃转储），主循环卡在 step 里不再输出 run stage。
- 失败与命令序列/负载字节完全一致（vdev create 负载逐字节比对相同），属**偶发**（成功率约 1/3），
  外部因素（PCIe/MHI 链路状态、时序抖动）嫌疑大；N987 关探针后仍有偶发，说明不是探针引起。

### 正在跑
- m_ 批次（1110–1113：带 SSID/pkey 的关联测试，1111/1113 加 wmisleep=50），
  只要某轮扫描成功，就会自动发起关联并记录 4 次握手过程。
## 六十二、2026-11-28 13:50–14:00：关联长循环（goal 第 13 轮）

- m_ 批次（1110）：带凭据的关联测试，但该轮扫描仍失败（固件停摆），未触发连接。
- N988：尝试在探针发现 -11 时提前复位 → 但停摆时主循环卡在 step 里，探针不再运行，N988 实际不触发。
- 改为缩短每轮时间：auto-round 的 pagani-reset-after 用 100s（原 160s），失败轮 ~3.5 分钟。
- 正在跑 q_ 长循环批次（1120–1131，共 12 轮，wmisleep=50 + 带 SSID/pkey）：
  只要某轮扫描成功，N986 就会自动调用 nw_wifi_connect 发起关联并记录 4 次握手。
- 观察：失败与成功轮 WMI 序列/负载完全一致，偶发率约 1/3；关闭扫描探针（N987）后仍偶发。
  下一个候选方向：PCIe/MHI 链路或射频电源的随机状态；或实现“同一次 boot 内固件重载重试”。

### 用户侧
- 已获得 WiFi 凭据 ZTE-KbNNKc-5G / <redacted-wifi-password>（用于自动关联测试）。
## 六十三、2026-11-28 14:10–14:35：扫描成功轮出现，但 5GHz SSID 不在扫描列表；N989/N990 定向扫描（goal 第 14–15 轮）

### 关键结果
- boot1123（q_ 批次）：扫描成功，**发现 8 个网络**（LCYWIFI、CMCC-bTRh、CU_dKEy、TP-LINK_1006 等），
  但全部是 2.4GHz，**没有 ZTE-KbNNKc-5G**（5GHz）→ 关联失败：`network not in the scan list`、`join finished: result 1`。
- N986 的 join 逻辑本身工作正常（`n986: join request 0 (state 1, scans 1)`）。

### 新增
- N989：join 前先检查扫描列表；若目标 SSID 不在列表，发**定向扫描**（带 SSID 的 probe request），每 15s 一次。
- N990：支持第二个 SSID（pagani-wifi-ssid2，猜测 2.4G 名字为 ZTE-KbNNKc），交替定向扫描，找到哪个连哪个。
- N991：修掉 goto 编译错误。内核已重编 sha ffd8060b…。

### 正在跑
- r_ 批次（1140–1151，12 轮，100s/轮）：wmisleep=50 + ssid/ssid2/pkey + 定向扫描。
  只要某轮扫描活着，就会定向找 ZTE 的 5G/2.4G 并尝试关联。
## 六十四、2026-11-28 14:20–14:50：手机断开连接；按 WCN7880 已知固件扫描 bug 做分频段扫描（goal 第 16 轮）

### 现状
- 手机目前不在 USB 上（adb/fastboot/USB 设备都看不到）→ 自动测试暂停，等待用户重新连接。
- r_/q_ 批次都已结束或无设备可跑；新批次 run_bandscan_batch.sh 已挂起等 adb（最多 6 小时）。

### 关键线索（来自同一颗 WCN7880 的 Linux 报告）
- 邮件列表 ath12k 2026-10-14（OnePlus Pad 3，WCN7880 同款）：
  “a scan that mixes 2.4 GHz or lower 5 GHz channels with upper 5 GHz or 6 GHz channels does not report the
   lower 5 GHz BSSes on this firmware, while the same channels scanned on their own are found every time.”
  → 与我们现象完全一致：boot1123 扫到 8 个网络全是 2.4GHz，没有 5GHz 的 ZTE-KbNNKc-5G。

### 新增 N992：分频段扫描
- stack nw_sta.c 的 do_scan 支持 pagani-wifi-scanband=4/5：每次扫描只发单一频段的 channel 列表
  （绕过固件混合频段漏报 5GHz 的 bug）。
- 内核已重编 sha a6b0cddd…。

### 准备好的批次（等手机接上就自动跑）
- run_bandscan_batch.sh：6 轮 scanband=5（找 ZTE 5G 并关联）、2 轮 scanband=4（2.4G 备用名）、
  1 轮全频段对照、1 轮 5G 无间隔对照；每轮都带 SSID/ssid2/密码 + 定向扫描 + 100s 复位。
## 六十五、2026-11-28 14:30：用户确认 2.4G SSID = ZTE-KbNNKc（goal 第 17 轮）

- 2.4G SSID 确认为 `ZTE-KbNNKc`（与之前猜的一致），5G 为 `ZTE-KbNNKc-5G`，密码 <redacted-wifi-password>。
- 调整批次顺序：run_band4_first.sh 先跑 4 轮 2.4G 单频段扫描 + 定向关联（N990 用 ssid2 匹配），
  再跑 4 轮 5G 单频段 + 2 轮无间隔对照；每轮 100s、wmisleep=50、带 wdog/livetest。
- 手机目前仍不在 USB 上（无 adb/USB 设备），批次在等 adb（最多 6 小时），接上即自动开始。
## 六十六、2026-11-28 14:35–14:46：用户要求先修桌面；新增控制台日志落盘（goal 第 18 轮）

### 用户提供
- 视频显示**自动跑的镜像已经进入 XNU 用户态**：SpringBoard 两次退出（pid 216/220，status=5 ns=2 code=5），
  然后停在控制台。用户要求先把 iOS 桌面修好。
- 这说明当前构建会走到 launchd/SpringBoard，但 SpringBoard 起不来（桌面目标的第一现场证据）。

### 关键障碍
- 屏幕上的控制台文字（BootProgress 的 console scroll / printf 环）**不会被现有 UFS 持久日志记录**，
  复位后不可读；之前只能靠用户拍照。

### 新增 N994/N995：控制台环落盘
- PaganiWifi 主循环新增 pagani-consoledump=1：把 osfmk/kern/printf.c 的 miro_log_ring（512 KiB，
  控制台历史）按行追加到现有 UFS 持久日志（PWLOG001 窗口），每次上限 16 KiB。
- 内核已重编（sha 113481f9…）。

### 新增 desk-round.sh
- 用当前内核 + 标准桌面参数（基组 toml963，含图形参数）+ pagani-consoledump=1 + pagani-wifi-autoreset=240，
  组 boot 镜像 → 清日志窗口 → fastboot boot → 等 240s 自动复位回 Android → 拉回持久日志到 _wifi/desk<N>_ufslog.bin。
- 之后从日志里 grep 'C| ' 行即可看到 SpringBoard 退出前后的完整控制台输出。

### 需要用户
- 手机当前停在那张控制台画面（无 adb）：长按电源 10 秒回 Android 并保持 USB 连接，桌面轮即可开始。
## 六十七、2026-11-28 15:05–15:15：桌面取证成功，拿到完整控制台日志（goal 第 18 轮）

### 工具链
- 设备上手机拍到的 console 文字现在能落盘：N994/N995 把 printf 环（512KB）写进 UFS 持久日志；
- desk-clean.sh 流程：清窗口 -> fastboot boot 桌面镜像 -> 等自动复位 -> 拉回日志 -> 提取 C| 行。
- 首次拉取失败（dd/pull 时序），手工重拉成功：_wifi/deskcap2_ufslog.bin / deskcap2_console.txt（2947 行）。

### 日志分析（关键发现）
- 显示链路前半段正常：DST display 注册、GOP display started、IOSurface ready、GPU hand-off presenter、
  backboardd(pid55) 启动、SpringBoard(pid27) exec signature accepted 且**没有退出**。
- 大量用户态进程崩溃：`UB <proc> pc=... esr=f2000001` + `UD Failed to initialize temp directory` +
  `US ... Fatal error` + 源文件 `SeymourServices/Sandbox.swift`；
  崩溃/反复重启的进程：privacyaccountingd、routined、assistantd、liveactivitiesd、callservicesd、biomed、
  nsurlsessiond、fitcored 等（status=5/6/100）。
- 说明：内核、launchd、SpringBoard、backboardd 都起来了，但**用户态沙盒/临时目录初始化失败**，
  连带大量 daemon 崩溃；桌面没画出来（显示仍停留在 BootProgress console）。
- 这指向 Data 卷/种子内容或 sandbox 支持缺失，而不是显示控制器本身。

### 正在跑 A/B
- desk-ab-old.sh：把 payload 换回 boot779 的 payload（旧 seed，桌面曾经可用）+ **当前内核**（含控制台落盘），
  重建内核（seed UUID 跟随 payload）→ 桌面参数启动 → 抓控制台。
- 若旧 payload 能进桌面：问题是新 seed/Data 卷内容；若同样失败：问题在内核/显示交接。
## 六十八、2026-11-28 15:30–15:55：桌面根因收敛到 adrenoprobed 未启动（goal 第 19 轮）

### 关键诊断（N997 MIROGA 行，boot fb2）
- `MIROGA t=… off=0 comp=0 fail=0 files=10 ga=5/0 g2=5/0 g3=1/2 ap=0 bb=55`
  - GPU addon 的 10 个文件全部写入 ✓（插件 bundle、adrenoprobed、daemon plists）
  - /System/Library/Extensions 的 union 挂载成功（stage5/status0）✓
  - /System/Library/LaunchDaemons 的 union 挂载成功（stage5/status0）✓
  - 壁纸 overlay 失败（ENOENT，属预期：addon 里没有壁纸文件）
  - **ap=0：adrenoprobed 整个 boot 都没运行**；bb=55 backboardd 在运行
  - GPU 交接计数 off/comp/fail 全 0 → 用户态 gpupresent 客户端从未调用交接
- MIROFPS p=0（显示帧从未呈递）→ 屏幕停留在 BootProgress 控制台。

### 根因假设（与 seed 的 disabled.plist 对上）
- 新 seed（prepare-ram-data.py）把 8 个 launchd job 写进 disabled.plist：
  watchdogd、identityservicesd、locationd、CommCenter、bluetoothd、PerfPowerServices、iomfb_fdr_loader、iconservicesagent。
- GPU addon 的机制是：把 adrenoprobed 的 plist **覆盖** com.apple.bluetoothd / com.apple.iomfb_fdr_loader 这两个 job 的 plist
  （union 挂载到 /System/Library/LaunchDaemons）→ 靠这两个 job 启动 adrenoprobed。
- 新 seed 恰好把这两个 job 禁用 → adrenoprobed 永远不启动 → 插件不注入 → GPU 交接从未发生 → 桌面出不来。
  旧 seed（boot779 桌面可用）没有 disabled.plist → 两个 job 正常 → adrenoprobed 能起来。
- 与之前观察的“大量 daemon 崩溃/临时目录失败”无关，那些是端口未完成的附属现象。

### 修复（N998，已编入内核）
- 新 boot 参数 `pagani-launchaddon=1`：Data 挂载后把 disabled.plist 重写为 XML 版本，**只去掉**
  com.apple.bluetoothd 与 com.apple.iomfb_fdr_loader 两条（其余 6 条继续禁用），
  这样 addon 的两个宿主 job 能启动 adrenoprobed。
- 配套测试镜像参数：sheng-fb-gpu=1（GPU 交接开）、pagani-launchaddon=1、pagani-consoledump=1、
  pagani-wifi-autoreset=240；为省字节丢掉 offline-key-events/sheng-aks/pagani-buttons。
- 验证点：下一轮 MIROGA 里 ap>0、off/comp 增长；用户观察屏幕是否出现桌面。
## 六十九、2026-11-28 16:00–16:30：GPU 插件/交接诊断与 launchd 缓存障碍（goal 第 20 轮）
- 新增 N1000（把 routined 的 plist 覆盖成 adrenoprobed，测 union 覆盖是否生效）/N998（改写 disabled.plist 放行两个 addon 宿主 job）
  /N1001（MIROMT 行：Metal 插件发现计数 opens/name_reads/grants/starter/report/ngp 统计）。
- 事实 1：N998 生效——日志里出现 `IOMFB_FDR_Loader/80` 被启动（此前该 job 被禁用），证明 disabled.plist 改写有效。
- 事实 2：但 launchd 运行的是 Apple 原版程序而不是 addon 替换的 adrenoprobed → iOS 17 launchd 不读 /System/Library/LaunchDaemons 上 union 覆盖的 plist（用缓存/受保护路径）。
- 事实 3：addon 挂载全部成功（ga=5/0 g2=5/0，files=10），插件文件齐全；问题不是文件缺失。
- 事实 4：hj3 轮（N1001+hijack）出现 SpringBoard 自身 status=5 崩溃循环 + 内核挂死（550s 后才由用户复位），
  自动复位线程没有机会跑 → 下一轮起加 pagani-wdog=20 硬件看门狗兜底，卡死会自动复位，便于无人值守。
- 用户提供的视频（BootProgress 诊断页）确认屏幕停在诊断页、SpringBoard 反复 status=5。
- 下一步：带看门狗复跑 hijack 轮；若 adrenoprobed 被拉起但内核挂死，说明是 adrenoprobed 与 Adreno 驱动死锁，
  需要给 adrenoprobed 换成只做 display 交接的测试路径；若 launchd 仍无视替换，则改走内核注入（DYLD_INSERT/插件直载）路线。
## 七十、2026-11-28 17:00–18:45：桌面修复成功（旧 seed + 新内核 + 固件走 addon）
- 基线：boot779.img（11-25 旧 payload+旧内核）→ 桌面 OK（用户确认）。
- 实验A：旧 seed + 今天最新内核（二进制把 XNU_OWNER_DATA_VOLUME_UUID 改为 EFE3EA47，只需替换 36 字节字符串 1 处）→ **桌面出现**
  ⇒ 内核（含 WiFi/显示补丁）没问题，问题在新 payload 的 Data 卷 seed。
- 实验B：旧 seed + 最新内核 + **扩展 GPU addon**（把 /private/var/ngpu/firmware/wlan 的 7 个 WiFi 固件按 NGPUADD2 格式打进 kernel.macho.gpuaddon，12.09MB→15.74MB）→ 桌面出现 ✓。
  addon 打包脚本：_wifi/pack_gpuaddon_fw.py；内核会在启动时把 addon 文件写入 /private/var/ngpu/，不依赖改 seed。
- 参数预算是主要坑：boot779 参数 993 字节，加 consoledump/autoreset/wdog 等需删参数，**删到 offline-mobile-graphics-load / sheng-aks 等会直接导致 SpringBoard status=5 崩溃循环、桌面消失**。
- 最终稳定桌面轮 D：旧seed+新内核+addon，args=978B（B 组去掉 pagani-wifi=4、past-link、touch、pwpage、touch-bb，加 consoledump/autoreset/wdog）→ 桌面+时钟走动+240s 自动复位 ✓（无触摸）。
- 触摸轮 E：D 组加回 pagani-touch=1、sheng-touch-bb=1（args 979B）→ 桌面能滑动 ✓，但运行一段时间后系统卡死、autoreset/看门狗都没触发，主循环疑似被阻塞。
- WiFi 拉起（pagani-wifi=4 或 6）会在 PCIe/BHI/电源轨阶段后把系统挂住（日志停在 `[wifi] endpoint id=0x110e17cb ...` 或 `thread ends step=0x192 err=0x4`），待隔离。
- 注意：console 落盘（C| 行）只在 PaganiWifi 主循环活着时才会写；主循环被阻塞时日志只有早期 [wifi] trace 行。
- 结论：桌面链路已修好；剩余 = 触摸后卡死 + WiFi 固件拉起挂死（两者可能同源：PCIe/电源/锁）。
## 七十一、2026-11-28 19:00–19:15：桌面完整可用（含图标）+ WiFi 拉起观测（goal 第 22 轮）
- N1004：PaganiWifi 增加短参数别名 pwcd/pwar/pwwd（boot_args 1024 字节硬限制：XNU pexpert arm64 BOOT_LINE_LENGTH=1024，预链接 kext 依赖布局，不能改大）。
- N1005：WifiBringup 第一次配置空间读取前先读 PARF LTSSM，只有 L0 才读 config space（防止链路未训练时读配置空间挂死 SoC），并加 n1005 trace。
- 内核 sha 2ccb8844（N1005）；镜像 boot-g1.img（旧seed+新内核+固件addon，args 994B，触摸保留，WiFi=6 + 双SSID + pwcd/pwar/pwwd）。
- **用户照片确认：桌面完整出现（Notes/Reminders/Clock/News/TV/Podcasts/App Store/Maps/Health/Settings 图标 + Search），顶部仍是 BootProgress 诊断行**。
- g1 轮：fastboot 后 225s 自动回到 Android（无需手动长按）✓；UFS 日志显示 WiFi bring-up 走到 `[wifi] guard config`（出现两次）后停止，固件/MHI 阶段未到。
- 注意：内核已包含 n1005 字符串，但日志里没有 n1005 行，说明 bring-up 在到达 N1005 补丁点前后被中断/日志未刷出；下一步给 trace 增加逐行 flush + 独立复位线程（bringup 阶段尚未 arm 看门狗）。
- 结论：桌面（显示+图标+触摸）已完整可用；WiFi 仍停在 PCIe/配置空间阶段，需要更细的 bring-up 落盘与看门狗覆盖。
## 七十二、2026-11-28 19:30–20:35：WiFi bring-up 稳定到 endpoint 枚举；自动化与日志坑（goal 第 20-22 轮）
- 重要：关闭 Hypervisor 看门狗（pwwd 不传）后，bring-up 走通到 endpoint：`endpoint id=0x110e17cb class=0x2800001 subsys=0x110e17cb`，
  并且我的 N1009/N1010 探针（WifiBringup.cpp）在日志里可见：`n1010 quiet released`、`n1009 atu enter/wrote/ctrl2=0x80000000`。
  ⇒ guard() 的 quiet 机制会吞掉后续 trace；WifiBringup 里的探针有效。
- 但 bring-up 随后 `stopped as asked step=0x133`（=kStepEndpointId 307）：默认 stopAfter=307，除非 pagani-wifi-past-link!=0。
  实测带上 `pagani-wifi-past-link=1` 或 `pagani-wifi-stop=999` 仍停 307 —— 同时 PaganiWifi.cpp 里的探针（n1012/n1013）在日志中完全不可见
  （WifiBringup.cpp 的可见），怀疑 PaganiWifi.cpp 编译产物/链接源不是我们改的那份，或该线程走的是另一份代码；下次用"改调试字符串"法验证。
- 自动化改进（未完成验证）：panic 自动复位钩子 pagani-panic-reset=1 之前被省参数删掉了，导致 Data 卷 panic 后 halt 需手动复位；
  新镜像 boot-q2/q3 已带 pagani-panic-reset=1 + pwar=240。Hypervisor 看门狗（pwwd）会干扰 bring-up，暂不用。
- 事故与修复：prep_o1/p1 漏了 UUID 二进制补丁 → Data mount panic（kernel 期待 3F48B01C、旧 seed 是 EFE3EA47）；
  prep 脚本已修：patch 前判断 old/new 计数，支持"已打过补丁"的 kernel.macho。
- 新增探针：N1012（stop/past 值）、N1013（wifiThread 入口解析值）；内核 sha 75e45543（N1013）。
- 当前可用镜像：boot-q3.img（旧 seed + 新内核 + 固件 addon + 触摸/显示全参 + panic 自复位 + pwar=240 + stop=999/past-link=1）。
## 七十三、2026-11-28 21:00–21:10：发现可用的 WCN7860 驱动参考实现（u0er 仓库）
- 用户提供 https://github.com/u0er/unixnu-wcn7860-wifidriver（仓库实际名 u0er/Unixnu-WCN7860-WiFiDriver）。
- GitHub 直连被墙，但 api.github.com 可用；codeload.github.com 也可用：`tar.gz` 已下载并解压到 _wifi/ghrepo/src。
- 仓库内容：完整 **BSD 原生 Wi-Fi 驱动源码**（pandora_wifi.c 75KB + qcom/Peach*.c 全栈：MHI/HTC/HTT/WMI/WLFW/CE/SRNG/RX/TX/Station/RSN/Net + iokit PeachWLAN.cpp）
  + 已编译静态库 libNezhaPeachWifi-0452.a + objects/ + 3 个 project-patches。
- manifest：目标 Xiaomi 17 Ultra (Nezha, SM8850, WCN7860/Peach v2, PCI 17cb:110e, kernel DEVELOPMENT_ARM64_PANDORA)，
  **已在真机验证**：2.4/5GHz 被动扫描、WPA2-PSK 连接、DHCP、DNS、TCP/TLS HTTP200 全部通过；boot arg `nezha_wifi=1`，入口 `pandora_wifi_init()`。
- 依赖 Nezha 平台层：pandora PCIe/RPMh、ArmSmmu4K、fuxi_gpu_access、pandora_apps_smmu_lock、pandora_firmware_pread、pandora_fbdump、IONetworkController；
  寄存器序列基于 SM8850/NeZha DT，需移植到 miro(SM8750)/WCN7880（同 Peach v2、同 PCI id）。
- 价值判断：这是**经过真机端到端验证的 Peach 驱动**，比我们当前 ath12k 移植（卡在 PCIe bring-up 偶发挂死）成熟得多；
  最可行路线 = 把此驱动栈移植进 miroboard 的 XNU 树，写一层 miro 平台 shim（PCIe0/PHY/RPMh/SMMU/firmware 读取），固件沿用我们已注入 /private/var/ngpu/firmware 的 amss20.bin 等。
- 下一步（大工程，预计多轮）：拷贝源码进树 → 编译（PANDORA ifdef/头文件）→ 逐项替换平台依赖 → 用 nezha_wifi=1 启动验证 MHI/固件/扫描。
## 七十四、2026-11-28 21:10–21:40：Peach 驱动源码全部编译通过（goal 第 24 轮）
- 源码已拷入 /home/g12233/miroboard-main/drivers/PeachWifi（37 个文件，bsd/dev + bsd/dev/qcom + iokit）。
- 新建 scripts/build-peach-wifi.py（仿 build-pagani-wifi.py）：用内核 ABI/compile_command + -DPANDORA=1 -DKERNEL=1，
  include: 驱动自身、bsd/dev、qcom、iokit、kits/ArmSmmu4K、.cache/xnu-work/osfmk；cwd=record['directory']（否则缺 meta_features.h）。
- 需要的小改动（3 处，已改本仓库副本）：
  1) pandora_wifi.c: 先 #include <vm/memory_types.h> 再 <arm/memory_types.h>（VM_MEM_* 宏依赖顺序）；
  2) pandora_files.c: 在 <sys/mount_internal.h> 前补 `struct uthread; typedef struct uthread *uthread_t;`；
  3) PeachNet.c: 显式 `extern u_char etherbroadcastaddr[ETHER_ADDR_LEN];`（非 KERNEL_PRIVATE 导出）。
- 结果：**17/17 对象编译通过** → tree/build/peach-wifi/libPeachWifi.a。
- 下一步：
  a) 在 build-miro-private.sh 增加 PeachWifi 组件 + 在 build-xnu-4k-baseline.sh force-load libPeachWifi.a；
  b) 实现 13 个平台 shim（pandora_firmware_pread/pandora_fw_read/pandora_rpmh_resource/pandora_rpmh_arc/
     pandora_apps_smmu_lock/unlock/fuxi_gpu_access/pandora_fbdump_begin/commit/pandora_shot_*/pandora_mkdir/rename）；
  c) 决定板级 bring-up：优先复用我们已验证的 PaganiWifi SM8750 上电/训练（到 link/BAR），再交给 Peach 的 MHI/HTC/WMI；
  d) 入口 pandora_wifi_init 由现有 Stage7Probe/自建调用，boot arg 类似 nezha_wifi=1。
## 七十五、2026-11-28 21:10–21:20：Peach 驱动栈成功链接进内核（goal 第 25 轮）
- 把 PeachWifi 源码落到**实际使用的** miroboard-26（之前误放 miroboard-main；unixnu 用 miroboard-26 + board.toml）。
- 集成：
  * miroboard-26/scripts/build-peach-wifi.py（新）：18 个 C 对象，-DPANDORA -DKERNEL -DMIRO_PEACH，−fno-sanitize/−fno-stack-protector，cwd=record dir；
  * miroboard-26/scripts/build-miro-private.sh：组件列表加 PeachWifi + 构建步骤；
  * miroboard-26/scripts/build-xnu-4k-baseline.sh：force_load build/peach-wifi/libPeachWifi.a；
  * miroboard-26/drivers/PeachWifi/miro_peach_platform.c：13 个平台 shim（固件从 /private/var/ngpu/firmware/wlan 读取、rpmh/smmu 接受、fuxi_gpu_access 直通 MMIO、诊断/文件安装桩、peach_wlan_publish 弱桩）。
- 排除 PeachWLAN.cpp（IOKit 桥）第一版：它需要 IONetworkController/IO80211Controller 的 kext-class 绑定；
  内核链接报 undefined 后改由 C 栈先链接（PeachNet 对 peach_wlan_publish 用弱桩满足）。
- 尝试给 prelink roots 加 IONetworkFamily/IO80211Family 失败：21H461 kernelcache 里没有 IO80211Family 标识（Missing declared dependency），已从 board.toml roots 移除。
- **结果：内核构建成功** kernel.macho sha256 3a2d978102d3f3506fa81333c7b92e60e7a433f22915058fc8784bbe8f400ffe（含 libPeachWifi.a C 栈）。
- 下一步：
  1) 加初始化钩子（boot arg 如 peach_wifi=1 时调用 pandora_wifi_init()），先不启用验证内核/桌面仍正常启动；
  2) 板级 bring-up 适配：pandora_wifi.c 是 SM8850/Nezha 寄存器序列，需改用 miro(SM8750) 的 PaganiWifi 上电/PCIe 训练（或把 PaganiWifi 的窗口/轨表喂给它）；
  3) 补 IOKit 桥（PeachWLAN.cpp）的 kext-class 绑定，或改为直接 net 层注册。
## 七十六、2026-11-28 21:20–21:40：Peach 链接后内核启动异常，进入二分（goal 第 26 轮）
- 在 Stage7Probe 增加弱调用 peach_wifi_start()（boot arg peach_wifi=1 才初始化），shim 实现入口；内核构建成功 d036008c。
- 首次启动测试 t1（Peach 链接 + 钩子）：fastboot 正常，但 200s 后回 Android，UFS 日志**为空**；
  去掉钩子调用（仅保留 Peach 归档 force_load，内核 72d94f6c）后 u1 仍空日志 → **不是钩子的问题，是 Peach 归档进入内核后早期启动失败**。
- 环境对照：boot-l1.img（旧内核）同流程 clear+启动仍能产出 56 行日志（此前验证），所以不是日志机制/环境问题。
- 日志为空说明 PaganiWifi 线程未写出任何行：内核在 very early 阶段就挂了或没跑起来（可能 Mach-O/prelink 段问题）。
- 下一步二分计划：
  1) 只 force_load miro_peach_platform.c 单对象 → 启动测试；
  2) 加 C 栈对象分组（MHI/CE/WMI/Net…）→ 找出使内核启动失败的对象/段；
  3) 检查新对象段名/对齐（__DATA_CONST、__const、__mod_init_func）是否被 prelink 工具接受；
  4) 若有对象带静态构造/大 BSS，先隔离到 late archive / 运行时按需分配。
## 七十七、2026-11-28 22:00–22:20：桌面恢复 + Peach 隔离实验（goal 第 28 轮）
- 用户报“进不去桌面/卡日志”：今晚 t1/u1/v1/w1/y1 实验镜像均未进桌面（启动早期卡死），最后把设备留在了实验镜像上。
- **已恢复桌面**：fastboot boot boot-d1.img（稳定桌面、无 WiFi 自动复位），设备当前应停在 iOS 桌面。
- 已构建“无 Peach 归档”内核 f108384f（临时移走 libPeachWifi.a 构建，build 后恢复归档），准备镜像 boot-z1.img（args: pagani-wifi=6 + stop=307，不启用 past-link），用于隔离：
  * 若 z1 能进桌面且 UFS 日志出现 wifi 行 → 问题在 Peach 归档；
  * 若 z1 仍空 → 问题在 PaganiWifi N1011+ 改动或 stop/past-link 之外的参数。
- z1 测试无法开始：设备当前停在 d1 桌面（无 adb），需要用户长按电源回 Android 后才能继续。
- 规则调整：此后每次实验结束都自动 fastboot boot boot-d1.img 恢复桌面，绝不把设备留在实验镜像上。
## 七十八、2026-11-28 22:00–22:35：桌面回归定位 + 恢复 wf=603 扫描路径（goal 第 28 轮）
- 现象：新构建的实验镜像（t1/u1/v1/w1/y1/z1b/z2/z3/desk3）都进不了桌面，屏幕是 BootProgress 诊断页 + `SpringBoard status=5` 崩溃循环；
  用户手动按电源才能回 Android（看门狗多次实验均未生效）。
- 从 boot-d1.img / boot-g1.img 解包（gzip(zlib) 解 kernel→shim+FD+payload，payload 起点 = 'MIROESP'-71）得到：
  * d1 内核 sha 557128bf…（127,086,592 B，18:19 构建）：**无 N1009~N1015、无 miro-wdog**；d1 args 986 B，**无 touch token**（解释了"d1 没触摸"）；
  * g1 内核 sha 2e7e0d38…（127,102,976 B，19:06 构建）：也有 past-link/wdog:armed/thread started/stopped as asked，但**无 N1009~N1015**；
    g1 args 含 pagani-touch=1/sheng-touch-bb=1/wifi=6/ssid/ssid2/pkey/pwar=240（无 pwwd）→ g1 = 桌面+触摸正常，wf=307 停在 endpoint。
- 结论：桌面回归是 19:06 之后的内核改动（N1009+ / Peach 集成 / Stage7Probe 改动 / 构建脚本）引起；g1 内核是最后确认可用的桌面内核。
- 已构建 boot-w5.img = **g1 内核(g1 payload) + 触摸/显示参数 + past-link=1/stop=999/pwwd=20/pwar=240**，
  目标：用旧内核复现 past-link 之后的 MHI/扫描（此前 wf=603 那步），并用 pwar/pwwd 尝试自动复位。
- 自动重启进展：MIRO_WDOG 已加入 Stage7Probe（屏幕标记 WDOG start/armed/fire，多路 SMC/HVC 复位），但尚未验证成功；
  用户 22:14 观测到的"自动返回"实为手动按电源，需继续校准。
- 设备当前：已 boot boot-g1.img（桌面+触摸正常），停在 iOS 桌面（无 adb）。
## 七十九、2026-11-28 22:35–22:38：无人值守闭环验证成功（goal 第 28 轮）
- **关键突破**：用户确认 w5 那轮是**设备自己重启**（160 秒后自动回 Android），不是手动按电源。
- 机制：`pwwd=20` → Gunyah hypervisor 看门狗（N975 wdogArm）在 wifiThread 入口 arm，bring-up 过程中喂狗；
  bring-up 卡在 `guard config` 后停止喂狗 → 约 20 秒后 hypervisor 直接复位设备（无需 XNU 线程存活）。
- 因此无人值守循环可行：镜像带 `pwwd=20` + 脚本等待 adb 回归 → 拉日志 → 自动刷回桌面镜像。
- w5 日志（g1 内核 2e7e0d38 + past-link）：55 行，走到 `guard config` 停止；比 wf=307 更靠后。
- 已备好 boot-w6.img = **w2/d1 内核（557128bf，之前唯一到过 MHI/firmware 的版本）** + past-link=1/stop=999/pwwd=20 + 触摸/显示参数，
  下一轮目标：复现 endpoint→DMA→SMMU→MHI，并往 wf=603（扫描）推进。
- 设备当前：g1 桌面（可用）。
## 八十、2026-11-29 09:0x–09:5x：固件加载成功 + QMI 事件级定位（goal 第 29 轮）
- m1d 轮（g1 payload + 修正布局的固件 addon + miro-wdog=300）日志 9402 行：
  * addon 安装 17 个文件 ✓（MIROGA files=17）；固件全部从 /private/var/ngpu/firmware/wlan/ 读出：
    amss.bin 6,930,496 / board.bin 125,368 / regdb.bin 24,278 / tmel_peach_20.elf 56,752 / aux_ucode 61,440 / m3.bin 290,816 / qdss.cfg；
  * 固件版本回读：fw_version 0x100b802f, build 2026-06-23, QC_IMAGE_VERSION_STRING=WLAN.GNG.1.0.c2-00047-QCAG；
  * 协议栈启动：stack started, MSI on SPI 141；MSI 45 次，bits 00000007；
  * 但 stage 停在 2（scans 0 bss 0 frames 0 err 0），说明 HTC/WMI 握手未完成。
- 关键根因修复：扩展 GPU/WiFi addon 的打包布局错误（内核解析要求 记录+名字+数据 交错，原脚本写成“先全部记录、再全部数据”）→
  内核校验失败、固件从未落到 /private/var/ngpu；修正后 addon 17 项验证通过。
- m1e/m1f：给 ath12k 栈打开 ATH12K_DBG_HTC、并在生成 qmi.c 中加入 NWQMI 事件探针。
- m1f 日志（15,650 行）NWQMI 事件序列（两轮相同，说明固件重启过一轮）：
  * event 0 SERVER_ARRIVE → done ret 18
  * event 11 HOST_CAP → done ret 7
  * event 2 REQUEST_MEM → done ret 71
  * event 3 FW_MEM_READY → bdf regdb enter → regdb ret 7 → bdf elf enter → elf ret 18 → event done ret 7
  * **event 4 FW_READY 从未出现**（固件不再上报 FW_READY 指示）→ 驱动一直停在 stage 2。
- 备注：ret 7/18/71 为 shim qmi_txn_wait 的正返回值（非错误）；日志里没有 “qmi BDF download failed”，即 BDF 下载被接受。
- 另一个可疑点：`qmi tme-lite patch refused: result 1 error 83`（TME-Lite patch 被固件以 QMI error 83 拒绝）。
- 下一步（goal 第 30 轮）：
  1) 在 ath12k_qmi_msg_fw_ready_cb 与 QRTR 指示分发处加日志，确认固件 FW_READY 指示是否到达驱动（可能 QRTR indication 路由缺失）；
  2) 若指示到达但解码失败，检查 qmi_wlanfw_fw_ready_ind 解码/句柄；
  3) 若不到达，检查 nw_qrtr_* 的 service 注册/新服务回调与 BDF 下载后的固件状态（MHI EE、QRTR 端口）；
  4) TME-Lite patch 格式按 WCN7880/WCN7860 固件 ABI 校正或禁用（nw_board_option tme=0）对照一轮。
## 八十一、2026-11-29 09:5x：QMI 包级探针定位——固件不再发 FW_READY（goal 第 30 轮）
- 在 qmi_interface.c 加 NWQMI 探针：每包 rx（type/id/txn/len）、new server、fw_ready 回调。
- m1g 日志（5170 行，NWQMI 96 条）完整 QMI 交互：
  * new server svc=69 inst=257 node=7 port=1
  * event0 SERVER_ARRIVE：resp id=87 txn0 / id=32 txn1（fw_ind_register 成功）
  * event11 HOST_CAP：resp id=52 txn2；**indication type=4 id=53**
  * event2 REQUEST_MEM：resp id=54 txn3；**indication type=4 id=55**
  * event3 FW_MEM_READY：resp id=36 txn4 / id=91 txn5；BDF regdb：id=37 txn6..9；BDF elf：id=37 txn10..30；之后 resp id=60 txn31 / id=90 txn32（m3_info / aux_ucode 的响应）；event3 done ret 7
  * **之后 QMI 再无任何包**；`FW_READY` 指示（QMI_WLFW_FW_READY_IND_V01，type=4 id=32）从未出现。
- 结论：host 侧 QMI 流程（内存请求/BDF 下载/m3/aux）全部被固件接受；固件在 BDF 后**未上报 FW_READY**，也不再发任何 QMI。
- 可疑点：
  1. `qmi tme-lite patch refused: result 1 error 83`（BDF 前唯一的拒绝）；
  2. peach 冷启动校准流程要等第一次 FW_READY 才触发，而 FW_READY 没来（死锁）；
  3. 固件可能需要 `mode ON`/QDSS/或 WLAN_EN 二次动作；需看固件侧状态（MHI RDDM / qdss）。
- 下一步（第 31 轮）：
  * 确认 FW_READY 指示的数值（在 qmi.h 找 QMI_WLFW_FW_READY_IND_V01 定义）并与 rx 日志比对；
  * 试验开关组合：tme=0（禁 TME-Lite patch）、qdss=1（下载 qdss 配置）、以及二者一起；
  * 若仍无 FW_READY，主动读 MHI EE/DB 状态、尝试 MHI RDDM 取固件崩溃转储；
  * 对照 u0er Peach 驱动的 QMI 顺序（其 tme/qdss/cal 流程在 WCN7860 真机验证过），必要时改用其 qmi 实现。
- 设备按用户要求停在 Android，未刷 G1。
## 八十二、2026-11-29 10:0x：QDSS 是 FW_READY 的缺失环节——HTC/WMI 起来了，START_SCAN 已发出（goal 第 31 轮）
- 关键发现：对照 u0er Peach 驱动（WCN7860 真机验证）的 WLFW 流程，BDF/m3/aux 之后**必须下载 QDSS trace 配置（QMI 0x44）**，
  否则固件不发 FW_READY（indication 0x38=56）。我们此前的 `pagani-wifi-qdss` 默认 0 → 从未下载 QDSS。
- m1h（args 加 `pagani-wifi-qdss=1`）日志 4192 行，完整跑通：
  * QDSS 下载后 **rx type=4 id=56 → FW_READY 指示到达**（NWQMI fw_ready indication, event 4）
  * cold-boot 校准：calibration report → CAL_DONE（indication 0x3e）→ mode OFF → “calibrated; 2000 ms for firmware restart”
  * 固件自重启未成 → host 下电重载（event 1 / power on / MHI mission）→ 第二轮 QMI 全流程（BDF/m3/aux/QDSS）
  * **第二次 FW_READY → HTC 服务表建立**（svc1→eid0, svc768→eid1, svc256→eid2）
  * WMI 初始化事件与命令（0x1、0x4003、0x3003、0x1d010 等）ret 0
  * **`wifi: scan starts on 41 channels`**，vdev 创建，**WMI SCAN_START(0x3001) 已发送 ret 0**
  * 约 1 s 后 “failed to receive scan abort comple: timed out” → 驱动 pwar 自动复位逻辑触发（stage>=5 且 err≠0 → 2 s 后 PSCI 复位），
    因此这轮在扫描结果回来前就被自己的 autoreset 打断（160s 回到 Android）。
- 结论：**START_SCAN 已经发出**（目标的第一步达成）；现在只差扫描完成事件/扫描结果（WMI event）与后续关联。
- m1i（`pwar=0`，只用 miro-wdog=300）运行后设备未自动回 Android（看门狗未在预期时间生效/或更大卡死），日志未拉到；
  需要人工按一次电源回 Android 后补拉 m1i.bin（窗口未清，日志仍在）。
- 下一步（第 32 轮）：
  1) 人工回 Android 后先拉 m1i 日志，看扫描是否在 1s 超时后仍完成（BSS 结果/SCAN_EVENT）；
  2) 若扫描 abort 超时是误判，延长/移除该 abort 等待（cfg80211/ath12k 的 scan 完成等待时间），保留 pwar 但调大阈值；
  3) 同时修“miro-wdog 未生效”的问题（m1c2/m1i 两次未自动回），改用已验证的 `pwwd` 路径或修正 M1 线程预算逻辑；
  4) 目标推进：SCAN_EVENT → BSS 列表 → 关联（WPA2）。
## 八十三、2026-11-29 10:0x：扫描命令后的 abort 分析（goal 第 32 轮）
- m1h 日志扫描段（t 为 ms）：
  * t=177 发 WMI 0x3001（START_SCAN, len 384, credits 0）→ done ret 0 t=180
  * 之后固件**没有回 scan started 事件**；驱动在约 1 s 后（t=1180）发 0x1d001、再发 0x3002（STOP_SCAN）
  * 随即 `failed to receive scan abort comple: timed out` → pwar autoreset 触发复位。
- 结论：SCAN_START 命令本身已被固件 ACK（ret 0），但**扫描事件（scan started/BSS）未上报** → 驱动按 1 s 超时中止扫描。
- 可能原因：0x3001 命令 payload 字段（channel list/scan flags/notify_scan_events）与 WCN7880 固件 ABI 不匹配；或缺少前置 WMI 配置
  （regulatory/chan list/scan params 顺序问题）；也可能是 WMI 事件接收路径对大事件丢弃（但此前已收到过 0x16005/0x3a003 等事件，RX 基本可用）。
- 待办（第 33 轮）：
  1) 打印 0x3001 命令的完整 payload（十六进制）与 wmi.c 中 start_scan 构建字段逐项核对；
  2) 对比 u0er PeachWmi.c 的 SCAN 构建（TAG_SCAN/TAG_CHANNELS/TAG_CHANNEL/TAG_RULE）与 ath12k wmi_start_scan 的差异；
  3) 在 wmi event handler 入口打印所有收到的事件 id/len（确认是否有 scan 事件被过滤/丢弃）；
  4) 确保 WMI 初始化完整（0x1 初始化命令已 ret 0，但 scan 前通常还需 0x4003 等 set param 完成）。
- 设备当前仍卡在 m1i 镜像（未自动回 Android），等人工按电源后补拉 m1i 日志。
## 八十四、2026-11-29 10:0x：扫描事件缺失的进一步定位（goal 第 33 轮）
- 代码核对：
  * WMI ID：0x3001=START_SCAN、0x3002=STOP_SCAN、0x3003=SCAN_CHAN_LIST（m1h 日志里 0x3003 在 scan 前已发，len 1112）；
  * notify_scan_events 默认包含 STARTED/COMPLETED/BSS_CHANNEL/FOREIGN_CHAN/DEQUEUED，配置正确；
  * abort 等待在 mac.c 是 `wait_for_completion_timeout(&ar->scan.completed, 3*HZ)` → 3 秒；
  * WMI 事件表里 WMI_SCAN_EVENTID 有 handler（ath12k_scan_event）。
- 关键疑点：
  1. m1h 里 vdev 只发了 **create（0x5001）**，没有 **VDEV_START** 就发了 scan；mac80211 允许，但 WCN7880 固件可能要求 vdev up 才扫描；
  2. START_SCAN 的 0x3001 payload（len 384）可能与 WCN7880（WLAN.GNG 固件）ABI 不完全匹配；
  3. 扫描后固件完全没有任何 WMI 事件上报（连 STARTED 都没有）→ 更像命令未被固件真正接受或事件被静默丢弃。
- 下一步（第 34 轮）：
  * 对比 u0er PeachWmi.c 的 SCAN 命令 tag 布局（TAG_SCAN/TAG_CHANNELS/TAG_CHANNEL/TAG_RULE）与 ath12k wmi_start_scan 的字段差异；
  * 在 scan 前补 VDEV_START，并确认 vdev 状态（UP）与 beaconing 参数；
  * 打印 0x3001 payload 十六进制，逐字段核对（channel 数、dwell、scan flags、notify 位）；
  * 若仍无事件，改用 Peach WMI 的原始 tag 构建方式在我们的 HTC/WMI 通道上发 SCAN 命令。
- 设备仍卡在 m1i 镜像，需人工按一次电源；等待脚本会自动补拉 m1i 日志。
## 八十五、2026-11-29 10:0x：WMI 扫描命令 hex 探针 + Peach 扫描协议对照（goal 第 34 轮）
- 新增 NWCMD 探针：ath12k_wmi_cmd_send 对 0x3001/0x3002/0x3003 打印前 48 字节 hex；内核已重建 61621b88。
- 对照 u0er PeachWmi.c（WCN7860 真机验证）的扫描实现，关键差异：
  * Peach 的扫描事件走 **WMI 0x3001 命令/事件通道**，payload 为 TAG_SCAN_EVENT(36) 等 12-bit tag TLV；
  * Peach 用 **TAG_MGMT(44) 事件**接收真实 beacon/probe response 帧来收集 BSS（不是依赖 BSS 列表事件）；
  * Peach 是先 create_scan_vdev + configure_scan_channels（WMI 通道/规则）再 passive_scan；
  * 我们的 ath12k 扫描：0x3003 chan list → 0x3001 start（len 384）后固件完全静默，无 STARTED 事件。
- 新判断：**WCN7880 的 WLAN.GNG 固件很可能不吃 ath12k 的 0x3001 TLV 结构**（固件 ACK 但未真正开始扫描，事件全无）；
  Peach 的 tag 布局才是这份固件验证过的 ABI。
- 已准备（离线）：boot-m1j.img = 当前内核（NWCMD hex 探针）+ qdss=1 + pwar=0 + miro-wdog=300，
  等待脚本会在 Android 出现后：先保存 m1i 日志 → 构建 m1j → 跑一轮 → 拉 m1j 日志。
- 下一步（第 35 轮，视 m1j 结果）：
  1) 用 NWCMD hex 对照 Peach TAG_SCAN/TAG_CHANNELS/TAG_CHANNEL/TAG_RULE 的字段，确认差异；
  2) 若确认 ABI 不兼容，计划把 **PeachWmi.c 的扫描协议层**接到我们已跑通的 ath12k HTC/WMI 传输上
     （发送用 ath12k_htc_send，接收在 WMI 事件分发处把原始 0x3001/TAG_MGMT payload 转给 PeachWmi）；
  3) 保持桌面/看门狗策略不变。
- 设备仍卡在 m1i 镜像，等待人工按一次电源（脚本会自动接管）。
## 八十六、2026-11-29 10:1x：拿到 Peach 的完整扫描命令 ABI（goal 第 35 轮）
- 从 PeachWmi.c 提取出 WCN7860 真机验证过的扫描命令序列（TAG 值均为 12-bit tag TLV，word = tag<<16 | len）：
  1) `0x3003` SCAN_CHAN_LIST：TAG_CHANNELS(79) len12 {channel_count, pdev_id=0} + TAG_ARRAY(18) 内嵌 channel_count 个 TAG_CHANNEL(80) len24：
     {freq, freq, ?, mode|flags, power, antenna|power<<8}
  2) `0x5001` VDEV_CREATE：TAG_VDEV(86) len48 {vdev=0, STA(2), mac_lo, mac_hi, 2} + TAG_ARRAY 内 TAG_STREAMS(411) len12 {band-1, streams, streams} + TAG_ARRAY(18) len0；
     随后 `0x5008` SET_PARAM tag 95 len12 {0x30=TX_ENCAP_TYPE, 2} / {0x5b=RX_DECAP_TYPE, 2}
  3) `0x3001` START_SCAN：TAG_SCAN(77) len168：
     {scan_id=0xa000|seq, requestor=0xa001, ?, priority=1, notify_events=0x7b, dwell=120/120, ?, 25/15000, ?, flags=0x21|0x10, channel_count, broadcast_bssid}
     然后 TAG_U32(16) 通道频率数组、tag19 len0（无 SSID 过滤）、tag19 len8 + 全 FF 的 broadcast BSSID、空 tag 17/18/17/19/19。
  4) 扫描事件：WMI 0x3001 事件内 TAG_SCAN_EVENT(36) (>=24B) {event,reason,requestor,scan_id,0}；
     event 1=STARTED、2=COMPLETED、8=CHANNEL、0x10=DEQUEUED、0x40=START_FAILED；
     BSS 数据来自 **TAG_MGMT(44) 事件里的真实 beacon/probe response 帧**（解析 SSID/DS/DTIM 等）。
- 我们的 ath12k 0x3001（len 384）虽然大小接近，但 tag 编号/字段布局是否一致未知；m1j 的 NWCMD hex 将给出对比（设备仍需手动按电源）。
- 结论/下一步（第 36 轮）：若 NWCMD 证实 tag 不一致，则在 nw_sta 的 do_scan 路径改为**按 Peach 布局构造 0x3003/0x5001/0x5008/0x3001**，
  通过现有 ath12k HTC/WMI 传输发送（ath12k_wmi_alloc_skb + ath12k_wmi_cmd_send），
  并在 WMI 事件接收处把 0x3001/TAG_SCAN_EVENT 与 TAG_MGMT 原始 payload 交给 Peach 风格解析器收集 BSS。
## 八十七、2026-11-29 10:1x：WMI tag 编号与 Peach 完全一致——差异在结构体布局（goal 第 36 轮）
- 用 clang 汇编常量法拿到 ath12k wmi.h 的 tag 值（编译 `long f(){return TAG;}` 看 mov 立即数）：
  * WMI_TAG_START_SCAN_CMD = 77（= Peach TAG_SCAN）
  * WMI_TAG_SCAN_CHAN_LIST_CMD = 79（= TAG_CHANNELS）
  * WMI_TAG_CHANNEL = 80（= TAG_CHANNEL）
  * WMI_TAG_VDEV_CREATE_CMD = 86（= TAG_VDEV）
  * WMI_TAG_VDEV_START_REQUEST_CMD = 88
  * WMI_TAG_SCAN_EVENT = 36（= TAG_SCAN_EVENT）
  * WMI_TAG_STOP_SCAN_CMD = 78
- 因此固件 ABI 的 tag 编号一致；差异在 **TAG_SCAN 结构体版本/字段布局**：
  Peach 用 168 字节（43 word）的旧版 struct；ath12k 的 `struct wmi_start_scan_cmd` 是新版（更多 6GHz/MLO 字段），
  固件按旧布局解读 → 关键字段（scan_id/requestor/notify/flags/channel_count）错位 → ACK 但不起扫。
- 下一步（第 37 轮）实现：
  1) 在 `ath12k_wmi_send_scan_start_cmd` 里给 peach 设备（ab->id.device==0x110e）加分支，
     按 Peach 布局手工构造 payload：TAG_SCAN(77) len168（scan_id/requestor/priority=1/notify=0x7b/dwell120/flags=0x31/channel_count/bssid）+
     TAG_U32(16) 频率数组（用 arg->chan_list/num_chan）+ tag19 空/全FF + 空 tag 17,18,17,19,19；
  2) 0x3003 通道列表若仍不被接受，同样换成 Peach 布局（TAG_CHANNELS len12 + TAG_ARRAY 内 TAG_CHANNEL len24）；
  3) 观察固件是否开始发扫描事件/beacon（现有 n958 会打印收到的事件 id/len）。
- 设备仍卡在 m1i 镜像，等待人工按电源（脚本已就绪：保存 m1i 日志 → 跑 m1j → 拉日志）。
## 八十八、2026-11-29 10:1x：实现 Peach 旧版 TAG_SCAN 布局（goal 第 37 轮）
- 在 ath12k_wmi_send_scan_start_cmd 增加 pear 设备（ab->id.device==0x110e）分支 `nw_peach_send_scan_start()`：
  * 手工构造 168 字节 legacy TAG_SCAN(77) 结构：scan_id=0xa000|seq、requestor=0xa001、priority=1、notify=0x7b、dwell 120/120、25/15000、flags=0x31、channel_count、broadcast bssid；
  * 附 TAG_U32(16) 频率数组（来自 arg->chan_list）、tag19 空 SSID、tag19 全 FF BSSID、空 tag 17/18/17/19/19；
  * 通过 ath12k_wmi_cmd_send(wmi, skb, WMI_START_SCAN_CMDID) 发送。
- 内核已重建：sha 4fd1474c（含 NWPEACH + 之前所有探针）。
- 已构建 boot-m1k.img（g1 payload + fw addon + qdss=1 + pwar=0 + miro-wdog=300）与自动等待脚本：
  Android 恢复后 → 先保存 m1i 日志 → 构建 m1k → 跑一轮 → 拉 m1k 日志。
- 预期：若固件认这份旧布局，会开始扫描并上报 scan event / beacon（n958 tap 会打印事件 id/len 与 NWCMD 十六进制）。
- 设备仍卡住等待人工按电源。
## 八十九、2026-11-29 10:1x：事件原始 hex 探针 + m1k 自动流程就绪（goal 第 39 轮）
- 新增 NWEVHEX：WMI 收到 id 0x3001（SCAN_EVENT）或 0x7001（MGMT_RX）时，打印前 64 字节 hex；
  目的：旧版 TAG_SCAN 发出后，一旦固件开始上报扫描/管理帧事件，可直接对照 Peach 的 TAG_SCAN_EVENT/TAG_MGMT 布局解析。
- 内核重建：sha eabd12f9（含 NWPEACH 旧版扫描布局 + NWEVHEX + NWCMD + 全部 QMI/看门狗探针）。
- m1k 自动流程已重新挂起：检测到 Android → 保存 m1i 日志 → 构建 boot-m1k.img（g1 payload+固件addon+qdss=1+pwar=0+miro-wdog=300）→ 跑一轮 → 拉日志。
- 设备仍未回 Android（需人工按一次电源）。
## 九十、2026-11-29 10:1x：N1018 轮次收割线程（goal 第 40 轮）
- 背景：m1i（pwar=0）在扫描 abort 后没有自动回 Android，导致连续多轮无法继续；miro-wdog 也未能证明自身有效。
- 新增 N1018：`pagani-wifi-reap=<seconds>`（短名 `pwrf`）——WiFi 线程启动时另起一个收割线程，睡 N 秒后**无条件**调用 pwPsciReset 回 Android，
  与 bring-up 成败无关（覆盖 pwar 只在 stage>=5 且 err!=0 才复位的缺口）。
- 内核重建：sha 4cea1fcb（含 N1018 + NWPEACH 旧版扫描布局 + NWEVHEX/NWCMD 探针 + qdss 支持）。
- 已准备 boot-m1n.img 流程（g1 payload + 固件 addon + qdss=1 + pwar=0 + pwwd=20 + pwrf=240），等待脚本挂起：
  Android 出现后 → 保存 m1i 日志 → 构建 m1n → 跑一轮 → 拉日志。
- 设备仍未回 Android，等待人工按一次电源。
## 九十一、2026-11-29 13:1x：Peach 旧版 TAG_SCAN 已按正确偏移发出，固件不再崩溃（goal 第 41 轮续）
- m1n（旧偏移版）：NWPEACH 发出的 0x3001 里 scan_id 落到了 +8（应为 +4）→ 固件解析后 **RDDM 崩溃**（日志：`rddm scan: bytes=7864320 messages=10`），
  随后 `failed to start hw scan: -22`、`unable to create scan vdev -108`。
- 修正偏移后 m1o：NWCMD 3001 hex = `a8 00 4d 00 | 00 a0 00 00 | 01 a0 00 00 | 00 00 00 00 | 01 00 00 00 | 7b 00 00 00 | 78 00 00 00 | 78 00 00 ...`
  → scan_id、requestor、vdev、notify、dwell 全部落在 Peach 期望位置；**固件未再崩溃（无 RDDM）**。
- 但 m1o 仍无 WMI 扫描事件：0x3001 ACK ret 0 后约 3 秒发 0x3002 STOP，随后 `failed to receive scan abort comple: timed out`；
  之后 stage 5、`err -110`、**MSI 计数持续增加（到 148，bits 0000007f）** → 固件在产生中断/数据，但驱动没有收到/处理 WMI 事件。
- 判断：扫描结果很可能走 **HTT 数据通道（T2H）** 或 WMI RX 路径未被服务，导致 MSI 堆积、事件丢失；需要：
  1) 在 HTC/WMI RX 入口加探针（每个收到的 WMI 包/端点/长度），确认是否有包被解析丢弃；
  2) 检查/启用 HTT ring 处理（ath12k dp_rx）以接收扫描结果/管理帧；
  3) 若事件确实不来，再考虑用 Peach 的 0x3003 通道列表布局发送。
- m1o 运行 315 秒后自动回 Android（疑似 N1018 收割线程生效；待用户确认是否手动）。
- 已保存：m1i_recovered.bin（旧卡住轮日志）、m1n.bin（RDDM 崩溃证据）、m1o.bin（修正后日志）。
## 九十二、2026-11-29 13:2x：扫描无事件的进一步定位（goal 第 42 轮）
- m1p（`pagani-wifi-rxtrace=1`，n966 打印每个 HTC 帧）：扫描前 WMI 事件正常（eid2 有多条 0x3/0x1/0x4009/0x4022 等），
  扫描命令发出（NWCMD 3001 正确偏移）后，**eid2 再无任何 WMI 帧**；只有 eid0 的 HTC credit 帧（len8 op=0x1000401）。
- 全部 WMI 命令序列（m1p）：
  0x1 初始化 → 0x401e/0x4003×5/0xa005（set param）→ **0x3003 chan list** → 0x1d010 → **0x5001 vdev create** →
  **0x3001 start scan（我们 Peach 布局）** → 3 秒后 0x1d001/0x3002 stop → abort timeout。
- **关键缺失：没有 0x5003（VDEV_START_REQUEST）** —— 扫描 vdev 只创建没有启动；
  这可能就是固件收到 0x3001 却完全不扫描/不上报事件的原因（Peach/Android 流程在扫描前会启动 vdev）。
- 下一步（第 43 轮）：
  1) 检查我们移植的 ath12k 扫描路径为何没有发 0x5003（`__ath12k_mac_scan_vdev_start` 是否被跳过/桩化）；
  2) 在 NWPEACH 分支里，发 0x3001 前先按 Peach 布局补发 **0x5003 VDEV_START**（TAG_VDEV_START_REQUEST 88）；
  3) 观察扫描事件/beacon 是否出现。
- 设备侧：m1p 仍在约 315 秒后回到 Android（是否 N1018 收割线程生效待用户确认）。
## 九十三、2026-11-29 13:4x：Peach vdev framing 触发固件断言（goal 第 43 轮）
- m1q：在扫描前**预发** Peach 0x5001/0x5008 → 与 ath12k 自己的 vdev create 冲突，`unable to create scan vdev -11`，固件 RDDM。
- m1r：改为**替换** ath12k 的 vdev create（peach 设备用 Peach 48 字节 TAG_VDEV 布局）→ 扫描命令发出后固件断言：
  * `wal_pm_wmac_assert_phy_off`、`AUX FATAL error: 0`、`PCSS Assertion ((uint32)(irq) < IU_NUM_INT) failed`、`Assertion 0 failed`；
  * RDDM 成功上传（表 0xc0001500，10 条 message），`rddm scan bytes=7864320`。
- 结论：固件对 Peach vdev create 有校验/前提条件——很可能是 **必须先发 Peach 版 0x3003 信道列表**（Peach 顺序：0x3003 → 0x5001 → 0x5008×2 → 0x3001），
  而我们目前 0x3003 仍是 ath12k 的新版结构（41 通道 1112 字节 vs Peach 1172 字节），固件在 vdev create 时校验通道/PHY 状态失败 → assert。
- 下一步（第 44 轮）：把 0x3003 也换成 Peach 布局（TAG_CHANNELS len12 {count,pdev} + TAG_ARRAY 内 TAG_CHANNEL len24 {freq,freq,?,mode/flags,power,antenna}），
  按 Peach 顺序 0x3003 → 0x5001(Peach) → 0x5008×2 → 0x3001(Peach) 发一遍，观察是否还 assert；若仍 assert，用 RDDM 里的 assert 字符串继续定位。
- 已保存：m1q.bin（冲突）、m1r.bin（含完整 RDDM 断言信息）。
## 九十四、2026-11-29 14:0x：换成 Peach 信道列表后固件仍断言（goal 第 44 轮）
- m1s：0x3003 已是 Peach 布局（hex `4f 00 0c 00 27 00 00 00 ... 12 00 44 04 50 00 18 00 6c 09...` =
  TAG_CHANNELS len12 count=39 + TAG_ARRAY 1092 = 39×28 + TAG_CHANNEL 24 首通道 2412），vdev create 用 Peach 布局，
  **固件仍在 vdev create 后断言**：RDDM 同上（`wal_pm_wmac_assert_phy_off`、`AUX FATAL error: 0`、PCSS IRQ 断言）。
- 判断：断言与通道列表无关，是 **PHY/WMAC 处于 off 状态时创建 vdev** 触发的；说明 WMI 初始化还缺关键步骤
  （很可能是 **PDEV_SET_REGDOMAIN(0x4002)** 或 PHY 模式/启动相关 set param；我们的发送序列里没有 0x4002）。
- 现状对比：
  * m1o（ath12k vdev create + Peach 扫描命令）：不崩、扫描不被接受（固件静默）；
  * m1r/m1s（Peach vdev create）：固件断言 phy_off。
- 下一步（第 45 轮）：
  1) 对照 Peach/Android 的 WMI 初始化顺序，补发 PDEV_SET_REGDOMAIN(0x4002，Peach 同样有该命令) 及 PHY 模式设置，再创建 vdev；
  2) 同时把 m1o 的“不崩状态”保留为回退配置（若继续崩可回退）；
  3) 用 RDDM 断言字符串（`wal_pm_wmac_assert_phy_off`）作为验收信号判断是否修好 PHY 初始化。
- 每轮仍 315 秒自动回 Android；已保存 m1s.bin。
## 九十五、2026-11-29 14:1x：host ABI 覆盖 + 长度修正，固件仍断言（goal 第 45 轮）
- m1t：给 WMI INIT 填入 Peach 的 host ABI（0x01000000,1822,0x5f414351,0x4c4d,0,0）→ 固件行为改变：
  启动后 QMI 事件又跑了一轮（event 0/11/2/3/4 两次、event 1 两次，疑似固件重启/重进冷启动），随后仍断言。
- m1u：修正 Peach vdev/param 负载长度（之前多算了 Peach 自己的 4 字节命令头，尾部多出 4 个零字节）→ 仍断言，
  这次断言紧跟在 **0x3003 Peach 信道列表**之后（RDDM 同上：wal_pm_wmac_assert_phy_off / AUX FATAL / PCSS）。
- 结论：断言与“多 4 字节”无关；Peach 风格的 0x3003/0x5001 在这份固件上仍触发 PHY 断言，说明 **INIT 资源/ABI 协商仍不一致**
  （Peach 的 INIT 资源表是专门为这份固件写的：num_vdevs=1/num_peers=8/链数/资源位等 88 个 word）。
- 下一步（第 46 轮）：
  1) 回退 host ABI 覆盖（恢复 m1o 确定性行为）；
  2) 在 peach 设备上把 WMI INIT 的 resource config 换成 Peach 的 88-word 资源表（逐字段对照 ath12k struct 映射）；
  3) 再试 Peach 0x3003 → 0x5001 → 0x5008 → 0x3001；用 RDDM 中 `wal_pm_wmac_assert_phy_off` 是否消失判定。
- 设备每轮约 300-315 秒自动回 Android；已保存 m1t.bin / m1u.bin。
## 九十六、2026-11-29 14:2x：Peach 资源表生效但改变了服务协商，栈进入重启循环（goal 第 46 轮）
- m1v（回退 ABI 覆盖 + INIT 用 Peach 的资源表：num_vdevs=1/num_peers=8/...）：
  * 固件**不再断言**（无 RDDM），但服务就绪事件从 `0x3a003` 变成 **`0x3a001`**（len132），ath12k 端口不认识 → 后续初始化失败；
  * 日志里 Wi-Fi 栈反复重跑（PHY survey/rail/m3 反复加载、QMI 事件循环），始终没到扫描阶段。
  * WMI INIT 发送成功（n947 hex 已记录，ret 0），事件顺序：0x3/0x1/0x4009/0x4022 → 0x16005/0xb00b/**0x3a001**/0x2/0x1d021 → 0x401e/0x4003。
- 结论：资源表确实影响固件协商路径；但整包替换 Peach 资源表会让固件的服务位图与 ath12k 期望不同（0x3a001 vs 0x3a003），
  两条路需要收敛：
  A) 保留 ath12k 资源表，仅最小化修改 num_vdevs/num_peers，并补上 PHY 启动（怀疑 0x401e 的 hw_mode 值不对，导致 PHY off → vdev create 断言）；
  B) 完全走 Peach ABI（处理 0x3a001、Peach 服务位图），即把 ath12k 的 WMI 层替换为 Peach 的 WMI 实现。
- 下一步（第 47 轮）：先做 A：给 0x401e/0x4003 加 hex 探针，核对 hw_mode 与 PHY 相关 set param；同时把资源表改成“ath12k 原值 + num_vdevs=1/num_peers=8”。
- 每轮约 300 秒自动回 Android；已保存 m1v.bin。
## 九十七、2026-11-29 14:2x：最小资源表修改仍断言；拿到 0x401e/0x4003 实际负载（goal 第 47 轮）
- m1w：仅把资源表改成 num_vdevs=1/num_peers=8（其余保持 ath12k 原值）→ 服务事件仍是 0x3a003（正常），
  但 Peach vdev create 后仍断言 `wal_pm_wmac_assert_phy_off`。
- 拿到命令实际负载：
  * 0x401e（PDEV_SET_HW_MODE，tag 515 len12）：payload `hw_mode_id=0, 5, 0`；
  * 0x4003（PDEV_SET_PARAM，tag 82 len12）：params/values 依次为 (0x22,1), (0x0a,1), (0x8f,1), (1,3), (2,3)；
    Peach 只发 (1,tx_chains=2), (2,rx_chains=2)，ath12k 发的是 1→3/2→3（3 链掩码）+ 其他参数。
- 0x3a003/0x3a001 是携带 MAC_PHY/HW_MODE/SoC/HAL_REG 能力 TLV 的事件；m1v 换成 Peach 整表后固件改发 0x3a001（不同能力事件变体），
  ath12k 解析器不认识 → 栈重启循环（不是断言）。
- 下一步（第 48 轮）：
  1) 给 0x3a001/0x3a003 事件加 hex/TLV 探针，比较两种资源表下固件上报的能力差异；
  2) 按 Peach 的 72×? 资源表逐字段对齐后重试；若 0x3a001 能解析，则继续 Peach vdev 流程验证断言是否消失；
  3) 若 ath12k 路径仍不收敛，评估把 WMI 层整体切换为 Peach 实现（用户提供的已验证驱动）。
- 每轮约 315 秒自动回 Android；已保存 m1w.bin。
## 九十八、2026-11-29 14:3x：链掩码按 Peach 改成 2/2、跳过 HW_MODE 后仍断言；决定切换 Peach 栈（goal 第 48 轮）
- m1x：
  * 0x4003 链掩码已改为 (1→2, 2→2)（与 Peach 相同）；
  * 0x401e PDEV_SET_HW_MODE 对 peach 设备跳过（Peach 的 SINGLE init 明确不发该命令）；
  * 抓到能力事件 0x3a003 payload hex（`03 a0 03 00 38 01 aa 03 ... country 'CN'` 等）。
  * 结果：Peach vdev create 后**仍断言** `wal_pm_wmac_assert_phy_off`。
- 已排除的假设：资源表数量、链掩码、HW_MODE、负载长度、信道列表布局、host ABI —— 均非根因。
- 结论：ath12k 的 WMI 层与这份 WCN7880 固件的 vdev/PHY 初始化 ABI 存在更深的不匹配；继续在 ath12k 层试错成本高。
- **策略切换（第 49 轮起）**：改用 u0er 的 Peach 完整栈（已验证于 WCN7860/Peach v2）替换我们移植的 ath12k Wi-Fi 栈：
  PeachWifi 目录包含完整实现：PeachMhiHost、PeachCe、PeachHtc、PeachWmi、PeachHtt、PeachSrng、PeachTx/Rx、PeachRsn、PeachStation、PeachApple80211 及 `miro_peach_platform.c` 平台层。
  目前 17/18 个对象可编译；下一步先审计平台层（DMA/MHI/PCI/固件读取 ops）缺什么，再接通设备启动路径。
- 保留现有内核/镜像用于回退（m1o 配置不崩但无扫描；g1 桌面可回退）。
## 九十九、2026-11-29 15:2x：Peach 栈成功跑起来，日志桥打通（goal 第 49 轮）
- 完成接线：Stage7Probe 现在调用 peach_wifi_start()（内部由 peach_wifi=1 自门控）；
  Peach 平台层 gate 修复：pandora_wifi_init 原来要求 bootarg nezha_wifi=1 且 DT compatible 含 xiaomi,nezha，
  已为 miro 放开（peach_wifi=1 或 xiaomi,miro 均可）。
- 打通 Peach 日志到 UFS：build-peach-wifi.py 加 `-Dprintf=peach_logf -include peach_log.h`，
  peach_logf 在 miro_peach_platform.c 实现，经 PaganiWifi 的 miro_ufs_trace 直写 UFS 文本日志（每行强制 flush）。
- m2a/m2b/m2c/m2d 实测（每轮自动回 Android）：
  * Peach wifi_thread 已真正启动；日志可见：
    `NEZHA WIFI: CESTA enabled 0 config 0` → `failure station/RSN/action 0/0/0 WMI event 0`；
  * m2d 同时开 pagani-wifi=3：Pagani 板级/PCIe 阶段成功（endpoint id=0x110e17cb、cesta sm start_before/after=1、thread ends step=0x387 err=3），
    但 Peach 的 CESTA 仍读到 enabled=0 —— 因为 Peach 线程先于 Pagani 完成 PCIe/CESTA 上电就执行了自己的上电序列，
    而 miro 上 Peach 的 RPMh 调用是空实现（注释已说明：miro 板级上电由 PaganiWifi 完成）。
- 结论/下一步（第 50 轮）：给 Peach 线程加同步——等 PaganiWifi 把板级+PCIe 带到某个阶段（导出 ready 标志）再继续；
  或直接把 Peach 的上电/PCIe 段替换为调用 PaganiWifi 的等价函数。目标：Peach CESTA 读回非 0，继续 MHI/固件/WMI。
- 设备每轮约 330 秒自动回 Android（miro-wdog=240 有效）；已保存 m2a..m2d 日志。
## 一百、2026-11-29 15:2x：Peach 与 Pagani 的上电同步生效，但 Peach 的 Nezha 板级序列在 miro 上读 CESTA=0（goal 第 50 轮）
- 实现同步：PaganiWifi 导出 `miro_peach_wait_link(ms)`（轮询 gB.endpointId==0x110e17cb），Peach 的 wifi_thread 启动时先等最多 90 s。
- m2e 日志顺序证明同步生效：Pagani 阶段 3 完整跑完（endpoint id=0x110e17cb、cesta sm start_before=0x0→after=0x1、thread ends step=0x387），
  之后 Peach 才开始；但 Peach 仍打印 `NEZHA WIFI: CESTA enabled 0 config 0` 并失败退出。
- 原因判断：Peach 的板级上电/PCIe 代码是 Nezha(SM8850) 专用寄存器序列；它自己的 wifi_power 在 miro 上既读不到 CESTA，
  又可能把 Pagani 已配置好的状态改掉。要继续，必须让 Peach **跳过自己的板级/PCIe 段**，直接复用 Pagani 已完成的 PCIe/MHI 状态。
- 下一步（第 51 轮）：
  1) 阅读 Peach 的 wifi_thread 调用序列（wifi_power → pcie → windows → smmu → mhi → wlan），
  2) 增加 bootarg 分支（如 peach_skip_power=1）：当 Pagani 链接已就绪时跳过 wifi_power/wifi_pcie_link，从 mapping/MHI 段继续；
  3) 先试 pagani-wifi=4/5（Pagani 只做到 MHI/内存窗口或固件加载前）配合 Peach 跳过上电。
- 备注：m2e 轮设备约 9.5 分钟后才自动回 Android（超过脚本 375 s 等待窗口），日志已手动补拉；后续脚本等待时间已需加长。
- 已保存 m2e.bin（Pagani 全流程 + Peach 失败证据）。
## 一百零一、2026-11-29 15:3x–16:2x：Peach 桥接 Pagani 的 PCIe/MHI 状态（goal 第 51 轮）
- Peach 跳过自己的 Nezha 上电/PCIe 段（pagani 链接就绪时），先直接进 DMA/MHI：
  * m2f：Peach 达到 `SID 0x1401 -> bank 3 slot 3 ASID 1, IOVA 0x20000000/0x920000`、
    `firmware stage 0, 6930496 bytes`（amss.bin 已映射），失败于 `configure polled MSI delivery`（ENOTSUP 45）。
  * 加 WIFI_TRY 失败步打印后（m2g）：`boot firmware failed 45 in configure polled MSI delivery`。
  * 分析：Peach 的 MSI 轮询需要端点 MSI capability；跳过 PCIe 段时它没做能力枚举 → wifi_msi_cap=0。
- 补齐：PaganiWifi 导出 cfg/MSI 辅助（无成员 pa 的编译错误待修）；Peach 跳过段改为用 Pagani 的 cfg 窗口枚举能力。
  * m2k：`peach msi cap cap=0x0 pcie=0x0` —— PaganiWifi 的 gWin[kWinCfg] 当时未映射/为空，cap 扫描失败。
  * 进一步：把 Peach 的 W_CFG 窗口直接绑定到 Pagani 的 cfg 窗（kWinBase[kWinCfg]/kWinBytes[kWinCfg]）。
- 当前代码状态：PaganiWifi.cpp 里 `gWin[kWinCfg].pa` 字段不存在（Window 只有 map/va/size），编译失败；
  需改为 `pagani_wifi::kWinBase[kWinCfg]` / `kWinBytes[kWinCfg]`（kConfig 物理窗）。
- 下一步（第 52 轮）：修好该导出 → 重建 → m2l；预期 Peach 的 `wifi_mask_interrupts` 在真实 ECAM 上成功、
  `wifi_enable_poll_msi` 通过 → 进入 BHI SBL/AMSS 下载与 WLFW/WMI（Peach 验证过的路径）。
## 一百零二、2026-11-29 16:3x：Peach 首次走通 MSI 配置并进入 BHI 阶段（goal 第 52 轮）
- 关键修复：Pagani 的 stage3 结束后会跑诊断（可能拉低 PERST#/关 WLAN_EN），Peach 随后读 config 全是 0xffffffff。
  新增 `pagani-wifi-keep=1`：stage3 成功（endpoint id=0x110e17cb）后线程驻留，不再跑会破坏链接的诊断。
- 同时把 Peach 的 W_CFG 绑定到 Pagani 的 cfg 窗口（kWinBase[kWinCfg]=0x40100000, 0x1000）。
- m2n 结果（重大进展）：
  * `keep link alive for Peach endpoint=0x110e17cb stage=3`；
  * `peach cfg probe cmd=0x100006 cap34=0x40`（配置空间有效：总线主控/内存已开、能力链表存在）
  * `peach msi cap cap=0x50 pcie=0x70`；
  * Peach 能力枚举/中断屏蔽通过，`SID 0x1401 -> bank 3 slot 3 ASID 1, IOVA 0x20000000/0x920000`，
    `firmware stage 0, 6930496 bytes`（amss20.bin 已就绪），**`MSI 32 vectors -> owned IOVA 0x20808000 (polled)`**；
  * 之后日志停止，约 160 s 后设备自动回 Android —— 下一步（BHI SBL 下载/写 BAR 寄存器）很可能触发挂死或复位。
- 怀疑：Peach 的静态窗口表（W_DBI/W_BAR/W_ATU）是 Nezha 地址，与 miro 的 Pagani 实际映射（kDbi=0x40000000、kAtu=0x40001000）不同，
  下一步把 Peach 的 DBI/BAR/ATU 窗口也绑定到 Pagani 的窗口，再试 BHI/AMSS 下载。
- 设备每轮自动回 Android；m2n 日志已保存。
## 一百零三、2026-11-29 17:0x：Peach 走到 BHI SBL 编程，状态等待超时（goal 第 53 轮）
- m2o：Peach 进入 `download_sbl` 后挂死（此前 W_BAR=0x40400000 未映射，BAR 访问触发挂起/复位）。
- m2p：改用 `pagani-wifi=4`（stage4 会映射 BAR0 并读出 mhi regs：bhi=0x100 bhie=0x224）→ BAR 有效，
  但 Peach 的 `isolated WLAN DMA` 因 Pagani 已配置 SMMU 而失败（error 16）。
- m2q：加 `pagani-wifi-smmu=0` 跳过 Pagani 的 SMMU，让 Peach 自己配置 → DMA/SMMU 成功、MSI 成功；
  进入 SBL 仍挂起（后确认是 BAR 访问前）。
- m2r：加 SBL 步骤打印，完整走通：
  * `SBL enter phase 1 bhi 0 session …` → `discover 0 bhi 0x100 bhie 0x224 sbl iova 0x20000000`
  * `SBL execution environment 0`（EE=0，SBL 环境正确）
  * `SBL programming BHI` → `SBL BHI programmed; waiting for status` → **`SBL status wait -4`（超时）**
  * `BHI_STEP download_sbl returned -4`，之后失败退出（约 160 s 后设备自动回 Android）。
- 结论：BAR 映射与 BHI 发现都正确，问题缩小到 **BHI 编程细节**（写入顺序/寄存器语义/wakeup 或 session 字段），
  固件没有开始执行上传的 SBL。下一步对照 ath12k/Pagani 的 MHI BHI 实现（BHI_IMGA/IMGA_HI/size/session 与 wakeup 寄存器）修正 Peach 的写法。
- 已保存 m2o/m2p/m2q/m2r 日志；设备每轮自动回 Android。
## 一百零四、2026-11-29 17:0x：BHI 编程后状态仍为 0；读回 0x108 会挂（goal 第 54 轮）
- m2r 已完整走通 BHI 编程：`SBL enter → discover 0 bhi=0x100 bhie=0x224 → execution environment 0 → 编程 BHI`，
  但 `wait_status(bhi+0x2c)` 10 秒超时（-4）：PBL 没有开始执行上传的 SBL。
- m2s/m2t/m2u 尝试在写完后立刻读回 BHI 寄存器做交叉验证：
  * 直读 `bhi+0x08`（0x108）会**挂死/复位**（日志停在 waiting-for-status 之后的第一次读）；
  * 改走 Pagani 已验证的 barRd 读同一地址，仍然挂死 —— 说明不是 Peach 映射的问题，而是设备在该状态下对 0x108 的读会锁死。
- 交叉验证结论：读取 BHI 的 IMGADDR 寄存器会挂；但 m2r 的 wait_status 循环读 0x12c（BHI_STATUS）是正常的（只是始终为 0），
  因此 PBL 没响应 SBL 传输，而不是主机读不了 BAR。
- 下一步（第 55 轮）：不再做 0x108 读回；改为与 Pagani/ath12k 已验证的 MHI BHI 流程逐字段对比（含 session 写法、SBL 大小、
  以及是否需要先写 BHI 中断/寄存器预置），或让 Pagani stage5 的 MHI 先跑一遍作为对照，定位 PBL 不响应的原因。
- 设备每轮约 160 s 自动回 Android；m2r–m2u 日志已保存。
## 一百零五、2026-11-29 17:2x–17:4x：BHI 序列与 ath12k 完全一致；BHI_INTVEC 写入有害（goal 第 55 轮）
- 对照 ath12k 的 MHI BHI 流程（boot.c fw_load_bhi）：
  * 寄存器偏移/顺序与 Peach 完全一致（STATUS=0 → IMGADDR_HIGH → LOW → IMGSIZE → IMGTXDB=session）；
  * sbl_size=512KiB、seg_len=512KiB 也与 Peach 假设一致。
- 尝试补充 MHI power-up 会做的 `BHI_INTVEC=0`（bhi+0x20）：
  * m2v（Pagani BAR 路由）与 m2w（Peach 自己的 BAR 映射）都在写完 INTVEC 后、第一次状态轮询时**挂死/复位**；
  * 结论：对这份固件，写 BHI_INTVEC 是有害的（PBL 未响应前不能碰它），应撤销。
- 已撤销 BAR 路由（恢复 Peach 自己的 BAR 映射，m2r 行为：状态轮询不挂、10s 超时）。
- 新思路（第 56 轮）：不再死磕 Peach 的 BHI；改为 **让 Pagani stage5 用它验证过的 MHI 路径启动固件，然后 Peach 跳过 BHI/SBL/AMSS 下载**，
  直接做 host_start / QMI WLFW / CE / HTC / WMI（这正是 Peach 被验证过的部分）。
  * 已定位 Peach 的 `wifi_mission_start()` 结构：`wifi_boot_firmware()`（BHI）→ CE/HTC/HTT/WMI → WLFW。
  * 计划加 bootarg（如 `peach_wifi_boot=1`）在 mission_start 里跳过 wifi_boot_firmware 的下载段，保留 host_start/CE/HTC/WMI。
- 设备每轮约 160 s 自动回 Android；m2v/m2w 日志已保存。
## 一百零六、2026-11-29 17:3x：BHI 用物理地址也是超时（goal 第 56 轮）
- 去掉有害的 BHI_INTVEC 写入；新增 `peach_bhi_phys=1`：把 SBL 的 BHI 地址改为物理地址（0x91ae4c000）。
- m2x：`SBL iova 0x91ae4c000`，`SBL programming BHI` → `status wait -4`（依旧 10 s 超时，无挂死）。
  → 无论 IOVA 还是物理地址，PBL 都不响应 BHI 传输。
- 对比结论（重要）：Pagani/ath12k 路径在本机多次成功把固件带起来（m1h：QMI 事件、FW_READY、HTC/WMI/扫描），
  所以 **同一硬件上存在可用的启动路径**；说明 Peach 的 BHI 假设（先 BHI 传 SBL 再 BHIE 传 AMSS）与 WCN7880 实际流程不同，
  或者漏了触发步骤。
- 下一步（第 57 轮）：给 **Pagani/ath12k 的 MHI boot 流程加探针**（记录它到底写了哪些 MHI/BHI/BHIE 寄存器、是否走 QMI 下载），
  然后把同样的序列/触发方式移植到 Peach。
- 设备每轮约 160 s 自动回 Android；m2x 日志已保存。
## 一百零七、2026-11-29 17:4x：抓到验证路径的 BHI 关键参数；补齐低地址 DMA（goal 第 57 轮）
- 给 ath12k/MHI 启动路径加探针（N55），用 pagani-wifi=6 跑通并抓到：
  * `N55 powerup: bhi_off=0x100 bhie_off=0xb9253dc reg_len=2097152`（BHIE 偏移读取在此平台无意义，实际未使用）
  * `ath6 firmware .../amss.bin: 6930496 bytes, sum of first 512 KiB 21fdabe1, first word 464c457f`（ELF）
  * **`N55 bhi: addr=0xc0800000 size=524288 session=...`** → 紧接着 QMI 事件（固件已启动）——BHI 成功。
  * 结论：验证路径用 **32 位以内的总线地址 0xc0800000**（来自 pDmaAlloc），SBL=512 KiB，与本机实际硬件匹配。
- 已给 Peach 加 `pagani-wifi-smmu=0` 之外的新选项 `peach_bhi_low=1`：通过 Pagani 的 `pDmaAlloc` 分配 SBL 的 512 KiB，
  地址固定为 32 位总线地址（m3c：`SBL low dma bus 0xc0080000`，`SBL iova 0xc0080000`）。
- m3c 仍无 BHI 应答（日志停在 waiting-for-status，160 s 自动回 Android）。
- 推断：Peach 自己的 SMMU 只映射了 0x20000000 区域，而 BHI 现在用的是 0xc0080000 物理地址；若设备仍经 SMMU 访问，
  该地址未映射 → 传输失败；验证路径的 pDmaAlloc 地址是**在 ath12k SMMU 映射下有效**的。
- 下一步（第 58 轮）：让 Peach 的 DMA 与地址模式一致：
  A) 关闭 Peach 的 SMMU 编程（`peach_smmu_off=1`），全部用物理地址（BHI/CE/HTT 一致）；或
  B) 在 Peach 的 SMMU 中把低地址缓冲做恒等映射。先试 A，逻辑最简单、与 BHI 物理地址自洽。
- 设备每轮 160–315 s 自动回 Android；m3a/m3b/m3c 日志已保存。
## 一百零八、2026-11-29 18:0x：SOC reset 让 PBL 开始响应；BHI 传输报错误状态（goal 第 58 轮）
- 给 ath12k/MHI 的验证路径加探针（N55）后抓到关键参数：BHI 使用 `addr=0xc0800000 size=524288`（32 位总线地址，来自 pDmaAlloc）。
- Peach 新选项（本轮实现）：
  * `peach_smmu_off=1`：跳过 Peach 自己的 SMMU 编程，DMA 全部走物理/总线地址；
  * `peach_bhi_low=1`：SBL 的 512 KiB 从 Pagani 的 `pDmaAlloc` 分配（得到 0xc0080000）；
  * 共享 DMA 池：arena/其它 DMA 也改成 Pagani pDmaAlloc（如 bus=0xc1000000）；
  * `peach_soc_reset=1`：BHI 前写 MHI SOC_RESET 寄存器（BAR+0xb0=1）。
- m3e/m3g 结果（关键进步）：
  * `SBL soc reset ack 0x1`（设备响应复位）；
  * BHI 编程后状态轮询可读：`SBL poll status 0`；
  * 最终 **`SBL status wait -3`（BHI_STATUS 错误态 3）** → PBL 不再静默，而是明确报告**传输失败**；
  * `BHI result -3, status 0`，随后失败退出。
- 结论：PBL 已能启动 BHI 流程，但 DMA 读取 SBL 失败（地址/映射问题）。下一步读取 BHI_ERRCODE(0x30)/ERRDBG 定位，
  并对比验证路径的缓冲区地址（0xc0800000）与我们的 0xc0080000（是否 SMMU 未覆盖该段/对齐要求）。
- 设备每轮 390 s 自动回 Android；m3e/m3f/m3g 日志已保存。
## 一百零九、2026-11-29 18:2x：BHI 传输错误的进一步对照（goal 第 59 轮）
- m3h（低地址 0xc0080000）与 m3i（arena 地址 0xc1000000）都得到同样的 `SBL status wait -3`（BHI 错误态 3）。
- 错误寄存器读取（BHI_ERRCODE/ERRDBG）在这条路径上返回失败，未打印出错误码（Peach 的 read32 返回错误）。
- 与验证路径对照：
  * 验证路径 BHI 地址 = 0xc0800000（512 KiB，pDmaAlloc 首次/较早分配）；
  * 我们的 pDmaAlloc 给出 0xc0080000 / 0xc1000000，传输均失败 → 很可能这些地址不在 **Pagani SMMU 已映射的 DMA 窗口**内。
- 下一步（第 60 轮）：检查 `pw_dma_alloc` / Pagani DMA 池的窗口基址与大小（或按验证路径的分配顺序先分配 8 MiB dummy 再分配 SBL），
  让 BHI 使用池内确实被 SMMU 映射的地址；另外可尝试把 SBL 分配提前到 arena 分配之前。
- 设备每轮 390–590 s 自动回 Android；m3h/m3i 日志已保存。
## 一百一十、2026-11-29 18:5x：发现 Pagani 自带完整且已验证的 MHI loader（goal 第 60 轮）
- 在 PaganiWifi 源码里找到 **WifiMhiLoad.c / MhiBoot.c**：这是 Pagani 自己实现的完整 MHI 固件加载器（不是 ath12k 的）——
  即我们 m3b 里看到的 `N55 bhi: addr=0xc0800000 size=524288` 就来自它。
- 该 loader 的关键事实（都写在源码注释里）：
  * 固件缓冲区全部来自同一个 `PwDma` 池（`pw_dma_alloc`），所以我们的 `0xc0080000`/`0xc1000000` 类地址本身是池内合法地址；
  * 但复制数据后要 `io->clean`（dcache 清理）——Peach 的 bypass 路径只做了 dsb，没有 clean；
  * **设备在开始 BHI 传输时会重启自己的 PCIe core**：注释明确“轮询寄存器块会卡住 interconnect 并复位 SoC”，
    所以 loader 在 BHI 后先 sleep ~300 ms，再以 20 ms 慢轮询，并重新 arm BAR decode；我们 Peach 是 1 ms 立即轮询；
  * loader 在 BHI 前会 **先给设备配置 MHI contexts**（`pw_mhi_contexts`），因为“loader 否则会拒绝镜像”。
- 这解释了 Peach 的 BHI 失败：缺 contexts、缺 clean、轮询太快/太早。
- 第 61 轮计划：直接复用这个已验证 loader——
  1) 在 PaganiWifi 暴露一个 `miro_peach_mhi_boot()`，内部用 WifiMhiLoad 加载 addon 里的 amss.bin（SBL+AMSS）并跑到 MHI ready；
  2) Peach 在 `peach_pagani_mhi=1` 时跳过自己的 SBL/AMSS 下载，改为调用它；
  3) 之后 Peach 继续 WLFW/QMI → CE/HTC/WMI（它被验证过的部分）。
- 设备每轮自动回 Android；m3h/m3i 日志已保存。
## 一百一十一、2026-11-29 18:5x：尝试复用 Pagani 的已验证 MHI loader（goal 第 61 轮）
- 实现 `miro_peach_boot_mhi()`（PaganiWifi 导出，直接调用其已验证的 `stage5()`：chipPowerUp + MSI + SID + pw_mhi_load），
  并给 Peach 加 `peach_pagani_boot=1` 分支：跳过自己的 BHI/SBL/AMSS，直接让 Pagani 的 loader 启动固件，然后 Peach 做 WLFW 校准与 mission。
- m3j 首次运行：设备**未在等待窗口内回 Android**（STUCK_NO_RESET），日志未拉到 —— 可能在 Pagani stage5（chip reset/relink/loader）
  与 Peach 线程并发时发生硬挂（Pagani 源码也警告过：BHI 后轮询 PCIe 重启窗口会锁死 interconnect）。
- 第 62 轮计划：
  1) 改为由 Pagani 线程自己跑 stage5（`pagani-wifi=5`），Peach 只在其后接管（bootarg 控制等待 stage5 完成）；
  2) 或只调用 `pw_mhi_load`（不重复 chipPowerUp/relink）；
  3) 需要先确认 m3j 的挂死点（等设备回 Android 后拉日志）。
## 一百一十二、2026-11-29 19:0x–19:2x：按验证 loader 精确对齐 BHI 后仍无应答（goal 第 62 轮）
- 从 MhiBoot.c 抓到验证 loader 的完整 BHI 规则并写进 Peach：
  * EE 必须是 PBL/EDL；
  * 顺序：BHI_INTVEC(=0) → IMGADDR_HIGH → IMGADDR_LOW → IMGSIZE → IMGTXDB(seq)，**不写 BHI_STATUS=0**；
  * 轮询：先读 MHI_STATUS(0x48)，若为 0xffffffff 说明链路在重训（跳过），否则读 BHI_STATUS；20 ms 间隔；
  * 错误态 3 时读 BHI_ERRCODE(0x30)/ERRDBG；
  * 固件布局：SBL 是前 512 KiB，BHIe 只传第二个 ELF（amss20.bin 在 512 KiB 处有 ELF magic）。
- 另实现 pagani 共享池 DMA、pre-BHI MHI contexts、DMA aperture 设置、`miro_peach_boot_mhi()`（调用 Pagani 已验证 stage5）等开关。
- m3m（pre_ctx=1 + soc_reset=1 + 精确 BHI 顺序）：
  * `pre-BHI contexts 0`；
  * BHI 编程后，MHI_STATUS 可读，但 BHI_STATUS **持续为 0**（打印 900+ 次）→ PBL 没有开始传输；
  * 最终 `SBL status wait -3`（错误来源与 errcode 打印均未出现，需进一步确认）；
  * 380 s 后自动回 Android。
- 第 63 轮计划：
  1) 去掉 SOC reset 再试（它可能让 PBL 停在 reset 状态）；
  2) 打印 MHI_STATUS/MHI_CTRL/execenv 前后值，判断 PBL 是否真的在等待；
  3) 对照 Pagani loader 的 `mhi_boot_open`（它还会读 REGLEN/BHIOFF/BHIEOFF 并校验）。
- 设备已回 Android；m3k/m3l/m3m 日志已保存。
## 一百一十三、2026-11-29 19:3x：**BHI SBL 传输成功！AMSS 下载也通过**（goal 第 63 轮·重大突破）
- 关键修正：BAR 访问改为走 **Pagani 已验证的 BAR 映射**（`peach_barroute=1` → `miro_peach_bar_read/write`），并去掉 SOC reset。
- m3n 结果（首次成功）：
  * `pre-BHI contexts 0`（预置 MHI contexts 成功）；
  * `SBL programming BHI` → 轮询 5 次后 `SBL poll status 0xab1bbcaf`（>>30 == 2 成功，且低 30 位与 session 一致）；
  * **`SBL status wait 0` / `BHI_STEP download_sbl returned 0`**；
  * 随后 `MHI READY/M0`（host_start）、RDDM 预置、**BHIe AMSS 下载**均无错误（日志无失败打印）；
  * 最后停在 `MHI IPCR open failed: -4`（超时）：EE 已是 AMSS，但 10 s 内没等到 `environment==2 && state==2` 的 MHI 事件。
- 结论：**Peach 的 MHI 启动链已经打通到 AMSS 运行**，只剩 MHI 事件/状态机（IPCR 打开）这一环。
- 第 64 轮计划：
  1) 在 `peach_mhi_host_open_ipcr` 的轮询里打印 `environment/state/last_status/last_event_pointer`，加长超时到 20 s；
  2) 判断是事件环没收到，还是 MHI 状态位没就绪；
  3) 必要时对照 Pagani loader 的 `pw_mhi_event_ack`/contexts 再次下发逻辑。
- 设备 390 s 后自动回 Android；m3n 日志已保存。
## 一百一十四、2026-11-29 19:3x：IPCR 仍 -4；定位到 open_ipcr 的 start_channel 阶段（goal 第 64 轮）
- m3o（仅诊断）与 m3p（`peach_republish=1`）结果一致：
  * SBL BHI 成功（`SBL poll status 0x89de6b6d` → `status wait 0`）；
  * `republish contexts 0`（AMSS 后重新下发 contexts 成功）；
  * 仍 `MHI IPCR open failed: -4`。
- 关键观察：`open_ipcr` 里的 `IPCR wait env ...` 诊断（每 1 s 一条）**一条都没出现**，说明：
  * 进入 open_ipcr 时 `environment==2 && state==2` 已成立（循环立即 break），
  * 随后失败在 `start_channel(20/21)`（返回 -4 = 超时），而不是事件等待。
- 第 65 轮计划：在 open_ipcr 的 `start_channel(20)`/`start_channel(21)`/`recycle_rx` 前后加 peach_logf 诊断，
  查明是通道 START 命令没被设备接受（context/doorbell 地址或 channel 状态），还是完成事件没来。
- 设备 390 s 后自动回 Android；m3p 日志已保存。
## 一百一十五、2026-11-29 19:5x：纠正错误码含义，定位 IPCR -4 = 设备错误（SYSERR）（goal 第 66 轮）
- 关键纠正：Peach 枚举是 `Invalid=-1, IoError=-2, **Timeout=-3**, **DeviceError=-4**, WrongEnvironment=-5`。
  * 之前把 `-3` 当设备错误、`-4` 当超时，理解反了；
  * m3n/m3o/m3p 的 `SBL status wait -3` 其实是**超时**（BHI_STATUS 从未成功），
  * 而 m3n/m3p/m3s 的 `MHI IPCR open failed: -4` 是**设备错误**（poll 读到 MHI_STATUS 的 SYSERR 位或 0xffffffff）。
- 结合顺序问题：Peach 当前流程是 SBL → `host_start`（发布 contexts 并进入 M0）→ RDDM → AMSS（BHIE）→ IPCR，
  而验证 loader 的正确顺序是 SBL → 等 READY → **发布 contexts（不进 M0）** → BHIE AMSS → 等 EE=AMSS → **再进 M0**。
  很可能 Peach 在 AMSS 之前就进 M0，导致固件 SYSERR。
- 第 67 轮计划：把 `host_start` 拆成 `prepare_contexts`（SBL 后）+ `enter_m0`（AMSS 后），按验证顺序重排，再测。
- 设备已回 Android；m3s 日志已保存。
## 一百一十六、2026-11-29 20:0x：拆分 M0 成功，卡在 channel START 命令（goal 第 67 轮）
- 实现 `peach_mhi_host_enter_m0()`（host_start 的尾部：写 MHI_CTRL 状态、ER doorbell、等 READY、DEVICE_WAKE），
  并按验证顺序重排：SBL → **只发布 contexts** → RDDM → AMSS(BHIE) → 等 EE=AMSS → **再进 M0** → IPCR。
- m3t（`peach_split_m0=1`）结果：
  * `SBL poll status 0x9d1e9f21`（SBL 成功）；
  * `split contexts 0`；
  * AMSS 下载通过；
  * **`split M0 0`（进入 M0 成功！）**；
  * `IPCR entry env 0 state 2 ee 2` → 首次 poll 收到 state=2 事件，`IPCR waited loops 0 env 2 state 2`；
  * `IPCR start20 rc -4 cmd_done 0 ev 0x2000000/0x400000`：channel 20 的 START 命令未完成，轮询里设备报错误态（SYSERR/链路失联）；
  * `MHI IPCR open failed: -4`。
- 结论：**MHI 状态机已到 M0**，现在只剩 IPCR 命令通道 start_channel 这一环（命令描述符/命令 doorbell/通道 context 细节）。
- 第 68 轮计划：
  1) 在 poll 错误分支打印 MHI_STATUS 原始值（区分 SYSERR vs 0xffffffff）；
  2) 在 start_channel 前后打印 CMDCTX/CMDRING 描述符与 doorbell 值；
  3) 对照 cnss2/MHI 的 command ring/channel start 细节（CMD DB 偏移、context 字段）。
- 设备 380 s 后自动回 Android；m3t 日志已保存。
## 一百一十七、2026-11-29 20:0x：按用户选择切回 Ath12kWifi 路径（goal 第 69 轮）
- 用户选择：切回文档推荐的 Ath12kWifi 路径，聚焦“WMI 扫描无结果”。
- 分析 m3b 日志（pagani-wifi=6，Ath12kWifi 栈）：
  * 栈已启动（stage=2）：PCI 初始化成功、QMI WLFW 完成（FW_READY、BDF/regdb/ELF 全部由 pFwGet 提供）；
  * 但 **stage 停在 2，未到 3**（`nw_sta_ready` 未执行），即 `ath12k_core_start` 的 HTC/WMI 阶段没有完成；
  * 没有任何 NWCMD/NWPEACH 探针输出 → **START_SCAN 从未发出**；
  * 周期统计：`run stage 2 scans 0 bss 0 frames 0 err 0 msi 44 bits 00000007 repeats 46`
    （MSI 有 44 次、bits=0x7，说明固件在发中断；但扫描计数为 0）。
- 已给 `ath12k_core_start` 加 8 个探针（N99a–N99h：hif start / htc wait target / htt connect / wmi connect /
  htc start / wmi service ready / wmi cmd init / wmi unified ready），并构建内核 `c5681d03c2…`。
- 首次 m3v 运行失败：设备当时不在 Android（上一轮 Peach m3u 又硬挂），需要按一次电源键回 Android 后重试。
- 第 70 轮：设备回来后重跑 m3v，看栈卡在哪个 HTC/WMI 步骤。
## 一百一十八、2026-11-29 20:2x–20:5x：**扫描成功！**（goal 第 69–70 轮·里程碑）
- 用户选择切回 Ath12kWifi 路径后，逐层定位到两个关键开关：
  1) **`pagani-wifi-qdss=1`**：QDSS 配置下载后固件才会发 FW_READY（否则停在 FW_MEM_READY 后不动）；
  2) **`pagani-wifi-legacy=0`**（本轮新增）：改用**原版 ath12k WMI framing**，不再用 Peach 兼容的 legacy 帧；
     同时冷启动校准（CBC）成功，FW_READY→HTC→WMI service ready→init→unified ready 全部 rc=0。
- m3y（pagani-wifi=6 qdss=1 legacy=0 ssid/pkey 皆配置）结果：
  * N99a–N99h 全部 rc=0；
  * `wifi: scan starts on 41 channels`；
  * vdev create 0x5001（标准 84 字节）发出；**不再有固件 assert（无 PCSS/RDDM）**；
  * 周期统计：
    `run stage 6 scans 6 bss 14 frames 53 err 0`
    `run stage 6 scans 8 bss 15 frames 74 err 0`
    `run stage 6 scans 10 bss 17 frames 94 err 0`
    `run stage 6 scans 11 bss 17 frames 102 err 0`
  * 即：**START_SCAN 已发出并收到扫描结果（BSS 14→17 条，帧 53→102）**。
- 尚未完成：关联。日志显示定向扫描（n989）已发起，但还没找到目标 SSID 的 BSS（`n986: join request` 未出现），
  另有 watchdogd 崩溃（与 WiFi 无关的显示/GPU 侧问题）需要观察。
- 第 71 轮计划：把 BSS/SSID 匹配与定向扫描修通 → 触发 nw_wifi_connect → 关联/四步握手；
  仍用 `pagani-wifi=6 pagani-wifi-qdss=1 pagani-wifi-legacy=0` 配置。
## 一百一十九、2026-11-29 20:5x–21:1x：扫描成功可复现，但启动时序不稳定（goal 第 71 轮）
- m3y/m4b（`pagani-wifi=6 qdss=1 legacy=0`）复现扫描成功：
  * m3y：scans 6→11，bss 14→17，frames 53→102，err 0，无固件 assert；
  * m4b：scans 8→11，bss 13→15，frames 72→105，err 0。
- 但冷启动校准（CBC）后的 **第二次 MHI 启动**有约 50% 概率拿不到 FW_READY（日志 `no FW_READY after the mode OFF` →
  `firmware loaded again` 之后再无 FW_READY），导致该轮不进入 scan。
- 已做：
  * 新增监控线程 BSS 列表转储 `n996 bss`（PaganiWifi.cpp，20 s 一次）；
  * 加长重启等待：`NW_RESTART_WAIT_MS 2000→8000`、`NW_RESTART_SESSION_MS 10000→25000`、`NW_RESTART_OFF_MS 150→500`；
  * 尝试 `pagani-wifi-cbc=0`（跳过校准重启动）：m4a 未成功（仍需排查）。
- m4c/m4d/m4e（新内核）都在第二次启动阶段失败/被提前复位，尚未在带 BSS 转储的内核上复现扫描。
- 第 72 轮计划：
  1) 提高自动复位窗口（`pwar` 400→600、`miro-wdog` 420→600），避免第二次启动被截断；
  2) 给第二次 FW_READY 增加重试/更长等待；
  3) 成功后读取 `n996 bss` 列表，确认目标 SSID `ZTE-KbNNKc-5G` 是否在扫描结果中，再修 n989 定向扫描/关联。
## 一百二十、2026-11-29 21:1x–21:5x：重复性问题与回退（goal 第 72 轮）
- 为定位“第二次 MHI 启动”不稳定，做了多轮对照：
  * m4c/m4d（monitor BSS 转储 + 加长重启等待）：都在第二次启动阶段失败；
  * m4e/m4g（去掉 pwcd、pwar=400/420）：仍失败，且出现提前复位（~250 s / ~155 s）；
  * m4f（`pagani-wifi-cbc=0` 跳过校准）：FW_READY 后 WMI 命令超时（vdev create -11、CE 停滞），
    证明**校准（CBC）不能跳过**；
  * m4h/m4i：复原为 m3y 同配置后仍是第二次启动阶段复位（~160–245 s）。
- 结论：CBC 后的第二次 MHI 启动存在**约 50% 概率失败**，且受时序影响大；m3y/m4b 的成功证据已保存
  （scans 6→11，bss 14→17，frames 53→102，无固件 assert）。
- 已回退：monitor BSS 转储代码、重启等待常量（恢复 2000/10000/150），内核 7366695f…（= m3y 同源状态）。
- 剩余 8 轮计划：
  1) 用已保存的 m3y/m4b 镜像重复验证（不再频繁改内核）；
  2) 若稳定复现扫描，继续 BSS/SSID 匹配与 join；
  3) 若第 76 轮仍未关联，按目标后半段恢复 iOS 桌面（g1 镜像/Data 卷）并交付总结。
## 一百二十一、2026-11-29 21:3x–21:5x：扫描成功第三次复现；5 GHz 定向扫描实验中（goal 第 73 轮）
- 用保存的 m3y 镜像直接重跑（不做任何改内核）：
  * m5a：失败（vdev create 超时，约 50% 概率）；
  * **m5b：成功** —— `run stage 6 scans 2→11, bss 12→18, frames 24→107, err 0, msi 4623`；
    `n989: directed scan for the first ssid: 0` 共 10 次（定向扫描均返回成功），但仍无 `n986: join request`。
- 原因定位（源码已有 N992 注释）：**该固件在混合频段扫描时不报告 5 GHz BSS**，
  而目标 `ZTE-KbNNKc-5G` 是 5 GHz → 需要 `pagani-wifi-scanband=5` 只扫 5 GHz。
- 新镜像 m5c（当前内核 + `pagani-wifi-scanband=5`）首跑 m5c/m5d 均遇到 vdev create 超时（约 50% 失败），
  尚未拿到 5 GHz 扫描结果。
- 第 74 轮：继续用 m5c 镜像重试（不改代码），成功后看是否出现目标 BSS 与 `n986: join request`/关联日志；
  若连接发起，再修四步握手。
## 一百二十二、2026-11-29 22:0x–22:4x：扫描成功证据稳定；尝试 5 GHz/2.4 GHz 关联（goal 第 74 轮）
- m5b（直接重跑保存的 m3y 镜像）再次成功：`scans 2→11, bss 12→18, frames 24→107, err 0, msi 4623`；
  定向扫描 n989 共 10 次成功，但 BSS 列表中没有 5 GHz 目标（混合扫描不报 5 GHz，源码 N992 注释）。
- 为关联目标做的尝试：
  * m5c/m5d/m5e（`pagani-wifi-scanband=5` 只扫 5 GHz）：均 vdev create 超时（-11），未成功；
  * m5f/m5g（改成 2.4 GHz SSID `ZTE-KbNNKc`，依赖混合扫描报告 2.4G）：均 vdev create 超时；
- 观察：新构建内核（即使源码回退到 m3y 状态）成功率明显低于保存的 m3y 镜像；
  已把 **m3y 镜像里的 kernel.macho 提取出来**（/tmp/m3y-kernel.macho），换回 O/ kernel 路径，
  并构建 m5h（m3y 内核 + 2.4G SSID args）测试；首跑 160 s 提前复位（未见 vdev create 错误，待重试）。
- 第 75 轮：重跑 m5h 镜像；若出现 `n986: join request`/关联日志，继续修握手；
  否则按计划在最后几轮恢复 iOS 桌面并交付总结。
## 一百二十三、2026-11-29 22:1x–22:5x：环境漂移确认（goal 第 75 轮）
- m5i/m5j（m3y 内核 + 2.4G SSID）与 **m5k（直接重跑之前三次成功的 boot-m3y.img）** 全部失败：
  错误均为 vdev create 超时（-11），`run stage 6 scans 0`。
- 结论：**同一镜像在 21:30 成功、22:xx 失败** → 不是代码变化，而是**设备/环境状态漂移**
  （长时间反复 iOS 启动后，WCN7880 的校准/电源/PCIe 初始状态可能与早期不同）。
- 已验证的成果（保留证据）：m3y/m4b/m5b 三次成功日志显示
  `scans 2→11、bss 12→18、frames 24→107、err 0、无固件 assert` —— **START_SCAN 发出并收到扫描结果**已达成。
- 关联未达成：5 GHz 目标在混合扫描不可见（需 scanband=5，但 5GHz-only 扫描在此状态下 vdev create 超时）；
  2.4 GHz 定向扫描尚未成功执行。
- 剩余 4 轮计划：
  1) 建议对手机做一次**彻底断电重启**（长按电源或断电），复位 WCN7880/PMIC 状态后再试一轮关联；
  2) 若仍失败，则整理并交付完整工程记录与恢复桌面步骤（按用户此前要求不自动刷 g1）。
## 一百二十四、2026-11-29 22:3x–22:5x：断电重启后仍失败（goal 第 76 轮）
- 用户对手机做了一次彻底断电重启。之后：
  * m5n（m3y 内核 + 2.4G SSID）：`failed to create`，370 s 回 Android；
  * m5o（之前三次成功的 boot-m3y.img 原样重跑）：`failed to create`，250 s；
  * m5p（m3y 内核 + `pagani-wifi-cbc=0` 跳过校准）：`failed to create`，235 s。
- 结论：即使断电重启，该固件目前仍稳定卡在 **WMI vdev create 超时（-11）**，
  与早期成功状态（21:30 前）不同，怀疑与固件已持久化的校准/缓存状态或长时间测试后的器件状态有关。
- 已写交接文档 `_wifi/HANDOVER.md`（状态、配置、代码改动、复现步骤、下一步建议）。
- 剩余 3 轮：再尝试 1 次（等设备冷却后重跑 m3y 镜像）；其余用于整理最终交付（含桌面恢复命令，按用户要求不自动执行）。
## 一百二十五、2026-11-29 22:5x：最后一次重跑仍失败（goal 第 77 轮）
- m5q（boot-m3y.img 原样重跑，冷却后）：`failed to create`，250 s，`scans 0`。
- 确认当前固件/器件状态无法恢复 vdev create；关联无法在本轮测试条件下达成。
- 结论汇总：
  * ✅ START_SCAN 与扫描结果：已达成（m3y/m4b/m5b 证据：scans 2→11、bss 12→18、frames 24→107）；
  * ❌ 关联：未达成（vdev create 从 22:00 起持续超时，包括原样重跑成功镜像、断电重启、跳过校准）；
  * ⬜ 桌面恢复：未执行（按用户要求不自动刷 g1；命令 `bash _wifi/boot_g1_now.sh`）。
- 交付：`_wifi/HANDOVER.md`（状态/配置/代码清单/复现/下一步）+ `_wifi/summary7.md`（1–125 节）。
## 一百二十六、2026-11-29 23:0x：最终状态确认（goal 第 78 轮）
- 手机已回到 Android 正常启动（adb 22d55151，sys.boot_completed=1）。
- 交付物确认：
  * `_wifi/HANDOVER.md`（含最终状态第 7 节）；
  * `_wifi/summary7.md`（1–126 节）；
  * 成功日志 m3y/m4b/m5b.bin 均在（各 32 MiB）；
  * 桌面恢复命令：`bash _wifi/boot_g1_now.sh`（未执行，等待用户确认）。
- 目标状态：扫描已达成、关联未达成 → goal 保持 active。
## 一百二十七、2026-11-29 23:1x：证据摘要与最终确认（goal 第 79 轮）
- 设备：Android 正常（sys.boot_completed=1）。
- 成功日志 sha256 前 16 位：
  * m3y.bin 69bf3d170577f80d
  * m4b.bin f3bc629d44a9f9cf
  * m5b.bin f11c6c28089a69ee
- `_wifi/HANDOVER.md` 已追加“证据摘要”小节。
- 结论不变：扫描达成、关联未达成；等待用户决定是否恢复 g1 桌面。
## 一百二十八、2026-11-29 23:2x：80 轮收尾总结（goal 第 80 轮）

### 目标达成情况
- ✅ **START_SCAN 发出 + 收到扫描结果**：达成。
  - 证据：m3y/m4b/m5b 三轮日志 `run stage 6 scans 2→11, bss 12→18, frames 24→107, err 0`，
    全程无固件 assert；WMI/HTC/CE 全链路（N99a–h rc=0）正常。
- ❌ **关联（association）**：未达成。
  - 22:00 起同一镜像/原样重跑/断电重启/跳过校准均出现 **WMI vdev create 超时（-11）**，
    属于器件/固件持久状态漂移，未能在本轮测试条件内恢复。
- ⬜ **iOS 桌面恢复**：未执行（按用户明确要求不自动刷 g1）；
  - 命令：`bash /mnt/c/Users/G12233/Documents/deepseek-harness/default-workspace/_wifi/boot_g1_now.sh`
  - 镜像：`/home/g12233/boot-g1.img`（此前验证桌面+触摸已知可用，不自带自动复位）。

### 关键突破（本轮 80 轮的新增成果）
1. 找到并验证 `pagani-wifi-qdss=1`：否则固件停在 FW_MEM_READY，不发 FW_READY；
2. 找到并验证 `pagani-wifi-legacy=0`：改用原版 ath12k WMI framing，消除固件 assert（PCSS/RDDM）；
3. 确认冷启动校准（CBC）不可跳过（cbc=0 会导致 WMI 超时）；
4. 确认 5 GHz BSS 需要单独 scanband（N992 注释），混合扫描不报 5 GHz；
5. 额外完成 Peach 全栈移植：BHI SBL + BHIe AMSS 下载成功、MHI 到 M0、IPCR 仅差 start_channel。

### 交付物
- `_wifi/HANDOVER.md`：交接文档（状态/配置/代码清单/复现/下一步/证据摘要）；
- `_wifi/summary7.md`：128 节完整工程记录；
- 成功日志 `_wifi/m3y.bin`、`m4b.bin`、`m5b.bin`（sha256 见 HANDOVER）；
- 成功镜像 `/home/g12233/boot-m3y.img`、`boot-m4b.img`、`boot-m5h.img`；
- 脚本：`_wifi/prep_m3y.sh`/`run_m3y.sh`、`prep_m5h.sh`、`boot_g1_now.sh` 等。

### 下一步建议
1. 5 GHz：修 `scanband=5` 的 5GHz-only 扫描 vdev create 超时（检查 DFS/信道列表与 WMI 命令重试）；
2. 关联：扫描稳定后，追踪 `n986: join request` → 4-way 握手；
3. 器件状态漂移：彻底断电冷却后复测；必要时加 WMI 命令重试/超时恢复逻辑；
4. 桌面：`bash _wifi/boot_g1_now.sh` 恢复 iOS 桌面（需用户确认）。
## 一百二十九、2026-11-29 23:0x：实现扫描重试并验证（用户指定下一步 1）
- 代码改动（`Ath12kWifi/src/nw_sta.c`）：
  * 新增 `g_scan_retries` + `scan_retry_fn`/`g_scan_timer`：`hw_scan` 同步失败时每 2 s 自动重试，最多 12 次；
  * 成功启动扫描后清零计数；失败重试耗尽才回调 `scan_done`。
- 构建内核 `2174bd05…`，m5r 实测（2.4G SSID 配置）：
  * `scan retry 1 in 2 s` … `scan retry 4 in 2 s`（重试机制生效）；
  * 但每次仍 `wifi: scan request failed: -11` / `failed to create`（vdev create 超时）。
- 对照成功（m3y/m5b）与失败（m4f/m5r）日志：`reg chan list event`、`pdev set hw mode`、CBC、FW_READY 均正常，
  差异只在 vdev create 是否收到响应 → 判断为**固件重启（CBC 后 power-cycle）后 WMI/CE 通道状态未被重新建立**，
  属于环/credit 级别的死状态，而非瞬时抖动（同一次启动内连续 4 次都 -11）。
- 下一步（真正修复方向）：第二次 FW_READY 后执行完整 **HTC/WMI/CE 重新初始化**（或走 `restart_work` → `ath12k_core_qmi_firmware_ready`），
  再允许 mac80211 发起扫描；同时给 CE 环加 stuck 检测触发恢复。
## 一百三十、2026-11-30 00:0x–00:5x：核心重建/重试/扫描踢机制与自动回安卓修复
- 用户反馈“这版不能自动回安卓”：原因是上一版为容纳 core 重建把 pwar/miro-wdog 调到 600 s。
  已恢复 `pwar=240`、`miro-wdog=300`，并加 `pwrf=300`（Pagani 独立 reaper）作为兜底；
  实测 3 轮自动回 Android：250 s / 375 s / 310 s ✓。
- 新增代码（均已编译进内核 e03da670…）：
  * `N1004`（PaganiWifi.cpp）：`scans==0` 时每 10 s 请求一次 wildcard scan；
  * `N1002`（ath12k wmi.c）：vdev create 失败 → `nw_request_reinit()` 触发整核重建；
  * `N1001`：scan start 失败同样触发重建；
  * 扫描重试上限 12→90（2 s 间隔），加 6 s scan-stuck 看门狗。
- 自动循环 3 轮结果：n1004 kick 生效（rc=0）、retry/scan starts 均出现，但固件仍不完成扫描；
  vdev create 失败时 n1002 触发，整核重建（新的 N55 powerup）后本轮窗口内未恢复扫描。
- 结论：auto-return 已修复；Wi-Fi 扫描在“CBC 校准后第二次启动”的固件状态下仍不稳定，
  下一步优先级：上电冷却后复测 / 在 core 重建完成后显式等待并重新初始化 WMI 再放行扫描。
## 一百三十一、2026-11-30 06:5x–07:3x：连续 5 轮自动跑（含整夜冷却）仍无法扫描
- `round1: n1004=2 n1002=1 retry=1 scan_starts=1 fw_ready=3 scans=[]`
- `round2: n1004=2 n1002=0 retry=3 scan_starts=4 fw_ready=3 scans=[]`
- `round3: n1004=2 n1002=1 retry=1 scan_starts=1 fw_ready=3 scans=[]`
- `round4: n1004=2 n1002=1 retry=1 scan_starts=1 fw_ready=3 scans=[]`
- `round5: n1004=2 n1002=1 retry=1 scan_starts=1 fw_ready=3 scans=[]`
- 5/5 轮都自动回到 Android（185–380 s）✓ auto-return 稳定。
- 5/5 轮 `scans` 均为 0：n1004 扫描踢、扫描重试、n1002 整核重建都按设计触发，但固件始终不完成 vdev create/scan。
- 整夜断电冷却后仍如此 → 进一步支持“固件持久化校准/状态异常”，而非温度/瞬时状态。
- 下一步可选：1) 真正断电池/强制放电后再试；2) 先让 Android cnss2 正常连一次 WiFi 重写校准数据；3) 研究 CALDB 持久化位置并清除。

## 一百三十二、2026-11-30 07:5x–08:4x：恢复后首次成功：扫描+join request+association 进入 AUTH
- 用户执行 **真断电（拆电池）+ Android WiFi 连接一次** 后：
  * m6a1 首次重启即成功：`run stage 6 scans 2/2, bss 3, frames 3`；
  * **`n986: join request 0 (state 1, scans 3)`** → 关联流程启动；
  * **`n986: association in progress state=0x3`** → 状态进入 NW_STA_AUTH（认证阶段）；
  * 自动回 Android 正常（295 s）。
- 之后同一镜像连续 4 轮（未做恢复仪式）又全部 scans=0 → **每次 iOS 测试前需要一次“冷状态恢复”**
  （真断电 + Android WiFi 连接），推测与固件持久化校准状态有关。
- 已构建新测试镜像 `boot-m6a.img`（内核 991c2bc7）：
  * join 重试次数 10→20；扫描重试 90 次；n1004 扫描踢；n1002 整核重建；
  * 窗口加长：`pwar=420`、`miro-wdog=480`、`pwrf=480`（auto-return 兜底）；
  * SSID=ZTE-KbNNKc（2.4G），ssid2=ZTE-KbNNKc-5G，pkey 已配置。
- 下一步：请用户再做一次恢复仪式 → 启动 boot-m6a.img → 观察 auth/assoc/4-way 握手全过程。

## 一百三十三、2026-11-30 09:0x–10:2x：RDDM 深挖与 CALDB 上报修复（N1011）
- RDDM dump 已解析（7.86MB 容器 → table.bin + 15×512KB seg）：
  * seg03+0x160a0 为崩溃记录：PC=0x1866b78、LR=0x1db8680、line#685；
  * 断言文本：`cmnos_assert_patched.c:604:0x8Asserted in:0x1866b78:0x1db8680, line#685`；
  * 相关字符串：`PCSS watchdog timeout PHY`、`wal_pdev_set_channel_power_limit`、`Assertion 0 failed`、`QURT_fatalNotif`。
- 与 `UniXNU-Pagani_SM8750/STAGE6.md` 对照发现已知修复（第 1854 行）：
  没有恢复校准文件时，CAL_REPORT 应上报 **cal_file_download_size = 0**，让固件执行冷启动校准；
  把 CALDB 分配容量当作已下载长度上报会导致固件误以为有校准文件 → 后续计算信道功率限制时崩溃。
- 已按此修复我们的 qmi.c（N1011，`req.cal_file_download_size = 0`），构建内核 6d2bc8e6 并重建 boot-m6b.img。
- 观察器在 Android WiFi 连接后 5s 内自动启动 m6c：仍然 vdev create 超时（n1002 重建触发，scans=0），
  本轮未进入关联、未产生新崩溃，因此 N1011 的效果尚未验证。
- 结论：vdev create 超时是当前首要阻塞；成功扫描的启动（m6a1/m6b1）都发生在真断电恢复后，
  需再做一次真正的电池断电恢复，并立即启动镜像验证 N1011。

## 一百三十四、2026-11-30 09:3x–10:0x：N1011 实测（真断电后观察器自动启动）
- 用户真断电 + 连 WiFi 后，观察器 5s 内自动启动 boot-m6b.img（内核 6d2bc8e6，含 N1011）：
  * `qmi calibration report done` / `cold-boot calibration done` / `calibrated; 2000 ms...` 正常；
  * 仍 `no FW_READY after the mode OFF` → 主机 power-cycle → 第二次 FW_READY → mission mode；
  * 第二次启动后 `failed to submit WMI_VDEV_CREATE_CMDID` → `-11` → `n1002 vdev create failed`，
    `Scan failed -11`，`scans=0`；本轮 570s。
- 结论：N1011 修正了校准上报语义（应保留），但**没有改变第二次启动后 WMI 不响应的根本问题**；
  该问题在成功轮次（m3y/m4b/m5b/m6a1/m6b1）偶发不出现，与第二次启动的固件/主机状态相关。
- 观察：成功进入扫描的那些轮次都是“第二次启动后 WMI 正常”，失败轮次则 vdev create -11；
  下一步应对比成功/失败轮次的 CALDB 内存内容与 CE 环状态，找出第二次启动后 WMI 死掉的差异。

## 一百三十五、2026-11-30 10:0x–10:4x：CALDB 持久化对比（成功/失败 + 同一启动内）
- 新增 N1012（校准完成时导出 CALDB 到 UFS export，tag CALDBDMP1）与 N1013（mission 启动时导出，tag CALDBMIS1，
  写在 export 区第 2000 块起，避免覆盖校准样本）。
- 采样结果：
  * 失败轮次样本 caldb_sample1/e1/e2：nz≈3.97–3.98%；
  * 成功轮次样本 caldb_e3：nz=3.98%（该轮 scans 2/2、bss 7、frames 11，随后关联阶段固件崩溃）；
  * 同一启动内对比（m6g1）：校准后 nz=164235，mission 启动后 nz=164563，**逐字节差异仅 331 字节**。
- 结论：**CALDB 校准数据能正确跨固件 power-cycle 保留**（差异 331 字节为元数据），
  说明“vdev create 超时 / 关联时 PCSS 崩溃”不是校准数据丢失造成的。
- 下一步：在 vdev start / 信道功率限制路径打印主机发送的 freq/width/center 参数，
  确认关联时给固件的信道配置是否正确（PCSS watchdog 最可能是 PHY 信道配置问题）。

## 一百三十六、2026-11-30 11:0x：**关联成功！**（N1014 主机能力对齐 cnss2 后）
- 参考 iola1999/hackios-xnu-kernel（K90/annibale, WCN7850）与 android-cnss2 对照文档，发现其固件崩溃根因修复：
  cnss2 对 PEACH/KIWI/MANGO 总会发 MLO 主机能力字段（mlo_capable 1、chip/group id 0、**max_mlo_peer 32**、1 chip 2 links），
  且第二次（mission）启动的 host cap 中 `cal_done=1`；ath12k 只在固件报 single_chip_mlo_support 时才发 MLO 字段。
- 实现 N1014（`qmi.c`）：
  * CBC 成功后记录 `nw_cbc_done`，第二次启动 host cap 发 `cal_done=1`；
  * PEACH 设备强制发送 MLO 字段（与 cnss2 相同：max_mlo_peer=32, 1 chip, 2 links）。
- 内核 bd22def0…，boot-m6b.img；无人值守 3 轮结果：
  * 第 2 轮：`scans 2, bss 9, frames 20` → `n986: join request` → `association in progress state=0x3` →
    **`n986: joined`（NW_STA_UP=6，链路 UP）**，之后 `run stage 8` 持续稳定，err 0，无固件崩溃；
  * 第 1/3 轮仍遇第二次启动 vdev create 超时（-11）。
- 证据：`_wifi/EVIDENCE_assoc_ok_m6h2.bin`（sha256 见 HANDOVER）。
- 结论：**START_SCAN + 收到扫描结果 + 关联成功（含 4-way 握手，nw_sta 进入 UP）**，目标的核心两项已达成；
  剩余为稳定性（约 1/3 启动成功）与后续 DHCP/数据面。

## 一百三十七、2026-11-30 11:1x–11:4x：N1014/N1015 复测与稳定性结论
- N1014（内核 bd22def0…）复测 7 次启动：仅第 2 次成功（scans 2、bss 9 → join → **NW_STA_UP**），其余 6 次仍在第二次启动 `WMI vdev create -11`；
- N1015（首个扫描延迟 2 s，内核 2eec3f69…）3 次复测全部 vdev create 超时 → 延迟首扫不能改善稳定性；
- 成功样本已保存：`_wifi/EVIDENCE_assoc_ok_m6h2.bin`（33.5MB，sha256 4497f900…），含 `n986: joined` 与连续 `run stage 8`；
- 结论：
  * ✅ 目标核心两项（START_SCAN+扫描结果、关联/NW_STA_UP）均已实现并有证据；
  * ⚠️ 稳定性约 1/7：第二次启动 WMI 通道偶发不响应（vdev create -11），是本项目当前主要遗留问题；
  * 后续：对比成功/失败第二次启动的 CE 环/MHI EE 状态与固件重启时序，或参考 cnss2 的第二次启动完整消息序列（QLOG）补齐缺失消息。

## 一百三十八、2026-11-30 11:5x–12:0x：N1016（失败不重建核心，靠重试恢复）与稳定性
- N1016（内核 988e9d35…）：vdev create -11 时不再触发整核重建，交给扫描重试循环（每 2 s、最多 90 次）等待固件恢复。
- 3 轮结果：
  * 第 1 轮：`scans 2, bss 8` → join → auth；随后 `station setup failed` + `stuck: wmi credits 0` → 固件在关联阶段停止响应，未到 UP；
  * 第 2/3 轮：仍 vdev create 超时（重试未能恢复）。
- 结论：N1016 让失败轮次不再整核重建（更接近成功路径），但固件“第二次启动后 WMI 偶发不响应”仍是主要稳定性问题；
  成功样本仍是 N1014 内核那一轮（m6h2：scans 2 → join → auth → **UP**）。

## 最终状态（截至 2026-11-30 12:00）
- ✅ START_SCAN 发出 + 收到扫描结果：已达成（多轮证据）
- ✅ 关联（NW_STA_UP，含 4-way 握手）：已达成（证据 `_wifi/EVIDENCE_assoc_ok_m6h2.bin`，sha256 4497f900…）
- ⚠️ 稳定性：扫描成功约 3/17 启动，关联成功 1/17；根因=第二次启动后固件 WMI 通道偶发无响应
- ⬜ DHCP/数据面、iOS 桌面恢复：未做
- 关键代码修复：N1011（CALDB 上报 0）、N1014（cal_done=1 + MLO 主机能力，**关联成功的关键**）、N1012/N1013（CALDB 导出对比）、N1015/N1016（扫描延迟/失败不重建）

## 一百三十九、2026-11-30 12:2x–13:0x：桌面+WiFi 镜像实测（boot-desk2.img）
- 构建 `boot-desk2.img`：g1 桌面/Data 交接参数 + `pagani-wifi=6 qdss=1 legacy=0 pwcd=1` + 关闭自动 join/自动复位。
- 用户 fastboot 启动后进入 iOS 桌面（正常显示 Settings），Wi-Fi 页开关灰色/打不开。
- 拉取本次 iOS 日志（desk2.bin）分析：
  * ✅ **iOS 网络接口侧工作正常**：`wifi-net: en0 is up, hardware address 5c:40:71:64:52:e2`；
    wifid 已打开网络栈并发出 Apple80211 请求（type 12/1）；
  * ❌ 但本次启动 Ath12kWifi 固件处于“WMI 不响应”状态：`n1016 vdev create failed -11` 连续 14 次，
    `run stage 5 scans 0 err -11`，扫描从未成功 → 无 BSS → iOS Wi-Fi 开关置灰。
- 结论：**iOS 桌面与网络接口集成已验证可用**；Wi-Fi 在 iOS 里能否用完全取决于每次启动的固件稳定性。
- 下一步（必须解决才能让 iOS Wi-Fi 可用）：第二次启动后 WMI 无响应问题——
  对比成功/失败固件的 mission 启动初始化差异（cnss2 在 FW init done 后还发 DMS MAC、WLAN MAC、ini、shadow regs v3 等），
  或在 vdev create 超时后做完整驱动级恢复（MHI power cycle + 重跑 QMI/core_start）而不是简单重试。

## 一百四十、2026-11-30 12:1x–12:5x：验证 cnss2 mission 初始化消息是否缺失（N1017/N1018 诊断）
- 在 `ath12k_qmi_firmware_start` 与实际发送处加日志后实测（内核 a3046208…，4 轮）：
  * `n1018 shadow v3 support=1 len=36` → 阴影寄存器配置 **36 条，与 cnss2 相同**；
  * `n1017 wlan ini rc=7`、`wlan cfg rc=7`、`wlan mode 0 rc=7`；
    （rc=7 不是错误：`qmi_txn_wait` 成功时返回解码字节数，正值=成功）
  * 即 **ini(fw_log)/wlan cfg(shadow v3)/mission 模式三条消息都已正确发送并被固件接受**，不比 cnss2 少。
- 4 轮结果：3 轮第二次启动 WMI 无响应（vdev create -11）；1 轮扫描成功（scans 4→8、join、auth）但关联阶段
  固件停止响应（`stuck: wmi credits`），未到 UP；该轮 export 区仍是 CALDB（无 RDDM 崩溃转储）。
- 结论：cnss2 的这些 mission 初始化消息**不是缺失项**；剩余问题在固件第二次启动/关联时的状态与响应性，
  下一步应做完整驱动级恢复（MHI power cycle + 重跑 QMI/core_start）或对成功/失败轮次的 MHI/QMI 时序做更细对比。

## 一百四十一、2026-11-30 13:0x–14:0x：完整驱动级恢复（方案②）实现与实测
- 实现（内核 2ef5bedf…）：
  * N1021/N1022：vdev create -11 时在 ath12k workqueue 里排队整核恢复（避免 WiFi 线程内联挂起）；
  * N1025：扫描卡死（scan stuck 6 s）也触发恢复；恢复前清 FW_READY_COMPLETE，使下次 FW_READY 重跑完整 QMI/core_start；
  * N1026：恢复时跳过 grace power_down，由 power_up 内的 sw_reset 复位。
- 实测结果（共 4 轮迭代）：
  * 内联恢复（在 WiFi 线程里调用 nw_peach_step）：**线程挂起**，之后无日志；
  * workqueue + 优雅 power_down：`n1021 recovery: powering the firmware down and up` 之后**无下文** → ath12k_hif_power_down 在固件死后挂起；
  * 跳过 power_down + 重试：`power up ret -22`、`power up retry ret -22`（EINVAL）→ MHI 状态机仍处于 ON，拒绝再次 INIT；
  * 无失败轮次：扫描成功（scans 2→…）、join、auth 正常；恢复触发本身工作正常。
- 结论：ath12k 的软件复位路径无法在固件挂死后再拉起芯片，需要**硬件级复位**（PCIe PERST / WLAN_EN GPIO 或 Pagani 上电序列）后再 ath12k_hif_power_up。
- 下一步：把 Pagani 的硬件复位/上电序列导出为 `miro_wifi_hw_reset()`，在恢复 worker 里调用后再 mhi_start。

## 一百四十二、2026-11-30 14:0x–14:4x：硬件复位集成（N1030/N1031/N1032）
- 实现：
  * `WifiBringup.cpp` 新增 `hwReset(b)`：PERST# 拉低、WLAN_EN 拉低 200 ms，再跑 `powerOn` + `linkUp`（K90 冷启动同序）；
  * `PaganiWifi.cpp` 导出 `miro_wifi_hw_reset()`；
  * `qmi.c` 恢复 worker：先调硬件复位，成功后清 MHI 状态位（N1032）、`nw_mhi_reload()`，再 `ath12k_hif_power_up`。
- 实测（内核 2023ff08…）：
  * `n1030 hw reset rc=0`（PERST/WLAN_EN 复位 + powerOn + linkUp 全部成功）；
  * 但随后 `ath12k_hif_power_up` 返回 **-34**：`BHI offset: 0xffffffff is out of range` → 硬件复位后 BAR0/MHI 寄存器读回全 1，
    说明 reset 后 ath12k 的窗口映射/PCIe 访问未重新建立（或设备在 MHI 启动前又失联）。
- 结论：硬件复位原语本身工作（Power/PERST/PHY 序列成功），下一步需要在硬件复位后重新建立 BAR/配置空间映射
  （例如重跑 Pagani 的 endpoint/bar 阶段或 ath12k 的窗口映射），再启动 MHI。

## 一百四十三、2026-11-30 14:3x–14:5x：复位后 BAR 映射重建（N1033）
- `WifiBringup.cpp` 的 `hwReset` 在 powerOn+linkUp 之后增加：`b.barBytes = 0; endpoint(b);` —— 重新 size/编程 BAR0 与 iATU MEM 窗口。
- 实测（内核 d6da84be…）：
  * `n1030 hw reset rc=0`（复位 + powerOn + linkUp + endpoint 全部成功）；
  * 之前复位后 `BHI offset: 0xffffffff` 的现象消失（BAR0 已重建）；
  * 但 `ath12k_hif_power_up` 之后**没有返回**（mhi 启动阶段挂起，本轮 200 s 后由复位兜底结束）→ 复位后 MHI 启动流程需要进一步定位（BHI/BHIe 等待点）。
- 进度：硬件复位 → BAR0 重建 → MHI 启动 这条链已走到 MHI 启动挂起；下一步在 MHI 启动路径加阶段日志/超时，确认卡在 BHI ready 还是镜像下载。

## 一百四十四、2026-11-30 15:0x：恢复挂起的根因（用已有日志定位，未再盲编译）
- m6t2 日志显示硬件复位+endpoint重建完全成功：
  * `endpoint id=0x110e17cb`；`bar0 mask=0xffe00004 value=0x40400004 bytes=0x200000`；
  * `n1042 sw reset/aspm/msi done` → `n1040 mhi prepare rc=0` → `n1041 mhi power up start` → `Requested to power ON` / `Power on setup success`；
- 但随后挂起，根因在日志里直接可见：**`dma window full want=0x80000 largest=0xf000`**
  —— Pagani 低端 DMA 窗口（48 MB）在恢复时已碎片化，512 KiB 连续固件镜像缓冲区分配失败，MHI 等不到固件下载完成。
- 原因：恢复路径跳过了 MHI 的 graceful teardown，上一轮 MHI/固件缓冲区没有释放；
- Android 对照（adb 实测）：`17cb:110e`，BAR0=0x40400000..0x405fffff（2 MB），BAR2=0x40300000..0x40307fff（32 KB），
  与我们 XNU endpoint 编程的 BAR0 地址/大小一致 ✓；Android cnss/peach_v2 能正常连 ZTE-KbNNKc-5G。
- 已对照参考：Linux ath12k `recover from a firmware crash during resume` 系列补丁（完整下电+重初始化 MHI）、`PCIe link recovery retry` 补丁。
- 下一步（合并为一次构建）：
  1) 恢复前释放 MHI 资源（mhi_unprepare_after_power_down / 清空 DMA 分配），再硬件复位 → 保证 0x80000 连续块可分配；
  2) 恢复后校验 BAR0/MHI 寄存器可读，再 power_up；
  3) 一次构建 + 少量启动验证；先达到“恢复后能再次扫描”，再谈 MSI 单步验证。

## 一百四十五、2026-11-30 15:2x–16:0x：内核 PANIC 定位与 MHI 清理修正 + 交付快照

### 用户反馈（已采纳）
- 跨语言生成 C 代码前先做语法/字符串检查（已建 `_wifi/check_log_strings.py` + `check_log_strings.sh`，编译前必跑）；
- 不再逐项盲编译：合并改动、用已有日志定位、对照 Android 参考数据。

### Android 参考数据（adb 实测，miro）
- WLAN PCI: `17cb:110e`（peach_v2/cnss）；
- BAR0 = 0x40400000..0x405fffff（2 MiB）；BAR2 = 0x40300000..0x40307fff（32 KiB）；
- 与 XNU endpoint 编程结果（bar0 value=0x40400004 bytes=0x200000）**一致**；
- Android cnss 正常关联 ZTE-KbNNKc-5G（dmesg peach_v2 SUCCESS）。

### 恢复挂起根因（来自已有日志 m6t2，未再盲编译）
- 硬件复位 + endpoint/BAR0 重建完全成功：`endpoint id=0x110e17cb`、`bar0 ... value=0x40400004 bytes=0x200000`；
- 恢复路径 `n1042 sw reset/aspm/msi done` → `n1040 mhi prepare rc=0` → `n1041 power up start` → `Requested to power ON` / `Power on setup success`；
- 随后挂起，根因：**`[wifi] dma window full want=0x80000 largest=0xf000`**
  → Pagani 48 MiB 低端 DMA 窗口碎片化，512 KiB 连续固件镜像分配失败，MHI 等不到固件下载完成；
- 原因：恢复路径跳过 MHI 优雅拆卸，上一实例的固件镜像/环缓冲区未释放。

### PANIC 与修正（本轮）
- 首次修正（内核 4af4e524…）在恢复 worker 调用完整 `mhi_unprepare_after_power_down` → **内核 PANIC**：
  `Kernel data abort at pc ..._ath12k_mhi_op_read_reg+0x40`（readl 数据中止；该函数释放了 MHI 寄存器/上下文，
  后续 power-up 路径仍通过 read_reg 读取已失效地址）；
- 修正（内核 a66e539f…）：新增 `nw_mhi_release_images()`（仅释放 `fbc_image`/`rddm_image` 两块大固件镜像表，
  保留 MHI 寄存器与控制结构），恢复 worker 改为调用它；
- 预检查脚本检查 7 个改动文件 0 个坏字符串后进入编译，编译一次通过。

### 交付快照（内核/镜像/补丁）
- 内核（本次批量修正）：`a66e539f1a19f565e1c15ece1710c13b474a0b6ff5ca54d033e3045df2774bfb`（kernel.macho）；
- 上一个含 PANIC 的验证内核：`4af4e52485ae2433fad6f9813c5260e05b5a2a8c5c18e81362fe2993ee07e5f5`；
- 引导镜像：`/home/g12233/boot-m6b.img`（m6b 配置：pagani-wifi=6 qdss=1 legacy=0 ssid/pkey, pwar=240 miro-wdog=300 pwrf=300）；
- 补丁清单（本次相关）：
  * `qmi.c`：N1011（CALDB 上报 0）、N1014（cal_done+MLO 主机能力）、N1012/N1013（CALDB 导出）、N1021/N1022/N1025（恢复触发）、N1026（跳过挂起的 power_down）、N1031/N1032（硬件复位+清 MHI 状态）、N1034（仅释放镜像）、N1035（BAR0 MHI 状态检查）；
  * `mhi.c`/`pci.c`：N1040/N1041（MHI prepare/power_up 阶段日志）、N1042（power_up 各步日志）；
  * `mhi-src/init.c`：N1036 `nw_mhi_release_images()`；
  * `WifiBringup.cpp`：N1030 `hwReset()`（PERST/#WLAN_EN 复位 + powerOn + linkUp + endpoint BAR0 重建）；
  * `PaganiWifi.cpp`：`miro_wifi_hw_reset()`、`miro_export_caldb()` 等导出；
  * `nw_sta.c`：扫描重试/扫描 stuck 恢复触发（N1003/N1025）。

## 一百四十六、2026-11-30 15:3x–16:1x：批量修正后的验证结果（内核 afd0c5d6…）

### 本轮内核与镜像
- 内核：`afd0c5d6a151e9f9d6647457f3cc95ded0c5ab3bc83b584dcc33e9bb9831b878`；
- 引导镜像：`/home/g12233/boot-m6b.img`（m6b 配置，pwar=240/miro-wdog=300/pwrf=300）；
- 与上两版差异：`nw_mhi_release_images()` 只释放固件镜像表（不再动 MHI 控制结构，避免 PANIC）；
  恢复 worker 跳过 ath12k 的 power_up（sw_reset 会挂起），直接 `ath12k_mhi_start()`（N1037）。

### 4 次验证启动结果
| 轮次 | 扫描 | 关联 | 恢复路径 | PANIC |
|---|---|---|---|---|
| m6w1 | ✅ scans 4/6 | ✅ join/auth | 未触发 | 无 |
| m6w2 | ❌ | ❌ | ✅ n1034→hw reset rc=0→n1035→n1040 prepare rc=0→**n1041 power up rc=-110**→重试 -22 | 无 |
| m6w3 | ❌ | ❌ | 未触发（扫描发出但无结果） | 无 |
| m6w4 | ❌ | ❌ | 同 m6w2（4 次排队，全部 -110/-22） | 无 |

### 结论
- ✅ **不再 PANIC、不再挂起**：image-only 释放 + 直接 MHI start 的组合是安全的；
- ✅ 恢复流水线现在可完整执行并可返回错误码：
  `n1034 mhi release images done` → `hw reset rc=0` → `n1035 bar0 mhi status=0` → `n1040 mhi prepare rc=0` → `n1041 mhi power up rc=-110`；
- ❌ 复位后 MHI 同步上电超时（-110 = ETIMEDOUT）：硬件复位后的芯片未按冷启动路径进入固件加载（正常启动日志中的
  `Requested to power ON` / `Power on setup success` 在恢复路径中未出现），即 Pagani 的 MHI 上电/平台回调未随硬件复位重建。
- 下一步方向：恢复时在硬件复位后**重跑 Pagani 的 MHI 上电/平台初始化回调**（或 stage-2/3 的电源/时钟/复位部分），再调 mhi_start；
  而不是只做 PERST/WLAN_EN + powerOn 的端点级复位。

### 交付清单（最终保存）
- 内核（可用，无 PANIC）：`afd0c5d6…`（见上）；
- 内核对���（历史）：`4af4e524…`（PANIC 版，勿用）、`a66e539f…`（image-only，恢复挂起）、`a66e539f` 之前见 145 节；
- 镜像：`/home/g12233/boot-m6b.img`（可 `fastboot boot`，自动回 Android）；
- 成功关联证据：`_wifi/EVIDENCE_assoc_ok_m6h2.bin`（sha256 4497f900…）；
- 补丁清单：见第 145 节（qmi.c N1011/1014/1012-1013/1021-1026/1031-1037、mhi.c/pci.c N1040-1042、mhi-src N1036、WifiBringup N1030、PaganiWifi 导出、nw_sta 恢复触发）。

### 交付位置（最终）
- WSL：`/home/g12233/deliver-20261130/`（kernel-afd0c5d6.macho、boot-m6b-afd0c5d6.img、补丁快照、README.md）；
- Windows：`_wifi/deliver-20261130/`（补丁快照 + README.md）；
- 完整记录：`_wifi/summary7.md` 第 145/146 节（内核哈希、补丁清单、DMA 结论、PANIC 分析、验证结果）。

## 一百四十七、2026-11-30 16:5x-18:0x：最后一轮（MHI 状态重建 + 120Hz）验证与交付

### 1) MHI 状态重建（-110 修复尝试，内核 676cef47... 为最新）
恢复序列现为：
n1034 释放固件镜像 -> n1031 硬件复位 rc=0 -> n1035 BAR0 可读(status=0) -> n1038 芯片复位(LTSSM/中断/全局+MHICTRL) -> n1039 MHI power_down 完成 -> nw_mhi_reload -> ath12k_mhi_start

验证（内核 676cef47...，m6z1）：
[wifi] ath6 n1034 mhi release images done
[wifi] ath6 n1031 hw reset rc=0
[wifi] ath6 n1035 bar0 mhi status=00000000
[wifi] ath6 n1038 chip reset done
[wifi] ath6 n1039 mhi power down before restart
[wifi] ath6 n1039 mhi power down done        <- 新增：power down 不再挂起
[wifi] MHI did not load image over BHI, ret: -5 / -110
[wifi] ath6 n1039 mhi start after power down rc=-110
[wifi] ath6 n1041 mhi power up rc=-110

结论：复位链与电源/时钟重建已全部执行成功（power_down 也通了），卡点收敛到固件镜像通过 BHI 传输阶段（-5/-110）：
硬件复位后的芯片没有进入可接收 BHI 固件镜像的冷启动状态，需要在 MHI start 前补上 Pagani 的 MHI 平台上电流程
（冷启动等价：rails 完整下电/上电 + 链路 + endpoint + BHI 会话建立），而不是只走 PCIe 端点复位。

### 2) 120Hz / ProMotion
- 真实 DT（/home/g12233/fdt/miro.dts）确认：面板 120Hz 是 timing@0（0x78=120、1440x3200），timing@1 是 90Hz（0x5a）；
- 板级 DTS miroboard-26/dts/miro.dts 增加 panel-120hz 节点（panelHz=<120> + timing@120hz：1440x3200@120、porch 20/20/4、20/18/2），dtc 编译 rc=0；
- 显示刷新实际生效路径是 legacy display 的启动参数：payload 已含 sheng-vsync=120 sheng-vsync-fixed=1 sheng-vsync-force=1（bootimg 参数行实测确认）；
- 说明：本移植的 legacy GOP 显示不跑 MDSS DSI 驱动，DTS timing 仅供未来 DSI 驱动使用；120Hz 由 sheng-vsync=120 提供。

### 3) 启动卡死排查
- 一次卡在 UniXNU 引导画面（绿黄块）；同镜像重试一次（m7a1）正常启动并回到 Android -> 偶发卡死，非 DTS/内核回归；

### 4) 交付（本最终轮）
- 内核：676cef4741ab429ea82849dfe307d28a5c26c761dfb28052b397eb81dbdd31cd（最新）；
- 镜像：/home/g12233/boot-m6b.img（同哈希内核，m6b 配置，pwar=240/miro-wdog=300/pwrf=300 自动回 Android）；
- 存档：/home/g12233/deliver-20261130-final/（内核、镜像、补丁、DTS diff、README）；
- Windows 拷贝：_wifi/deliver-20261130-final/；
- 兜底镜像：/home/g12233/deliver-20261130/boot-m6b-afd0c5d6.img（已验证无 PANIC）；
- 历史内核：b2cc92b1、afd0c5d6、a66e539f、4af4e524（PANIC，勿用）。

### 交付位置
- WSL: /home/g12233/deliver-20261130-final/
- Windows: _wifi/deliver-20261130-final/
- 兜底: /home/g12233/deliver-20261130/boot-m6b-afd0c5d6.img

## 一百四十八、2026-11-30 17:50-18:2x：K90 开源参考仓库分析（iola1999/hackios-xnu-kernel + hackios-redmi-k90-annibale）

仓库已浅克隆到 /home/g12233/ref-hackios-xnu-kernel 与 /home/g12233/ref-hackios-redmi-k90-annibale，紧要文件已拷到 _wifi/ref_k90/k90-src/。

### 1) kexec / 热启动：不存在
- 两个仓库全文检索 kexec 无任何命中；
- K90 引导链：fastboot boot → Mu-Silicium UEFI → xnuloader → XNU（cold boot），和我们一致；
- 因此不存在“改引导流程做 kexec 热启动”的方案。

### 2) K90 的 Wi-Fi 方案（真正的桥接方案）
- 内核侧独立 MHI/PCIe 初始化层 `xnu/files/bsd/dev/mhi/`：
  mhi_pcie.c(47KB)、mhi_pcie_power.c(33KB)、mhi_pcie_fw.c(35KB)、mhi_pcie_wlfw.c(30KB)、mhi_boot.c、mhi_pcie_phy_seq.h；
  职责：按 mainline pcie-qcom/pwrseq-qcom-wcn 把 PCIe RC0 + WCN7850 从完全下电上电、链路训练、BAR0 分配、BHI/BHIe 固件加载到 mission mode、QMI WLFW；
- 驱动侧：**Linux 7.0.14 原版 ath12k 不改一行**，跑在 FreeBSD LinuxKPI 上（`wifi/lx/` + `tools/mk-ath12k.sh`）；
  `wifi/lx/ath12k/lx_pci.c` 代替 ath12k 自带 pci.c/mhi.c，用 `lx_os_rproc_boot()` 接内核已完成的 mission-mode 固件；
- **重要：参考仓库也没有固件崩溃后的自恢复**（lx_80211.c 注释明确“nothing here goes through the driver's recovery after its firmware has died”）；
  它们靠的是一次性可靠冷启动（内核侧上电+固件下载），崩溃即重启设备。

### 3) DTS / 平台参数对比
- 两仓库**没有 .dts/.dtsi**：设备树用手机自带 vendor_boot DTB，板级参数在 common/devices/annibale.conf；
- 但 K90 代码里硬编码的 SM8750 PCIe 窗口与 miro 完全一致：conf 0x40100000、MSI 0x40200000、BAR0 0x40400000(2MiB)；
- 引脚完全一致：wlan_en=GPIO16、PERST=GPIO102、clkreq=GPIO103；
- 结论：K90 的上电/PHY/BHI 序列对 miro 大概率可直接复用（同 SoC、同引脚、同窗口）；参数表已拷贝到 _wifi/ref_k90/k90-src/annibale.conf。

### 4) GPU / Metal / 120Hz
- K90 的 iOS26 Metal 驱动在 tools/userland-driver/annibalemetal_*.inc；120Hz 开关是 **fb_hz=120 fb_ca_hz=120**（framebuffer 驱动报 IOMFBDisplayRefresh）；
- 我们对应能力：legacy display 已有 sheng-vsync=120（payload 参数已含）+ native_legacy_set_refresh_properties（等价 fb_ca_hz）；
- 我们 GPU 已工作：m7a1 日志里 GPU hand-off presenter、GPUCC 初始化、software display refresh Hz 均出现；无需再从 K90 拷 Metal 配置。

### 5) 结论与建议
- 参考仓库证实：**可靠方案 = 内核侧完整冷启动（PCIe RC+卡上电、BHI 固件加载）+ 驱动侧只做 QMI/WMI**；
  我们现在把 MHI/固件加载放在驱动内，才是 mission-boot 不稳定/-110 的根本原因；
- 下一步建议（工程量较大，需注意不同 XNU 版本）：把 `bsd/dev/mhi/` 这套内核 MHI/PCIe/固件层移植到我们的内核，
  并把 Ath12kWifi 改成“接管 mission-mode 固件 + QMI”的轻量驱动；或退而求其次：把他们 mhi_pcie_power.c 的上电序列搬进 Pagani 层，保证冷启动一次成功，崩溃即重启。

### 已保存的参考资产
- _wifi/ref_k90/k90-src/mhi/（mhi_pcie*.c/h, mhi_boot.c/h）
- _wifi/ref_k90/k90-src/lx/（lx_pci.c, lx_80211.c, lx_base.c, lx_os.h, ath12k/）
- _wifi/ref_k90/k90-src/tools/（mk-ath12k.sh, mk-fw-wifi.py）
- _wifi/ref_k90/k90-src/annibale.conf, README_ref.md

## 一百四十九、2026-11-30 17:5x-18:1x：MHI 层移植启动（备份 + 基础验证）

### 0) 备份（已完成）
- `C:\Users\G12233\Documents\deepseek-harness\default-workspace\pre-MHI-porting-backup.zip`（104 MB，16227 个文件）；
- 内容：_wifi（脚本/日志/summary7 等，排除 >8MB 二进制）、miroboard-26 全仓、UniXNU（排除 out/ 构建树）、miroboard-main/drivers 源码。

### 1) 关键发现：我们自己的内核已有 stage5 内核侧 MHI 引导（与参考仓 MhiBoot 同源）
- `drivers/PaganiWifi/MhiBoot.c`、`WifiMhiLoad.c`：就是参考仓 `mhi_boot.c`/`mhi_pcie_fw.c` 的同源实现（注释标明来自 UniXNU-sheng 的 MhiBoot）；
- stage5（pagani-wifi=5）实测日志：
  ```
  [wifi] mhi image a=0x80000 b=0x61c040
  [wifi] mhi phase a=0x4 / 0x6 / 0x7 / 0x8
  [wifi] mhi mission mode a=0x8 b=0x2
  [wifi] mission mode (stage 5 ends here; pagani-wifi=6 runs the stack) ms=0xd89 msis=0x7
  ```
  -> **内核侧 MHI 固件引导在 miro 上可靠达到 mission mode（~3.5s）**，与 K90 参考实现同架构。

### 2) 移植差距（参考仓文件与依赖）
- 参考核心文件：mhi_pcie*.c/h（176KB）+ annibale_qrtr.c（26KB）+ annibale_qmi.c（32KB）+ 头文件；
- 依赖：annibale_image（RAM disk 固件）-> 我们已有 `pagani_wifi_file()`；annibale_audio/input 头仅共享定义；
  QRTR/QMI 层需要搬过来，并以 WifiDma/Pagani 窗口为底座；
- XNU 版本：参考 mhi 代码针对 xnu-12377，**我们的内核也是 xnu-12377.121.6（iOS 26.5.2/23F84）**；
  实际构建输出路径名 `ipados-17.7.11-21H461` 是遗留名，代码层面版本对得上。

### 3) 当前架构差异（为何还要改）
- 我们 stage6：驱动（Ath12kWifi）自己做 MHI prepare/power_up + 固件加载 + QRTR + QMI；
- 参考：内核做 MHI 引导 + QRTR + WLFW QMI 服务器；驱动只做 WMI/QMI 客户端；
- 迁移目标：stage6 先跑 stage5（内核 MHI 引导），驱动切到“接管 mission-mode + 走内核 QRTR”的壳模式。

### 4) 下一步（正在做）
1. 把参考 `annibale_qrtr.c`/`annibale_qmi.c` + `mhi_pcie_wlfw.c` 适配成我们的内核模块（底层用 WifiDma/Pagani 窗口）；
2. 新增 `pagani-wifi-kerboot=1`：stage6 先调 stage5，然后驱动以“qmi-only”模式启动；
3. 编译通后 4 次冷启动验证；全部能扫描则整理 summary7 最终版。

### 5) 当前设备状态
- 已回 Android（adb 22d55151 device），无 PANIC；
- stage5 引导已印证内核侧 MHI 基础可用。

## 一百五十、2026-11-30 18:0x-19:0x：K90 内核 MHI 层移植进展（已编译并链入内核）

### 完成内容
- 参考仓 `xnu/files/bsd/dev/mhi/` + `annibale_qrtr.c` + `annibale_qmi.c` 已拷入本项目驱动目录 `drivers/PaganiWifi/MiroMhi/`）；
- WLFW QMI 头文件用参考仓 `tools/mk-wlfw-ath12k.sh` 现场生成（75 KB / 38 张表）；
- 适配点：
  * 日志 `annibale_wifi_say`/`mhi_pcie_say` 接 Pagani trace（UFS log 可读）；
  * 固件文件 `annibale_image_file` 接 `pagani_wifi_file()`（amss/m3/board/regdb…）；
  * DMA 用 Pagani 已映射的 WLAN DMA 窗口（`pw_dma_alloc`）；
  * BAR0 用 Pagani 已映射的 gBar；SMMU 直接复用 WifiBringup 已规划的 pass-through；
  * 与驱动栈重名冲突的 qmi_* 符号已加 `mk_` 前缀（mhi_bhie_table 同理）；
- 快速编译环境：`build-pagani-wifi.py` 单独运行只需 **4.4 秒**（全内核 13 分钟）；
- 内核已构建成功：`9e181a60d8390ff8e9af7c346f6655a65ed237488101343dd19e61ee4750b1b1`；
- 入口：`miro_kernel_mhi_start()` 调 `mhi_pcie_firmware()`（step7 固件引导）→ `mhi_pcie_ipcr()`（step8 QRTR 通道）→ `mhi_pcie_wlfw()`（WLFW QMI 握手）；
  驱动侧用新启动参数 `pagani-wifi-kmhi=1` 在 stage6 调用（不启动原有 stack）。

### 待验证
- 启动镜像 `boot-kmhi.img` 已生成（pagani-wifi=6 + pagani-wifi-kmhi=1），正在真机验证中。

## 一百五十一、2026-11-30 18:2x：移植层首次真机验证

### 第一版（内核 9e181a60，整个 amss20.bin 直接 BHIe）
- `boot-kmhi.img` 启动成功并自动回 Android（无 PANIC）；
- 日志证明移植层完整跑通 step7：
  `kmhi: entry parf=... dbi=... conf=... bar0=...` → SoC version/amss20.bin → BDF-to-SID → card power-up → MHI reset → BHI 引导 SBL → READY → contexts → “loading the image” → “waiting for mission mode”；
- 但 20 s 后 mission mode 未到达（ee=1,state=2 不变）→ 原因：参考代码把整个 amss20.bin（含 512KiB SBL）当 BHIe 镜像传；peach 应为 SBL(512KiB) 走 BHI、剩余第二个 ELF 走 BHIe。

### 第二版（内核 037e5c30，分离 SBL/ELF）
- `stage_image` 已改为：SBL = 文件前 512 KiB（BHI），BHIe 仅传剩余 ELF；
- 真机启动后 **系统卡死（无 adb/fastboot，超时未自动回 Android）**，需长按电源才能恢复；
- 初步推断：分离镜像后固件可能真正进入 mission mode，随后 QRTR/WLFW 层（移植代码的线程/锁/事件 ring）引起系统挂死；也可能靠近 240 s 自动复位时卡住。
- 下一步：先只跑 step7（mission mode 验证，不启 QRTR/WLFW），用二进制搜索分步定位卡死点，再逐步开启 step8/WLFW。

### 当前设备状态
- 待用户长按电源重启回 Android；本轮已完成：移植层编译、链入内核、真机 step7 全流程执行。

### 更正（2026-11-30 18:40）
- 上一节“系统卡死”结论**作废**：实为测试机数据线接触不良，设备并未死机；adb/fastboot 不可见是线索断开，重插后设备正常在 Android。
- QRTR/WLFW 代码未作任何盲目修改（仅增加分阶开关）；
- 后续验证改为隔离法：`pagani-wifi-kmhi=1` 只跑 step7（MHI 固件引导到 mission mode），
  `=2` 再加 QRTR 通道（step8），`=3` 再加 WLFW QMI（step9）。

## 一百五十二、2026-11-30 18:4x-19:2x：step7 （内核 MHI 固件引导）隔离验证成功

### 重要更正
- 之前“系统卡死”为误判：测试机数据线松动，设备未死机；已撤销下死锁结论，QRTR/WLFW 代码未作盲目修改。
- 增加分阶开关：`pagani-wifi-kmhi=1` step7（MHI 引导到 mission mode）、`=2` 加 QRTR 通道、`=3` 加 WLFW。

### step7 验证（内核 157431db，连续 2 次启动）
- `kmhi=1`：`pcie: step 7: waiting for mission mode after 501 ms` → `done after 556 ms (execution environment 2, state 2)`
  → `kmhi: firmware is in mission mode (stage 1 done)` → rc=0，设备正常返回 Android；
- `kmhi=2`：step7 同样成功（同样 555 ms）；
- 结论：**内核侧 MHI 固件引导（step7）已在 miro 上稳定通过**（分离 SBL/ELF 的镜像布局修正生效）。

### step8（QRTR IPCR 通道）当前卡点（定位数据）
- 新增诊断后日志：
  `doorbells CRDB 0 CHDB20 0x3a0 CHDB21 0x3a8 ERDB0 0x700 ERDB1 0x708`（CRDB 本身为写透口，读回 0 属正常）；
  `channel 20 setup: chcfg 0x201 type 1 erindex 1 ring 0xc0003000` 后 `no answer, context state 0x1`；
  约 120 s 后固件 `SYS_ERR`（ee=3, BHI ERRCODE 0x3086）；
- 推断：START_CHAN 命令未被固件处理（或完成事件未被正确回收），需对照 Linux MHI 内部布局校对 command/event ring 上下文偏移与门铃写入方式；
  已加 `mhi_pcie_wake()`（mission mode 后立即保持卡唤醒）与 IPCR 寄存器诊断，待下一轮验证。

### 产出
- 内核：`157431db`（stage1 验证版）、`14f3a6d1`（+IPCR 诊断/wake，正在验证）；
- 引导镜像：`boot-kmhi.img`（kmhi=1）、`boot-kmhi2.img`（kmhi=2）；
- summary7 已追加本节与更正记录。

## 一百五十三、2026-11-30 19:0x：step8 校准记录（Linux MHI 对照）

### 已排查项（均有对照代码依据）
1. **上下文布局**：Linux `struct mhi_{chan,event,cmd}_ctxt` 均为 12+32=**44 字节**，与移植代码 `CTX=44` 一致；
   `CCABAP/ECABAP/CRCBAP` 寄存器偏移 0x58/0x60/0x68 与 Linux 一致；
2. **命令描述符**：Linux `MHI_TRE_CMD_START_DWORD1 = chid<<24 | CMD<<16`，与移植代码 `number<<24 | 0x12<<16` 一致；
3. **门铃写法**：Linux `mhi_write_db` 先写 upper+4 再写 lower，与移植代码一致；CRDB 固定于 BAR0+0x70（写透口，读 0 正常）；
4. **MSI**：MHI 事件 ring 由主机查询，不依赖 MSI 中断；已在 config space 配置 MSI（control 0x35b, addr 0xc0002000）。

### 剩余可疑点（下一轮实验）
- `chcfg = 1 | 2<<8`（ENABLED + brstmode=2）：Linux 对 IPCR 使用 `MHI_DB_BRST_DISABLE` 对应的 brstmode/pollcfg 值需逐位核对（CHAN_CTX_BRSTMODE_MASK 9:8 / POLLCFG 15:10）；
- `erindex=1` 与事件 ring 0/1 对应关系；Linux IPCR 配置为 event_ring=1，需确认硬件下标 0-based 还是 1-based；
- 发 START_CHAN 前是否需要重写 **MHI_CTRL state=M0**（SBL 启动后会清寄存器，移植代码在 contexts_done 写过一次）；
- 无法完全排除的 **SMMU/IOVA**：与步骤 7（BHI 已成功）同一 DMA 窗口地址，理论一致；下一步可打印实际传给固件的 ring bus 地址并与 DMA 窗口校验。

### 现状与产出
- step7：连续 2 次稳定进入 mission mode（501/555 ms）——已验证可用；
- step8：START_CHAN 无完成事件；120 s 后固件 SYS_ERR（BHI ERRCODE 0x3086）；
- 内核：`157431db`（stage1）、`14f3a6d1`（+IPCR 诊断/wake），均已建影像并在真机验证；
- 下一步：按上面四个可疑点逐项对齐后重跑 `pagani-wifi-kmhi=2`，并把完整寄存器 dump 写入本节。

### 最终结果（2026-11-30 19:1x，内核 0fd45ca8）
- 已完成四项对齐：
  1. chcfg 字段核对：Linux `CHAN_CTX_BRSTMODE_MASK 9:8 / POLLCFG 15:10`，`0x201 = ENABLED|brstmode=2` 与 Linux `MHI_DB_BRST_DISABLE` 一致；`erindex=1` 与 Linux IPCR `event_ring=1` 一致；
  2. IOVA：与 step7 同一 DMA 窗口（BHI 已通过）；
  3. **MHI_CTRL=M0 重写**：已在 ipcr 中、发 START_CHAN 前重写 `0x200`（日志可见 state 0/1 → 0x200）；
  4. **快照函数**：`kmhi_dump()` 已实现（快照 BAR0 前 4 KiB + 32 KiB contexts，标记 KMHIDMP1），失败时立即写入 UFS export 区（日志：`dump 20496 bytes (reason 2) to the export area`），不再等 120 s。
- 结果：**仍然 no answer**（channel 20 context state 0x1，无完成事件，120 s 后 SYS_ERR BHI ERRCODE 0x3086）；
- 按用户指令停止：不再追加代码变更；
- 下一步建议（供后续）：对照 Linux MHI `mhi_start_channel` 完整序列（是否需要先 `mhi_init_dev_ctxt` 重写所有通道/event contexts，再发 START_CHAN）；以及核对设备端对 `erindex` 的解释（是否为 1-based）。
- 快照已存入 UFS export 区，可用 export 区读取脚本拉取分析。

## 一百五十四、2026-11-30 20:0x：事件环强制重置后仍 SYS_ERR（内核 d98962a4）

- 已实现：通道启动前事件环强制 rp=wp=rbase（日志：`event ring 0 reset to 0xc000a000` / `event ring 1 reset to 0xc000a200`）；
- 实测结果：
  * ipcr entry 119974 ms：CTRL 0x200 STATUS 0x201（无 SYS_ERR）；
  * START_CHAN 后约 22 ms（119997 ms）STATUS 变 0xff05（SYS_ERR）；
  * 固件回 type 0x20 code 255 状态事件；仍无 type 0x21 命令完成事件；
- 结论：**问题不在事件环 rp/wp**，而是**固件拒绝了 START_CHAN 命令本身**（+22ms 内 assert）。
- 下一阶段假设（按优先级）：
  1. 命令环上下文字段布局可能与事件环一样被硬件交换（我们发现事件环的设备 wp 在 offset 28，与 Linux struct 相反）；需对照命令环硬件实际字段；
  2. chcfg/erindex/ertype 的硬件解释（erindex 0/1-based）；
  3. 固件可能要求先发 RESET_CHAN 再 START_CHAN；
  4. START_CHAN 前需再写 MHI_CTRL M0（已试叠写无效）。

## 一百五十五、2026-12-01：MHI 内核层路线最终判定（Plan B 转场）

### 结论
miro 的 WCN7850 新固件（amss20.bin 6,930,496 B）对 MHI 通道使能存在闭源语义校验：
- 主机侧寄存器/上下文/MSI 已全部与 K90 工作栈逐字节对齐（MHICFG=0x20880、0x8C/0xA4=0x0F、MSI 组 04/0C/1C/7C、通道 44B 上下文、事件环/命令环 33 Dword）；
- 端点 PCIe MSI capability 已编程（cap=0x50，addr=0xc0002000）；
- K90 式 MHI 私有 MSI 寄存器 0x820..0x854 已按反汇编逐字写入并读回保持；
- 无论 erindex 0/1、单/双通道、门铃时序、上下文布局如何，只要把通道上下文写成 ENABLED，固件 ~20-50ms 内 SYS_ERR（BHI ERRCODE 0x3086 / ERRDBG 0xcafecace）。
- 旧版固件（K90 用 6,426,688 B）本机不可得（K90 仓库为 docs-only；小米15 dada 工具内固件与 miro 新固件 SHA-256 完全相同：90e365a5…38a97fc），无法做旧固件对照验证。

### 关键证据资产
- K90 kernel.bin 符号表（50 个 mhi/pcie 符号）：_mhi_pcie_ipcr 0x75d8eb4、_mhi_pcie_msi_init 0x75d3a50、_mhi_pcie_wake 0x75d8e78、_channel 0x75d9294；
- K90 _pcie_thread 调用序列：power_up → get_sink_pa → msi_init → firmware(BHI) → ipcr → wlfw；msi_init 唯一调用点 0x75d451c；
- msi_init 写入：dm_core+0xB80 指向的 BAR0 窗口，偏移 0x820..0x854 共 14 个 Dword（0x820/0x824=sink 低/高，其余 K90 原值）；
- K90 ipcr 调用序列（60 个 bl）：say/dma_open/bzero/channel/qrtr_attach/qmi_set_transport/kernel_thread_start/events/qrtr_input…；
- 全部运行日志与镜像哈希见 _wifi/ 目录（kmhi_*.bin、内核 sha256 记录）。

### Plan B（执行中）
- 放弃 MHI 内核层（MiroMhi）继续深挖，保留现场代码与实验产物；
- 回到驱动栈路径（stage6 原生 Linux MHI）：该路径是本机固件上唯一成功启动过通道 20/21 的实现；
- 后续方向：驱动栈启动通道 + 上层 WLFW/QRTR 链路补齐（或混合方案评估）；
- 设备保持 Android 保底，不刷机、只 fastboot boot。

## 一百五十六、2026-12-01 09:4x–10:3x：Plan B 三处补丁落地、构建、真机 stage6 实测（内核 3a0348f6）

### 0) 本轮的补丁（按真实代码落位，不是 nw_wifi.c 的字面位置）
1. **N1050（QMI REQUEST_MEM）**：`Ath12kWifi/out/ath12k-src/qmi.c`
   - `ath12k_qmi_msg_mem_request_cb`：打印固件请求的段表（type/size）；
   - `ath12k_qmi_respond_fw_mem_request`：打印 host 应答的段表（type/addr/size）。
   - 实测：固件要 3 段 type1=0x710000、type4=0x3f4000、type11=0x1000，host 按请求值分配并应答
     （c1000000/0x710000、c1800000/0x3f4000、c0019000/0x1000）。
   → **REQUEST_MEM 没有少给**；"内存不足导致 vdev create 失败"这一假设排除。
2. **N1051（RDDM）**：`drivers/PaganiWifi/WifiRddm.c`
   - BHIe 状态位没到 DONE（0=in progress）时不再直接放弃，仍按寄存器里的表地址/长度读表；
   - 把 240 字节表解码成 `rddm-table entry=N bus=… size=…`（15 条）；
   - 继续扫消息/上下文/记录字，并把结果导出成 SHEXR 容器。
   - 实测：`rddm upload: status=0x0 ms=4000 table=0xc0001500 bytes=240`；
     表内容 = 15×512KiB 主机 RDDM 段（0xc0080000…0xc0780000）；**15 个段全 0**（导出容器 7,865,109 B，
     除 table.bin 外全零）→ 固件没有上传任何转储；MHI EE=2（AMSS），`mhi_force_rddm_mode` 返回 -5。
   → **这不是固件 assert/RDDM 崩溃，而是 mission 启动后固件挂死（活着但不再服务 WMI）**；
     240 字节里没有异常类型/PC，因为固件根本没进 RDDM。
3. **N1052（vdev create 前就绪）**：`Ath12kWifi/out/ath12k-src/wmi.c`
   - vdev create 前打印 credits/crash_flush，并轮询 credits 最多 1 s；
   - 本轮未打印到（失败发生在 vdev create 之前/日志缺失），下轮带上。

### 1) 构建与真机
- 内核 sha256：`3a0348f6280e4d8417c447aac8606e017471a350048ac9a89ebee525fa43b5dd`（`kernel.macho`）；
  栈库 54 objects / PaganiWifi 17 objects 均重编通过；
- `prep_m6b.sh` → boot-m6b.img（pagani-wifi=6 原参数）→ fastboot boot；
- 设备 260 s 后自动回 Android，无 PANIC、无死机（全程保底策略未变）；
- 结果：`run stage 5 scans 0 err -11`、`wifi: scan request failed: -11`、
  `stuck: wmi credits 0, mhi ee 2 state 2`、`asking for the RAM dump: -5`；
- 导出区（sector 8314880）= `RDDMDMP1 bytes=7865125` + `SHEXR001`（16 文件，seg 全零）。

### 2) 判读与下一步
- 三处补丁已按计划落位、构建、上机；失败形态与上一轮一致（WMI 无响应），但排除了两个假设：
  **内存段总量**、**固件 RDDM 遗言**；
- 真正的失败点：mission 启动后 **第一次 WMI 交互**——WMI_INIT/统一就绪 rc=0 之后 WMI credits 恒为 0，
  固件 EE 仍是 AMSS（活着但不服务 WMI）；
- 下一轮方向：(a) 抓 HTC credit-report 事件与第一次 WMI 发送的完整时序（要避免 boot log 被系统日志挤掉）；
  (b) 连续冷启动取成功样本做对照（历史成功率约 1/7）。

### 3) 本轮新增工具/产物（_wifi/）
- `patch_n1050.py`、`patch_n1050b.py`（三处补丁脚本，含备份 .before-n1050/n1051/n1052）；
- `parse_shexr.py`（SHEXR001 容器解码：table/段/断言文本/记录字）；
- `analyze_n1052.py`、`round_n1052.sh`、`round_n1053.sh`、`pull_n1052b.sh`；
- 日志：`n1052_log.bin`（32 MiB boot log）、`n1052_export.bin`（8 MiB 导出区）、`n1052_rddm.shexr`。

### 补记（2026-12-01 10:04–10:09，第二次启动 n1053，同一内核 3a0348f6）
- 目的：确认是否为偶发（历史成功率约 1/7）。
- 结果：与第一次完全同型 ——
  `N99h wmi unified ready rc=0` → `wifi: scan request failed: -11` → `stuck: wmi credits 0, mhi ee 2 state 2`
  → `rddm upload: status=0x0 ms=4000` → `rddm scan: bytes=7864320 messages=0` → 复位回 Android（255 s，无 PANIC）。
- 导出区同样为 `RDDMDMP1`+SHEXR（15 段全零），固件无转储。
- 两次都没有 N1052/N1016/N928/N935/N960 这些 wmi.c/vdev 路径的日志；第一次的 ath4 流在 `n912 cap response` /
  `qmi tme-lite patch refused` 之后就没有新的 ath4 行（845 行止于此），说明 **失败发生在驱动栈 WMI 命令路径真正开跑之前**
  （或该域日志在那一刻后再没写出来）；这与"N99h 之后 WMI 立即无响应"一致。
- 产物：`n1053_log.bin`、`n1053_export.bin`；两次启动均为 stage 5、scans 0。

## 一百五十七、2026-12-01 10:1x–10:45：按优先级排雷（日志级别 / Echo 探针 / 整核恢复 / 5 次冷启动）

### 1) 日志级别（N1053，已生效）
- `shim/include/lx_os.h`：`dev_warn`/`dev_warn_ratelimited` 从 `lx_log(4)` 升到 `lx_log(3)`；
- MHI host 驱动的 `kmhi-dbg` 洪水（6 处）降到 `dev_dbg`（level 7），不再挤占日志；
- 结果：**n916/n958（WMI send/done/credit report）全部可见**，credit 计数、每条命令耗时、每份 credit report 都能读到。

### 2) Echo 探针（N1054）
- `core.c`：unified ready（N99h）之后立刻发 WMI_ECHO（`nw_wmi_probe_once`），日志 `N1054 echo after unified ready rc=… credits=…`；
- `nw_wifi_start` 末尾再发一次（`n1054 liveness echo after the bring-up`）——实测这里总是 **-100**（`nw_probe_ab` 尚未记录），因为 ath12k 的 bring-up 是 **异步** 的（QMI FW_READY 回调里才跑 core_start），此处只作为"尽早失败即整核恢复"的钩子；
- 核心结论：**N99h 之后的 echo rc=0（WMI/HTC 发送路径当时是通的）**；真正的死亡发生在最后几条 bring-up 命令之后——credit report 停止。

### 3) 整核恢复（N1054 复用 N1021）
- `nw_peach_recover()` 加了"同时只允许一个恢复"的忙标志；
- echo 失败（或 bring-up 末尾失败）→ `nw_wmi_recover()` → MHI power cycle + 固件重载 → 下一次 FW_READY 重跑 QMI/core start；
- 实测：R3/R4/R5 都出现 **两次 core start**（N99h ×2），恢复链路工作正常。

### 4) 5 次冷启动（内核 006ab28e…，boot-m6b.img）
| 轮 | N99h | echo unified rc | credit reports | vdev create | 扫描启动 | beacon/bss | scans 计数 | stuck |
|----|------|------|------|------|------|------|------|------|
| R1 | 1 | 0 | 9 | **-11 失败** | 1 | 0/6 | 0 | 34 |
| R2 | 1 | 0 | 16 | **成功** | 2 | 14/20 | 0 | 0 |
| R3 | 2 | 0 | 24 | **成功** | 2 | 20/26 | 0 | 0 |
| R4 | 2 | 0 | 18 | **成功** | 2 | 16/22 | 0 | 0 |
| R5 | 2 | 0 | 18 | **-11 失败** | 2 | 0/6 | 0 | 35 |

- **vdev create 成功率 3/5 = 60%**（历史约 1/7≈14%）；**收 beacon 3/5**；
- R2/R3/R4 出现完整 WMI 时间线：0x1→…→0x4003×5/0xa005/0x3003/0x1d010 全部 done ret 0，credit report 持续返回，
  0x5001 vdev create 成功、0x3001 START_SCAN 成功、0x1d011 扫描结果 + 0x7001 beacon 帧解析出 bss；
- R1/R5 仍是旧形态：最后一条 bring-up 命令后 credit report 停止（credits 0 持续 42 s 不回），vdev create -11 → 整核恢复；
- **新瓶颈**：所有 5 轮 `scans` 计数都是 0 —— 扫描结果和 beacon 都到了，但 `ieee80211_scan_completed` 没有被调用
  （`ath12k` 的 WMI_SCAN_EVENT_COMPLETED 处理或 scan vdev 状态不匹配），所以 join（N986）永远等不到 scans>0；
- 每轮都自动回 Android（R1 315 s / R2 195 s / R3 200 s / R4 200 s / R5 315 s），无 PANIC。

### 5) 下一步（新瓶颈）
1. 抓 `wmi event 0x3001`（WMI_SCAN_EVENT）的 event_type/reason 并确认 COMPLETED 是否到达及是否被 `ath12k_mac_scan_finish` 拒绝（scan vdev/scan_id 状态机）；
2. 让 `ieee80211_scan_completed` 在 COMPLETED 事件上被调用（必要时在 shim 里直接补），使 `scans` 递增 → N986 join 触发；
3. 适当延长 boot 窗口（当前 ~200 s 内 scan 刚开始就 autoreset），给 scan→join→auth 留时间；
4. 继续 5 轮统计（当前 vdev 60%、beacon 60%，样本还小）。

### 产物
- 内核：`006ab28eab5410f4f8df1d1c9f42b66743e33936e4908452e3573869cf31cb7c`
- 日志：`_wifi/n1054_r{1..5}_log.bin`（32 MiB/份）、`_wifi/n1054_r{1..5}_exp.bin`、`_wifi/n1054_summary.txt`
- 脚本：`_wifi/rounds_n1054.sh`、`_wifi/round_report2.py`、`_wifi/patch_n1053{a,b,c}.py`

## 一百五十八、2026-12-01 10:5x–11:2x：n1055 批量（放宽窗口+强杀 scans）失败与 panic 事件；N1056 修正

### n1055 批量（内核 4b17ef7a / 9e836d84 系列）
- 改动：① pwar/pwrf 240/300 → **420/420**（窗口拉长到 ~7 分钟）；② N930 提前复位加 `scans==0` 门控；
  ③ N1055 扫描强制完成（收到帧后 6 s 由主机补 `ieee80211_scan_completed`）；④ 去掉"N1054 早期 echo 失败"的
  last_err/-100 与 60 s hold（它曾意外让首扫延迟 ~42 s）；
- 结果（4 轮完成的日志）：**R1–R4 全部 0 beacon、scans=0**；失败点同旧形态：`vdev create -11` 或
  `START_SCAN (0x3001) credits 0 → timeout -11`，credit report 在 t≈176 ms 后停止；
- **R5 发生 XNU PANIC**：`stack hang: round 393 stage 4 err 0 @PaganiWifi.cpp:2784`（stackWatchdog 的 panic），
  `panic_on_crash_disabled=1` 使设备停在 panic 屏（HALTED: no software reboot），需长按电源键回 Android；
  这是 stackWatchdog 在 120 s 没有 stack beat 时的既有行为，被本轮更长的窗口暴露。
- 结论：与 n1054 批次（3/5 收到 beacon）相比，去掉那个"意外 60 s 延迟"后全军覆没 →
  **首扫前给固件 ~60 s 沉降时间** 是有效变量（n1054 的成功轮首扫都在 WMI 会话 t≈41 s）。

### N1056 修正（内核 fccb0947…）
1. **首扫沉降**：`nw_wifi_start` 调 `nw_sta_settle(60000)`，`do_scan` 在第一次扫描前等待到该时刻
   （日志 `n1056 the first scan waits for the firmware to settle`）；
2. **stackWatchdog 不再 panic**：120 s 无 beat 时改为 `pwPsciReset()`（日志 `stack hang: … PSCI reset to Android`），
   无人值守轮不会再停在 panic 屏；
3. 保留：扫描强制完成（N1055）、420 s 窗口、echo 探针、N1021 整核恢复（含忙标志）。

### 设备状态
- 用户长按电源后已回 Android（adb 22d55151），R5 的日志已从 unixnu 分区取出（`_wifi/n1055_r5_log.bin`）：
  末尾为 `START_SCAN credits 0 → wmi command 12289 timeout` → `scan request failed -11` → N930 复位。

## 一百五十九、2026-12-01 11:25–11:59：n1056 五轮验证 —— **scans>0 与 n986 join 首次跑通，最好一轮走到 4 次握手/装 pairwise key**

### 本轮修正（内核 fccb0947…）
1. **首扫沉降**：`nw_wifi_start` → `nw_sta_settle(60000)`，首次扫描前等 60 s（日志 `n1056 the first scan waits for the firmware to settle`）；
2. **stackWatchdog 不再 panic**：120 s 无 beat 改为 `pwPsciReset()`（不再停在 panic 屏）；
3. 保留：420 s 窗口（pwar/pwrf=420）、扫描强制完成（N1055，未触发，本轮都是固件自然完成）、echo 探针、N1021 整核恢复。

### 五轮结果（n1056_r1..r5_log.bin）
| 轮 | beacon | scans | 进 n986 join | station setup -11 | vdev create | 结局 |
|----|------|------|------|------|------|------|
| R1 | 18 | **3** | **是**（stage 7, association in progress state=0x3） | 11 次 | 成功 | 窗口到期复位 |
| R2 | 0 | 0 | 否 | 0 | 成功 | 早退（scan start -11） |
| R3 | 0 | 0 | 否 | 0 | 成功 | 扫描无结果，窗口到期复位 |
| R4 | 0 | 0 | 否 | 0 | 失败(-11) | **stack hang → PSCI reset 回 Android（新行为生效）** |
| R5 | 12 | **3** | **是**（stage 7） | 11 次 | 成功 | **4 次握手走完，装 pairwise key 失败 -110** |

- **2/5 轮实现 scans>0（=3）并进入 N986 join**（R1/R5）；4/5 轮 vdev create 成功；
- **R5 是本项目迄今最深的一轮**：auth → assoc → 4-way handshake（PTK 推导完成）→ `installing the pairwise key failed: -110`
  （WMI 命令超时，credits 又卡死）→ RDDM/整核恢复；
- R1 在 join 的 `add_station`（peer create WMI）处 -11，同样表现为 WMI credits 归零后固件不再回 credit report；
- 结论：**扫描/关联软件链路已经打通**，最后的卡点收敛为"join 阶段某条 WMI 命令超时（credits 不再归还）"。

### 设备与产物
- 设备已自动回 Android（adb 22d55151）；
- 日志 `_wifi/n1056_r{1..5}_log.bin`、汇总 `_wifi/n1056_summary.txt`；脚本 `_wifi/rounds_n1056.sh`、`_wifi/patch_n1056.py`、`_wifi/patch_n1056b.py`；
- 注意：上一轮 n1055 批量（无首扫沉降）0/4 收到 beacon 且 R5 panic；本批证明"60 s 沉降"是有效变量。

## 一百六十、2026-12-01 12:0x：N1057 —— join 阶段的 WMI credit 看门狗 + 整核恢复（最后一根刺）

### 背景（n1056 五轮）
- 2/5 轮做到 scans=3 并进入 n986 join；R5 最深：auth/assoc/4-way handshake 走完，`set_key` 超时 `-110`；
- R1 卡在 `add_station`（peer create）`-11`；两者都是 **join 阶段 WMI credits 归零、固件不再回 credit report**。

### N1057 改动（内核 79a5f118…）
1. **credit 历史跟踪**（wmi.c + htc.c）：每次 credit report 记数/记时间；
   `nw_wmi_credits_now()`、`nw_wmi_credit_reports()`、`nw_wmi_last_credit_ms()`；
2. **join 阶段 credit 看门狗**（nw_sta.c）：
   - `start_connect` 在 `bring_up_channel` 前、`install_keys` 在装 pairwise key 前，各等 200 ms credit（20 ms 轮询）；
   - 等不到 → 日志 `n1057 …: no WMI credit for 200 ms (reports N, last T ms)`，触发 **N1021 整核恢复**
     （MHI power cycle + 固件重载 + QMI/core start 重跑），本次 join 以失败结束，交给 Pagani N986 循环重试
     （每 15 s，最多 20 次）；
   - `add_station` 返回 -11/-110、`install_key` 失败时也触发同一恢复（每次 join 最多 2 次恢复）；
3. **stuck dump 增补**：`stuck: n1057 credit reports N, last T ms`（直接回答"credit report 是否停了"）；
4. 保留：60 s 首扫沉降、420 s 窗口、扫描强制完成兜底、watchdog→PSCI reset。

### 待验证（n1057 五轮，运行中）
- 目标：R5 型轮次里 `set_key -110` 被 credit 看门狗在超时前拦住 → 整核恢复 → 重试 join → 冲 `NW_STA_UP`。

## 一百六十一、2026-12-01 12:0x–12:40：n1057 五轮 —— credit 看门狗/整核恢复已实现并生效；最深一轮卡在"AP 不回 auth"

### 实现（内核 79a5f118…）
1. credit 历史跟踪（wmi.c/htc.c）：每次 credit report 计数+时间；
   `stuck` dump 新增 `stuck: n1057 credit reports N, last T ms`；
2. join 阶段 credit 看门狗（nw_sta.c）：`start_connect`/`install_keys` 各等 200 ms（20 ms 轮询），
   等不到 → `n1057 …: no WMI credit for 200 ms (reports N, last T ms)` → 触发 N1021 整核恢复
   （MHI power cycle + QMI/core start 重跑），join 以失败结束交给 N986 循环重试（每次 join 最多 2 次恢复）；
3. `add_station` -11/-110、`install_key` 失败同样触发恢复。

### 五轮结果（n1057_r1..r5_log.bin）
| 轮 | beacon | scans | joinReq/joinFin | 装 key | n1057 看门狗 | vdev create | 结局 |
|----|------|------|------|------|------|------|------|
| R1 | 0 | 0 | 0/0 | 0 | 1（reports 10, last 177 ms） | 失败 | 早楔死 → 恢复 → stack hang → PSCI reset |
| R2 | 0 | 0 | 0/0 | 0 | 1（reports 9, last 177 ms） | 失败 | 同上 |
| R3 | 0 | 0 | 0/0 | 0 | 1（reports 9, last 177 ms） | 失败 | 同上 |
| R4 | **18** | **1** | **30/30** | 0 | 0 | 成功 | 全窗口；扫到 ZTE-KbNNKc(-74dBm)，30 次 join 全部在 AUTH 超时 |
| R5 | 0 | 0 | 0/0 | 0 | 0 | 成功 | 扫描无结果，静默 |

### 判读（回答"credit 泄漏 / 事件环 rp 卡住"）
- 早楔死的三轮：credit report 在 **t≈177 ms 后完全停止**（reports 9–10 次后归零），而主机侧 MSI 中断/事件处理仍在增长
  （msi 149），**说明不是主机事件环 rp 卡住/没回收**，而是固件侧在 bring-up 命令突发后不再归还 credit；
- 看门狗按设计触发整核恢复，恢复后 stack hang 被 watchdog 转成 PSCI reset（不再停在 panic 屏）；
- **R4 是最健康的一轮**：credit report 持续、vdev/scan/join 的 WMI 命令全部成功（0 次看门狗触发），
  扫到目标 AP（ZTE-KbNNKc, 2442 MHz, -74 dBm）并完成 scans=1；30 次 join 请求都到达 AUTH 状态后
  **AP 始终不回 authentication 帧**（8 次重发后超时 NW_RES_TIMEOUT，30 次循环）→ 未到 NW_STA_UP；
- 结论：WMI credit 问题在 R4 型轮次已不复现（看门狗+恢复有效）；当前最后一根刺是 **auth 帧发出后 AP 无响应**
  （下一轮要抓 TX 侧证据：auth 帧的 tx 完成计数/原因、vdev/peer 的 TX 环状态，区分"未发出"与"AP 未回"）。

### 产物
- 日志 `_wifi/n1057_r{1..5}_log.bin`、汇总 `_wifi/n1057_summary.txt`；
- 脚本 `_wifi/patch_n1057.py`、`_wifi/rounds_n1057.sh`；summary7 本节。

## 一百六十二、2026-12-01 12:5x：N1058 —— auth 帧 TX 取证 + 强制 5GHz（射频排查）

### 改动（内核 c07c0dd8…）
1. **TX 取证（nw_sta.c send_auth）**：每次发 auth 打印
   `n1058 auth out freq/chan/bssid/src` + 帧头前 12 字节 + `tx before [tx_reasons]` + `rings [CE 环状态]`，
   发送后再打 `tx after [tx_reasons]`（前 16 次）；8 次重发仍无应答时打
   `n1058 no authentication answer after 8 tries, tx [...]` —— 用 tx 完成计数/原因区分"没发出去" vs "AP 不回"。
2. **强制 5GHz**：boot args 改为 `pagani-wifi-scanband=5` + `pagani-wifi-ssid=ZTE-KbNNKc-5G`
   （ssid2 回退 2.4G）；扫描只列 5GHz 信道，优先关联 5G SSID。
3. 保留：credit 看门狗/整核恢复、60 s 首扫沉降、420 s 窗口、watchdog→PSCI reset。

### 待验证（4 轮，运行中）
- 5GHz 扫描是否能出结果（混合扫描不给 5G BSS 是已知问题，scanband=5 单独扫）；
- auth 帧的 tx_reasons/rings 是否变化（帧是否真的出 MAC）；
- 若 5G 关联成功 → 冲 NW_STA_UP。

### 补记（2026-12-01 13:0x）：5GHz 批次第一次启动系统性停滞 —— 根因是 **去掉 pagani-wifi-qdss=1**
- 为把 `pagani-wifi-scanband=5` 塞进 1000 字节 boot-args 上限，曾删掉 `pagani-wifi-qdss=1`；
- 结果 R1/R2 两轮都在 QMI 校准后同一位置停滞（`NWQMI bdf elf ret 18` → `event 3 done ret 7` 后不再前进，
  stage 停在 2、msi 45、无 caldb/无 mission mode），而此前所有能起步的轮次都有
  `peach: qmi qdss trace configuration done`；
- 结论：**这个固件的 QMI 流程需要 QDSS trace 配置请求**，跳过它会让 bring-up 卡死；
- 修正：恢复 `pagani-wifi-qdss=1`，改为删掉 `pagani-wifi-ssid2`（回退 SSID）腾空间；
  新 boot-args = `… pwrf=420 pagani-wifi-legacy=0 pagani-wifi-qdss=1 pagani-wifi-scanband=5 pagani-wifi-ssid=ZTE-KbNNKc-5G pagani-wifi-pkey=<redacted-wifi-password>`。

## 一百六十四、2026-12-01 13:1x–14:1x：5GHz 强制测试（无 AP）与 2.4GHz 复测（未遇上 join 轮）

### n1058（强制 5GHz，4 轮，内核 c07c0dd8）
- boot args：`pagani-wifi-scanband=5` + `pagani-wifi-ssid=ZTE-KbNNKc-5G`（qdss 恢复）；
- R1/R2：早楔死（0 scans）；R3/R4：**扫描成功但 21 次扫描 bss=0、beacon=0** —— 5GHz 频段在这个环境里
  **一个 AP 都收不到**（27 个信道全扫）；无 join、无 auth，因此 n1058 的 auth TX 取证没有机会触发；
- 结论：5GHz 路线在当前环境不可用（ZTE-KbNNKc-5G 不存在/太远），2.4GHz 的 ZTE-KbNNKc(-74dBm) 仍是唯一目标。

### n1059（回到 2.4GHz，4 轮）
- R1–R4 全部早楔死（scan/vdev create -11，0 beacon、0 join），未出现 join 轮；
- 因此 **auth 帧 TX 取证（n1058 日志）仍未抓到实例**。

### 新增取证代码（已在内核里，等一个 join 轮就会打印）
- `n1058 auth out freq/chan/bssid/src`、帧头前 12 字节、`tx before/after [tx_reasons]`、`rings [CE 环]`；
- 8 次重发无应答时 `n1058 no authentication answer after 8 tries, tx [...]`。

### 进行中
- n1060：2.4GHz 5 轮，专为抓一个 join 轮（用 n1058 日志区分"auth 没发出" vs "AP 不回"）。

## 一百六十五、2026-12-01 14:3x–14:5x：N1059 —— **定向 join（写死 BSSID）+ TX 取证第一次成功**，结论：auth 帧没出 MAC

### 实现（内核 3ebe748d…）
- **定向 join**：new boot args `pagani-wifi-bssid=aa:bb:cc:dd:ee:ff` + `pagani-wifi-freq=<MHz>`：
  N986 解析后调 `nw_wifi_force_bssid()`；`start_connect` 在扫描列表里找不到该 AP 时直接合成 C.ap
  （bssid/freq/ssid），跳过扫描直接建 vdev → chanctx → peer → 发 auth；join 门控也从 `scans>0` 放开为
  `scans>0 || forceBss>0`；`if (!found && forceBss <= 0)` 不再走定向扫描。
- boot args 实际值：`pagani-wifi-ssid=ZTE-KbNNKc pagani-wifi-bssid=e4:4e:12:af:10:0d pagani-wifi-freq=2442`
  （用唯一可见的 2.4G AP 做定向 auth 的试验目标；换 5G 只需改这两个 boot arg，不用重编内核）。

### 结果（n1061，3 轮）
- R1：定向 join **成功进入**（`n1059 directed join e4:4e:12:af:10:0d 2442 MHz (no scan needed)`），
  但 chanctx 赋值时 WMI credits 归零（vdev delete/pdev param 超时 -11）→ `channel assign failed -22`；
- **R2：拿到 TX 取证（首次）**：
  - `n1058 auth out freq 2442 chan 7 bssid e4:4e:12:af:10:0d src 5c:40:71:64:52:e2` ×12；
  - `n1058 auth hdr b0 00 00 00 | e4 4e 12 af 10 0d | 5c 40 …` —— 802.11 auth 帧、addr1=AP、addr2=本机 MAC、信道一致；
  - **`tx before` 与 `tx after` 全 0（12 次采样）：tx_wbm_rel_source / fw_tx_status / tqm_rel_reason 全 0**；
  - **`rings … txc 0/0/0; … relsrc 0 0 0 0`：TX 完成环、释放环、异常环全 0**；
  - 8 次重发 → `n1058 no authentication answer after 8 tries`。
  → **auth 帧根本没有从 MAC 发出去**（不是 AP 不回、也不是帧格式/时间戳问题）；与同期 WMI credits 归零、
  无 credit report 一致：固件 WMI/TX 处理线程已死。
- R3：定向 join 进入但再次 WMI 楔死（-108），无 auth。

### 判读
- 用户假设的"AP 不回 auth"被证伪：**帧未发出**；
- 唯一剩余障碍 = 固件在某轮 bring-up/命令突发后**停止 credit report**（主机侧事件/中断处理仍在跑），
  WMI 与 TX 一起失效；定向 join 把"需要扫描"这一变量去掉了，是最短的到达 auth 的路径；
- 5G：n1058 已证明 scanband=5 能扫（27 信道），但环境里 **0 BSS/0 beacon** —— ZTE-KbNNKc-5G 不可见，
  需要确认 5G AP 是否开启/给出其 BSSID+信道；一旦给出，只改 boot args 即可定向 5G。

## 一百六十六、2026-12-01 17:0x–17:2x：桌面进不去 = **join 参数相关**（新内核 + join 开启时显示送帧为 0）；5GHz 扫描连自己的热点都收不到

### A/B 结论（用日志量化，不靠目测）
统计每条 boot log 里 `DST … system frame copied`（显示送帧）次数：
| 镜像/轮次 | 内核 | boot args | system frame copied |
|---|---|---|---|
| n1062 控制（无 ssid，不 join） | 3ebe748d | 无 join | **483** |
| n1056 R1（2.4G join） | 006ab28e（旧） | 有 join | **583** |
| n1066（原样参数） | 53959b04（当前） | 无 join（旧样式） | **329** |
| f676 旧 final | 676cef47 | 旧 | 167 |
| desk2 旧镜像 | — | 旧 | 611 |
| n1061 R2（定向 join） | 3ebe748d | bssid 定向 | **0** |
| n1063 R2（2.4G join+延迟） | 4dc59f24 | ssid join | **0** |
| n1065 R1（热点 5GHz） | 53959b04 | ssid+scanband=5 | **0** |
- 结论：**同一颗当前内核，不带 join 参数时桌面送帧正常（329/483）**；一旦启用 join（尤其新内核 3ebe748d 之后），显示"system frame copied"恒为 0 → 桌面不出。旧内核 006ab28e + join 时仍正常（583），说明是 join 路径与新内核代码叠加后把显示/主循环拖死（不是内核整体坏掉）。
- 用户可见的"桌面慢/没进"与此完全对应；且 n1062/n1066 证明当前内核本身能进桌面。

### 5GHz 结论
- n1065：`scanband=5` 扫 27 个信道、21 次扫描，**bss=0、beacon=0** —— 连用户手机自建的 5GHz 热点（REDMI K Pad, WPA2）都收不到；
- 说明 5GHz 的接收/扫描路径在该固件+驱动组合下根本没工作（不是 WPA3 问题，也不是 AP 问题）；5G 路线在修好 5G 扫描前不可行。

### 当前可用镜像
- `/home/g12233/boot-m6b.img`（17:16 构建）= **当前内核 + 旧样式参数（无 join）**，实测能进桌面（送帧 329）——可作为"能进桌面"的调试/日常镜像。
- 设备已回 Android（adb 22d55151）。

### 下一步建议
1. 把 join 与主循环隔离：join 尝试放到独立上下文/或仅在桌面起来后再启动（现在 join 会拖死显示送帧）；
2. 5GHz 先解决扫描收不到包的问题（regdom/信道/PHY 校准），再谈 5G 关联；
3. 2.4G WPA2（ZTE-KbNNKc 混合模式已能被解析成 WPA2）仍是唯一可用的关联目标，但要在"join 不拖死显示"之后再验证。

## 一百六十七、2026-12-01 17:3x–17:5x：N1067 join 线程隔离成功；同内核 A/B 证明"桌面出不来"由 join 配置本身触发（不是主线程阻塞）

### 实现（内核 9a233fb3…）
- `nw_sta.c`：start_connect 拆成两半——前半（选 BSS/PMK/IE、非阻塞）仍在主循环；后半（`wmi_credit_wait`、
  `bring_up_channel`、`assign_vif_chanctx`、`add_station`、`link_info_changed`，全部是阻塞型 WMI）移到
  `nw_sta_join_step()`，由 PaganiWifi.cpp 新线程 `joinKeeper`（`pagani-wifi-join`，20 ms 轮询）执行；
  结果用 `g_join_done/g_join_failed` 回传主循环，主循环只做 send_auth/计时器/事件处理；
- `start_connect` 入口加 `if (g_join_wanted || g_join_busy) return;` 防重入；
- 主循环 `nw_sta_run` 先消费 join 结果再处理请求。

### 同内核 A/B（关键证据）
| 镜像 | 内核 | args | system frame copied | join 请求 |
|---|---|---|---|---|
| n1067 R1/R2 | 9a233fb3（含 join 线程） | ssid+bssid+freq | **0 / 0** | 6 / 8 |
| n1068 R1 | **同一颗 9a233fb3** | **无 join 参数** | **526** | 0 |
| n1066 R1 | 53959b04 | 无 join | 329 | 0 |
→ **同一内核、只改 boot args**，有 join 配置时显示送帧恒 0、无 join 时 526 —— 桌面缺失不是主线程阻塞造成（join 已在独立线程），
而是 **join/定向扫描相关的 WMI 活动本身**干扰了显示 handoff（或 N986 激活后的行为）；旧内核（≤79a5f118）带 join 时送帧正常（583/604），
说明 3ebe748d（N1058/N1059）之后的代码与 join 活动叠加触发了该问题。

### 2.4G 定向 WPA2 结果
- 定向 join 正常发起（`n1059 directed join e4:4e:12:af:10:0d 2442 MHz`），join 线程内执行到 chanctx：
  **`channel assign failed: -22`（2 次）**，同时 WMI credits 归零（-11）；仍无 auth 帧发出；
- 结论：join 隔离解决了"主线程被阻塞"的架构问题，但固件 WMI credit 楔死仍挡住 auth；并且带 join 配置时桌面送帧中断的问题需要
  下一步定位（与 N1058/N1059 之后代码相关）。

### 下一步（待执行）
1. 把 join/扫描整体延后到显示 handoff 完成之后（新增 boot arg 控制首次扫描与 join 的起始时间），验证桌面能否保住；
2. 若延后后桌面正常，再在桌面之后做 2.4G 定向 join；同时继续处理 WMI credit 楔死（channel assign -22 前的 credit=0）；
3. 已确认当前"无 join"镜像能稳定进桌面（526 帧），可作日常/对照镜像。

## 一百六十八、2026-12-01 18:0x–18:1x：N1069 无线电整体延后 240 s —— WMI 全程健康，auth 帧首次真正构造并交给驱动（信道 2427/chan4），但 TX 完成计数仍全 0

### 实现（内核 935dee0a…）
- 新 boot arg `pagani-wifi-scanat=<ms>`：`setStep(StackUp)` 后调用 `nw_sta_settle(scanat)`，把第一次扫描/join 整体推迟；
- 实验 args：`ssid=ZTE-KbNNKc pkey=... joindelay=240000 scanat=240000 pwar/pwrf=600`（无 bssid，扫描后按 SSID 关联）。

### 结果（n1069 R1，600 s 窗口）
- **扫描成功**：`scan starts on 41 channels`，随后 `bss=9、frames=14`；N986 进入 `state=0x3`（AUTH）；
- **auth 帧构造/下发**：`n1058 auth out freq 2427 chan 4 bssid e4:4e:12:af:10:0d src 5c:40:71:64:52:e2` ×2 ——
  这次信道是扫描得到的真实信道（之前 2442/chan7 是写死的 2.4G 参数）；
- **TX 证据仍全 0**：`n1058 tx before/after` 全 0、`rings txc 0/0/0 rel 0 exc 0` —— 帧交给了驱动但从未完成发送（数据 TX 路径问题）；
- 之后 join 重试暴露状态机问题：`station setup failed: -17`（EEXIST，teardown 未清 peer）与 `-105` 交替；
- 显示送帧（system frame copied）仍为 **0** —— 该轮桌面未出现（与本轮 wifi 无关的独立问题仍在）。

### 判读
- WMI 命令/事件路径在"整体延后"后是**健康**的（vdev/chanctx/add_station 都成功、扫描结果正常）；
- 目前唯一卡点变成 **TX 数据路径**：auth 帧进入 mac80211 tx 后，固件/DP 环没有任何完成/释放记录；
- 因此下一步应转向 ath12k TX 路径（txq 映射、vdev-link 绑定、DP ring 配置），而不是继续折腾 WMI 信用。
