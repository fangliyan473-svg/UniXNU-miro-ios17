# Redmi K80 Pro Wi-Fi 阶段总结（2026-11-23）

# Redmi K80 Pro（miro / SM8750）WCN7850 Wi-Fi 阶段性总结

日期：2026-11-23　平台：UniXNU（自研 XNU）跑 iPadOS 17.7.11　现象：PCIe0 链路 LTSSM 恒在 **Detect**，端点从不呈现终端，`wf=-306 e=-11 lt=257`。

---

## 一、一句话结论

**host 侧已经被逐条验证为"与工作机一致"，今天新增的证据把差异收窄到「模块上电时序」。**

Android 下模块是活的（`DEV_SOL` 高、上电后 **50 ms** 端点就枚举成功）；我们这边 `DEV_SOL` 整段 boot 恒为 0——**卡在自报错误状态**。也就是说：不是我们少写了哪个链路寄存器（写集已字节级对齐厂商），而是这块板在 XNU 下**没能让模块真正起来**。

---

## 二、今天新增的四条读数（N635–N638）

| 版本 | 改动 | 读数 | 判断 |
| --- | --- | --- | --- |
| N635 | 补 op13（小米15 loader）反汇编里我们从未写过的两组：`0xf166004``\|=2`、`0xf166000[9:0]=0x200`（PHY 参考时钟域）、`PARF 0x2c48``\|=9` | — | 参数：`pagani-wifi-tcsr=0` 可整组跳过 |
| N636 | 上机验证 | `wf=-306 e=-11 lt=257` | **与前十几版完全一致，链路状态一点没动** |
| N637 | 三处写回读 + PHY/PCS/DEV\_SOL 上屏（纯读） | `t201/2/09 b0 p86 n7/0 v=0` | 三处写**全部落地**（`0x200`、bit1、`0x2c48=0x09`）；PHY 128 条序列**回读 0 错**；`PCS_STATUS1=0x86`（ready）；`v=0`** = DEV\_****SOL 恒低** |
| 同版 | Android 侧对照（`/sys/kernel/debug/gpio`） | 见下表 | **Android 下 DEV\_****SOL 是高** |

### 引脚实测对照（同一颗模块，两套内核）

| 引脚 | 含义 | Android | XNU（我们） |
| --- | --- | --- | --- |
| `gpio16` | `wlan_en` | **out high** | 已驱动（`W=0/0/1`，N211） |
| `gpio203` | `dev_sol`（卡的生命迹象） | **in high** ← 模块活着 | **恒 0** ← 卡自报错误 |
| `gpio202` | `host_sol` | out low | 线与，卡把它顶高（N211 `H=1`） |
| `gpio102` | `perst` | out high | 释放后读 1（边沿真实） |
| `gpio103` | `clkreq` | in high | 卡主动拉低索要时钟（N211 `C=0/0`） |
| `gpio104` | `wake` | in high | — |
| `gpio18/19` | `sw_ctrl` / `wlan_sw_ctrl` | in low（`sw_ctrl` 被 BT 占用，`-22`） | 卡驱动为高 |

**关键**：`dev_sol` 在 Android 是 1、在我们这里是 0。按引脚定义，`dev_sol` 下降沿 = 设备报错；而我们实测这三根线的内部上下拉"压不动"，说明是卡在驱动它们——**卡主动报告自己状态不对**。

---

## 三、Android 侧的上电时序（dmesg，带时间戳）

```
2.40s  cnss 平台驱动 probe：给 8 条 rail 投票 + 应用引脚
       （sw_ctrl 引脚冲突 -22，"Failed to select sw_ctrl state"，不影响链路）
2.46s  cnss_pci 0000:01:00.0 出现，BAR 0 = 0x40400000
3.26s  枚举到 device id 0x110e（WCN7850 v2）
6.27s  MHI 才去加载 peach/amss20.bin（固件）
```

**链路是在上电后 \~****50 ms 就起来的，比固件加载早三秒多。** 这条排除了"必须先跑固件"的猜测：只要 rail + enable 到位，端点自己会出现。

---

## 四、Android 侧 rail 实测（`regulator_summary`）

`qcom,cnss-peach` 这个消费者在下列每条轨上都是 **enabled**：

| 轨 | 资源 | Android 实际 | 我们表里的 CPR 投票 |
| --- | --- | --- | --- |
| `vdd-wlan-aon` | `pm_v8d_s4` | enabled，876 mV | 974 |
| `vdd-wlan-dig` | `pm_v8f_s5` | enabled，500 mV | 954 |
| `vdd-wlan-rfa2` | `pm_v8g_s4` | enabled，1224 mV | 1316 |
| `vdd-wlan-rfa1` | `pm_v8f_s5` | enabled，1856 mV | 1866 |
| `vdd-wlan-io` / `io12` | `pm_v8f_s5` | enabled，1800 / 1200 mV | 同 |
| `vdd-wlan-ant-share` | `pm_v8g_s4` | enabled，1776 mV | 1800 |

注意：**Android 生效值比我们投票的 CPR 值低**（876 vs 974 等），说明电压值不是差异点，**enabled 才是**。

---

## 五、与 2026-11-15/17 结论合并后的「已排除项」

| 层 | 结论 | 依据 |
| --- | --- | --- |
| 命令库 / RPMh 通道 | 已打通 | N215 `db=0`（映射属性改 `kIOMapWriteCombineCache`） |
| CX/MX 投票 | 被 RSC 接受 | N216 `900` |
| 九路 VRM / 参考时钟 | 被接受、零拒绝 | N217 `800` |
| 上电时机（15 s vs 2.5 s） | 无影响 | N218/N219 |
| PHY 128 条序列 | 回读零错 | N210 `bad=0`、N637 `b0` |
| PARF / DBI / GCC 写集 | 与厂商 167 笔字节级一致 | 离线逐条核对 |
| PHY 数字侧 | `PCS_STATUS1=0x06/0x86`（ready）、未掉电位 | N206 / N637 `p86` |
| TCSR `tcsr_pcie_0_clkref_en` | Android 里是 **N（未使能）**，厂商驱动无 TCSR 资源 ⇒ 我们那笔写入**冗余** | Android 三次确认；N636 实测无变化 |
| Cesta 序列器 | 一步没执行，且不是前提（K90 绕开 Cesta 照样 90 ms 进 L0） | N248 + K90 记录 |
| `pagani-wifi-eq=0` | 无变化，关闭 | N209 |
| `PHY 0x440=0` | 两次硬复位，作废 | N207 |
| `/dev/mem`、`iomem=relaxed`、`pci-msm case 11` | 全部拿不到工作态快照 | 10.5 节 |

**唯一还没对齐的是：模块本身有没有真正上电。**

---

## 六、官方参考实现给出的硬条件

UniXNU 的 Wi-Fi 适配页（[https://unixnu.com/zh/porting/network](https://unixnu.com/zh/porting/network)）在 WCN7850 参考实现一节写得很明确：

> **「供电：六路 PMU 电源都需要 RPMh 的模式、电压和使能请求。缺少模式请求时有两路不上电，链路无法训练。」**

同一页的其他要点：

- PCIe0 训练到 **Gen2 x1**；参考实现的端点 ID 是 `17cb:1107`，我们是 `17cb:110e`（v2，需按 v2 的固件匹配）
- MSI 经 PCIe0 自己的 MSI 接收器送到 **SPI 141**
- 端点路径在阶段 5 及以上交给协议栈（MHI + 固件启动），所以「链路训练」必须在协议栈之前独立完成
- 固件放 `proprietary-files.txt`；board data / 校准数据另算

**「缺 mode 请求 → 两路不上电」这一条，正好对应我们 **`dev_sol=0`** 的现象。** 我们之前的 N212 读到 `mode=7 / in-regulation`，但那是 **bootloader 留下的状态**——N215 之前所有 VRM 指令都在 `cmdDb()` 入口就失败了，根本没发出去；现在通道通了，需要确认 **mode 这一路真的被重投**，而不是只看读回值。

---

## 七、下一步（全部纯软件，按成本递增）

### A. 一版把「模块到底有没有上电」一次打全（1 版镜像）

看板同屏给出：

1. 七路卡电源的 `en / mode / mV` 实读（不是 bootloader 留下的旧值，要在我们投完之后读）
2. 两路 PHY rail（`ldof1` / `ldog3` / `ldoi3` / `ldoi2`）状态
3. 32 kHz 睡眠时钟（PMK8550 `gpio3`，PPID `0x0ba`）的 `MODE 0x40` 与输出使能
4. `wlan_en` / `perst` / `dev_sol` 三根线的实时电平

判据：**全部与第四节的 Android 值一致、而 **`dev_sol`** 仍为 0** → 软件侧可以收工，责任在卡侧/板级。

### B. 若 mode 没落地

`cmd-db` 已通（N215），把 ARC 的档位资源名与 `HPM(7)` 逐一核对：参考实现强调"缺 mode 请求"会导致部分轨不上电，而读回值可能是 bootloader 残留，所以**必须以我们的请求被 RSC 接受为准**，不能以读回为准。

### C. 若 rail 与 enable 全对

查两件在 K90 记录里被明确点出的事：

- **32 kHz 睡眠时钟**：模块 PMU 起不来时 `dev_sol` 就是这个状态；
- **BT\_****EN 共存**：K90 的记录是「蓝牙必须在 Wi-Fi 上电之后启动，Wi-Fi 在线期间保留 BT\_EN」；本板 `BT_EN` 在 PM8550VE "F" 的 gpio3（PPID `0x58a`），目前我们完全没碰。

### D. 定向对齐时序

Android 是 `2.40s 上电 → 2.46s 枚举`。把我们驱动的 `rails → sleep clock → wlan_en → perst` 各步时间戳打出来，与这条 50 ms 的链路对齐；若某一步我们比它慢一个数量级，先修那个。

---

## 八、明确不再做的事

| 项 | 原因 |
| --- | --- |
| 拆机逐点测量（卡侧 REFCLK 差分、RX 对上的 detect 脉冲、模块互换） | 用户明确"划不来"，已搁置 |
| EPSS 直写调 CPU 频率 | `0x17d91000` 不在 stage-2 映射，只读即 data abort |
| Cesta 序列器 | 实测没执行，且不是链路前提 |
| `PHY 0x440=0` | 两次硬复位 |
| TCSR `clkref_en` 类写入 | Android 侧为 N，已证冗余 |
| `/dev/mem` / `iomem=relaxed` / `pci-msm case 11` | 全部拿不到工作态快照 |

---

## 九、复现与观测

```
cd ~/UniXNU
UNIXNU_DEVICE=~/miroboard-26 ./unixnu kernel
./unixnu payload --unique-chip-id 4d49524f00000001 --kernel-arg panic_on_crash_disabled=1 \
  --gpu-addon ~/gpu-addon-run11.img \
  --owner-trust-cache out/miro/ipados-17.7.11-21H461/miro/tree/build/owner-trust.bundle \
  --data-ramdisk <workspace>/mac_bundle/owner-data-g8-phone-nosetup.dbr
./unixnu bootimg --uefi ~/mu/Mu-Silicium-main --target RELEASE \
  --dtb out/miro/ipados-17.7.11-21H461/miro/device-tree/hardware.dtb -o ~/boot.img
fastboot boot boot.img        # 只占内存，长按电源回 Android；禁止 flash
```

**命令行上限 1000 字节**，超了 `unixnu payload` 只打一行警告并静默丢弃新参数（当前 947 字节，贴上限，加参数前先算）。

看板（音量上键定格）：

- 第 10 行 `wf= e= lt= v=`：`wf` 到达的步骤（`306` = link up）、`e` 错误码（`-11` = 链路超时）、`lt` = `PARF 0x1b0 & 0x3ff`（`0x101` = 使能已置 + Detect，`0x11`** = L0 即成功**）、`v` = `DEV_SOL` 电平
- 第 6 行 `t<a>/<b>/<c> b<d> p<e> n<f>/<g>`：TCSR2 / `0x2c48` 回读、PHY 序列读回不符条数、PCS 状态、状态机调试字"见过/变过"的个数
- Android 侧对照命令：`su -c 'cat /sys/kernel/debug/gpio'`（先 `mount -t debugfs debugfs /sys/kernel/debug`）、`cat /sys/kernel/debug/regulator/regulator_summary`、`dmesg | grep -i cnss`

---

## 十、当前状态一句话

**host 侧写集、时钟、复位、PHY 配置、RPMh 投票全部有读数支撑地走通了；链路仍卡 Detect，而此刻唯一被证实与工作机不同的量是 **`DEV_SOL`**：Android 高、我们低。** 下一步是把"模块到底有没有上电"这件事一次性测清楚（第七节 A），它有明确的判据，且不需要拆机。

## 三、N644–N661：把「模块没上电」这条线彻底查完，并回 Android 做了对照

**先说结论：**SoC 侧每一个可查的点，都已经和两份「能跑通」的参照（K90 同 SoC 移植、Android 自己的驱动）逐条对上；故障点收敛到 PHY 的时钟输入侧——那路参考时钟没有到达，而它来自 SoC 之外。

### 1. 上电侧（N644–N651）：全部正常

32 kHz 睡眠时钟 \`S01/00/02/80 r2\`：MODE=func1、源=PMIC 的 32k、EN\_CTL 的 bit7 输出使能、当场打开。七路 rail \`E11-1111 M77-7777\`：en=1、mode=7（HPM）。BT\_EN（PM8550VE-F 的 gpio3，PPID 0x58a）\`MODE 01 + EN\_CTL 80\`，输出已使能。

上一版报的 \`r-5\` 是判据错误，不是引脚没开：\`pin\_on()\` 要求 \`0x44==2\`，那是 32 kHz 时钟脚的条件，BT\_EN 这脚故意写 0，所以永远返回 -5。已按「MODE=func1 + EN\_CTL bit7」重写判据。

\`dev\_sol\`（gpio203）补上拉后仍为 0 —— 模块在主动把这根线拉低，不是我们没上拉造成的读数假象。这条关掉了最后一个「可能是我们读错」的怀疑。完全关机再上电（真掉电）同样 \`v=0\`，排除「热重启残留状态」。

这一整段付出的代价是：看板心跳跑在定时器中断里，绝对不能调用会 map/alloc 的东西。有一版在第 4 行加了 PMIC 扫描（走 mapWindow），首帧就 panic（\`zalloc ... from interrupt disabled context\`）。之后的规矩是：bringup 线程读好写进全局数组，看板只读内存。

### 2. 时钟侧（N652–N659）：门全开，门后面没有时钟

PIPE 源扫速（每个源数 300 ms 内 LTSSM 的跳变）：\`X0=0 X1=0 X2=1 X3=0\`。四个源没有任何一个能让状态机走起来——连晶振源都只有 1 次跳变。这不是「在 Detect 里空转」，是控制器根本没被时钟驱动。

pipe 分支投票与 halt：\`0x52008\` bit4=1、\`0x6b054\` bit31=0，门是开的、没有 halt，强行再投也没有变化。PHY 参考时钟源 \`PARF 0x4c = 0x1019\`，bit12=1，即 PHY 从外部 pad 取参考时钟。TCSR \`0x0f204008 = 1\`（bit0 使能）、bit31=0（缓冲没 halt）——SoC 侧这道门也是开的。

把 \`0x4c\` 的 bit12 清掉改用内部源、并把这一步挪到状态机放行之前（N657）：\`X0\` 依然是 0。内部源也不行。

照 K90 的验收补上「六个时钟分支是否 halt」：\`K0\`，六个全在跑（slv\_axi、cfg\_ahb、aux、slv\_q2a、PHY-rchng、cnoc），aux RCG=\`0x001\`、rchng RCG=\`0x605\`，与 K90 完全一致。最后读 \`GPLL0\_MODE = 0xe0000005\`，bit31=1 已锁——K90 驱动里唯一的硬性前置条件也满足。

关键理解：CBCR 的 CLK\_OFF=0 只表示「门没关」，不表示「门后面有时钟」。所以 \`K0\` 和 \`X0=0\` 可以同时成立，而真正可信的是后者。

### 3. 回 Android 做对照（N660）：本机真值

手机有 KernelSU（\`su\` 就是 uid=0），debugfs 可挂载。拿到了本机设备树 \`pcie@1c00000\` 与 \`qcom,cnss-peach\` 的全部属性，三条结论：

① \`qcom,phy-sequence\` 共 128 条（每条是 offset/value/delay 三个字），与我们驱动的 \`kSequence\` 逐条比对，**0 处差异**。之前比的是 K90 的表，这次是这台手机自己的表——PHY 配置彻底排除。

② GCC regmap 第一行就是 \`000000: e0000005\`，与 XNU 侧读到的 GPLL0\_MODE 逐位相同。

③ 启动日志原文：**supply gdsc-core-vdd not found, using dummy regulator**。GDSC 的父电源在 Android 上同样是 dummy，不存在「我们没投 GDSC 供电」这一说。

另外两个事实：Android 自己的链路只跑 **Gen2 x1**（\`link\_width\_max: 2\`，实跑 \`current\_link\_width: 1\`），x2 从来不是这台机器实跑出来的宽度；从 assert PERST 到 PHY ready 只要 6 ms、到 link initialized 只要 16 ms，整个上电加训练 32 ms 完成——反过来说明参考时钟在 Android 上是常有的。

### 4. 一个真错误，已修复（N648 → N661）

把设备树里七路 supply 的 phandle 反查成 RPMh 真名：io=\`pm\_v8f\_l3\`、io12=\`pm\_v8f\_l2\`、aon=\`pm\_v8d\_s4\`、dig=\`pm\_v8f\_s5\`、rfa1=\`pm\_v8g\_s3\`、rfa2=\`pm\_v8i\_s7\`——六路与我们表里一致。唯独 vdd-wlan-ant-share 的 phandle \`0x41d\` 指向 **pmr\_nalojr\_l6**，即 PMR 这颗 PMIC 的 LDO6，RPMh 资源名就是 \`ldok6\`。

也就是说 \`pmr\_nalojr\_l6\` 从来不是乱码，它就是真名。而我们 N648 把它改成了 \`smpg4\` / \`pm\_v8g\_s4\`（phandle \`0x40b\`，不属于 WCN 节点命名的任何一路），N650 又给它发了使能——连续两版在给一条别人的 0.75 V 轨供电（读数是 \`e0m7 v752\`，不是 1776 mV）。

N661 已还原：\`ldok6\` / \`pmr\_nalojr\_l6\` / ppid 保留 \`0xfff\` 占位，并删掉两处按 \`0x6a4\` 走的特判。上机读数：\`E11-1111 M77-7777\`（第三位回到 \`-\`）、\`wf=-306\` 不变、桌面与灵动岛正常。

### 5. 现在的判断与下一步

SoC 侧清单——GDSC（core + PHY 都 PWR\_ON）、GPLL0、aux/rchng RCG、六分支、RSCC 投票、TCSR 参考时钟门、BCR 与 PHY BCR 成对脉冲、PHY 128 条序列、PHY start（0x444=3）、PHYSTATUS 清零、PARF 0x2c48——全部与参照一致。仍然 \`X0=0\`、\`LTSSM=0x01\`、\`CLKREQ#\` 恒低、\`DEV\_SOL=0\`。XNU 内部已经没有可查的代码。

断点只剩一处：PHY 需要的那路参考时钟没有到达。Android 上它一直有，说明硬件是好的，差的是「在 SoC 之外、由 Android 那边打开过的某个东西」——PMIC 的时钟输出，或外部时钟芯片的使能。

取证路径也已经摸清，下面这些不要再重复踩：\`/dev/mem\` 不可用（\`mknod\` 后读报 No such device or address）；vendor 的 \`pci-msm\` debugfs（\`base\_sel\` / \`wr\_offset\` / \`case=11\`）打印的基址是 0（\`parf: 0x0\`，读到 \`0x4000350\`），不可用；\`regmap/100000.clock-controller/registers\` 能读，但全量读取会触发总线错误让手机重启，只能读前几个地址。

**下次的入口**：从 Android 的 \`pci-msm-drv.ko\` 里反汇编出 \`pcie\_phy\_init\` 的完整写序列，重点比对 \`PARF 0x4c\` 周边、以及 PHY 的 \`0x400\`/\`0x444\` 之前那几步；另一条线是查这台机器上 PCIe 参考时钟的源（PMIC 的 CLK 输出还是外部时钟芯片），确认它在 XNU 下有没有被打开。

## 四、N662：把上一节写的入口走完——反汇编 Android 自己的 PCIe 驱动

上一节留下的入口是「从 \`pci-msm-drv.ko\` 反汇编出 PHY 初始化序列」。这一节把它走完了，结论是三个假设同时关闭。

### 1. 拿到模块并反汇编

\`/vendor/lib/modules/pci-msm-drv.ko\`，534 KB，**符号表完整**（\`adb pull\` 会被拒，\`/vendor\` 对 shell 不可读，要 \`su -c cp\` 到 \`/data/local/tmp\` 再拉）。整段 \`.text\`（0x19040 字节）反汇编后 30904 行，然后按立即数搜索我们关心的偏移。

### 2. 三个排除

**① Android 从不写 PARF 0x4c。**整个模块里 \`#0x4c\` 只出现一次，在 \`msm\_aer\_get\_device\_error\_info\` 里，那是 PCIe 配置空间的偏移，不是 PARF。也就是说参考时钟源寄存器保持 bootloader 留下的默认值 \`0x1019\`——和我们一致。

**② PHY 序列不是内联的立即数。**\`#0x444\`、\`#0x414\` 在整个模块里一次都没有出现。序列只能是从设备树 \`qcom,phy-sequence\` 读出来循环写的——和我们的做法完全相同，而那张表我们已经逐条比过，0 处差异。

**③ 序列里没有需要等待的步骤。**128 条记录的第三个字段（delay）全部为 0，所以我们没有丢掉任何延时。

### 3. 一个反证：Android 的 PCIe 时钟同样不走 clk 框架

\`clk\_summary\` 里 \`gcc\_pcie\_0\_\*\` 系列的 \`enable\_cnt\` 全是 0——**连把链路重新打开之后也是 0**（用驱动自己的 \`case 2\` 做的，日志明确写 \`link is already powered on\`）。说明 vendor 的 PCIe 时钟也是直接写 CBCR，不经过时钟框架，和我们一样。

同时确认我们的分支投票与 K90 相同：\`0x52008\` 投 \`0x6f\`（含 bit4 的 pipe），\`0x52000\` 投 bit11/12/19/20/22。

### 4. 顺带查了 K90 的 UEFI

\`iola1999/hackios-mu-silicium\` 的 \`k90-port\` 对比 \`main\`：9 个提交，内容全部是 annibale 平台包、合并 DTB、面板 1156×2510、framebuffer 分辨率、内存映射预留、BootShim 载荷契约、XnuLoader 复位路径。**没有任何 PCIe、PHY、WCN、GCC、regulator 的源码或配置改动。**

### 5. 结论

寄存器层面、写序列层面、时钟控制方式、投票位、PHY 表、UEFI 行为——我们与 Android 和 K90 已经**无法再区分**。K90 在同样的条件下能跑通，这台不能，剩下的只能是板级物理差异：K80 Pro 的 PCIe 参考时钟在物理上由哪个器件产生、经哪条路径送到 PHY。

在 Android 上它一直有（从 assert PERST 到 PHY ready 只要 6 ms），在 XNU 下它就是不来，而 SoC 侧所有门都已经被读数证明是开的。这条已经不是软件能查清的了，往下的路是看这块板的 PCIe 时钟链路（原理图或测试点），或者先转向别的线。

**复现这轮检查的工具链**：WSL 里 \`llvm-objdump\`、\`aarch64-linux-gnu-objdump\`、\`capstone 5.0.7\` 都可用。看单个函数用 \`--start-address\`/\`--stop-address\`；查写操作直接搜立即数，例如 \`grep -nE "#0x(4c|444|414|2c48)\\b" dis\_all.txt\`。


---

# 2026-11-26：协议栈已进内核并跑起来；复位点定位方法

## 一、当前结论（一句话）

ath12k 协议栈（Ath12kWifi）已经**编进内核并成功启动**（面板 `wf=601 e=0`），MHI 固件启动、SID/SMMU、BAR 映射、MSI 都已打通；
剩余问题只有一个：**栈启动后约 30–60 秒出现一次 PS_HOLD 类复位**。持久日志已打通，下一次复位即可看到栈内部最后几行。

## 二、读日志的方法（跨复位持久日志，重点）

ramoops 日志在复位后丢失，所以日志写到 **unixnu 分区末尾的 UFS 日志窗口**：

### 1. 内核侧（已经实现，无需再改）
- 启动参数 `sheng-log=1`：让 NativeUfs 打开日志窗口（boot 参数里必须带）；
- `PaganiWifi.cpp` 的 `trace()` 与 `pLog()`（栈的日志出口）都会调用驱动内自建的写入器 `ufsLogAppend()`（N848/N849）：
  - 直接调用内核已有的 `native_ufs_log_open / native_ufs_log_write / native_ufs_log_sync`；
  - 每条 `[wifi]` 文本按 4 KiB 块写入窗口块 1 之后，块 0 是头部 `PWLOG001 first=<lba> blocks=<n>`；
  - 每秒 `native_ufs_log_sync()` 落盘一次，**复位后数据仍在**。

### 2. 主机侧读回（在 Android 下用 root 读原始分区）
```bash
ADB='C:/Users/G12233/AppData/Local/PreloadTool/1.0_ecbb90591e3d/adb.exe'
sectors=$("$ADB" shell 'su -c "blockdev --getsz /dev/block/by-name/unixnu"' | tr -d '\r')
skip=$(( sectors / 8 - 8192 ))          # 日志窗口 = unixnu 最后 32 MiB（8192 块 × 4096 B）
"$ADB" exec-out su -c "dd if=/dev/block/by-name/unixnu bs=4096 skip=$skip count=8192 2>/dev/null" > ufslog.bin
head -c 16 ufslog.bin | od -c
grep -a -o 'PWLOG001[^[:cntrl:]]*' ufslog.bin | head -3
grep -a -o '\[wifi\][[:print:]]*' ufslog.bin | tail -60
```
实测：窗口 `first=64033536 blocks=8192`（≈32 MiB），一次复位后能读回 **71 条** `[wifi]` 记录。

### 3. 备用读法（recovery ADB，不依赖本驱动）
项目里已有 `~/pagani-ref/scripts/read-recovery-ufslog.py`（读同样的 32 MiB 窗口），
解码工具 `~/sheng/scripts/read-sheng-log.py --decode log.bin --out DIR`。

### 4. 当日日志末尾示例（N873 复位前最后几行）
```
[wifi] guard stack
[wifi] firmware amss.bin rc=0 bytes=6930496 from=/private/var/ngpu/firmware/wlan/peach/amss20.bin
（到此为止 → 复位）
```

## 三、Wi-Fi 修复阶段表

| 阶段 | 编号 | 内容 | 结果 |
| --- | --- | --- | --- |
| 内核集成 | N825 起 | `scripts/build-pagani-stack.py` 按 `Ath12kWifi/tools/sources.txt` 的 54 个源文件编成 `libPaganiWifiStack.a`，`-force_load` 进内核 | 链接通过，镜像 97.4 MB |
| 链接修复 | — | 目标文件同名冲突（`ath12k/wmi.c` vs `wifi7/wmi.c`，加前缀）；`sock_release` 与内核符号冲突 | 链接通过 |
| 符号冲突根治 | N830 | 栈的 Linux 风格 `sock_release` 改名 `lx_sock_release`，头文件宏重定向 | 消除 `_socket_lock` data abort |
| BAR 映射 | N828 | BAR0 由 128 KiB 扩到完整 2 MiB（ath12k 经 window 寄存器访问高偏移） | 寄存器访问不再越界 |
| 启动顺序 | N826 | `pagani-wifi>=6` 时跳过阶段5 的 MHI 预启动，由栈自己 power-up + MHI boot | 不再重复启动卡片 |
| 链路门控 | N831/N841 | 每次 BAR 访问先读主机侧链路位：链路 down 拒绝；down→up 立即修 BAR0/decode | 消除"写到未声明窗口→SoC 复位" |
| 门铃静默窗 | N834/N835/N837/N838 | 写 BHI 门铃（bhi+0x18）后 3.5 s 内屏蔽读/写，窗口结束先修 BAR0 再放行；`pagani-wifi-blackoutms` 可调 | 阶段5 的 quiet window 移植进栈 |
| 分层定位 | N842–N847 | `pagani-wifi-cp=N` 在 `lx_pump`/`nw_wifi_step` 插检查点 panic；`pagani-wifi-stackpanic=N` 第 N 轮 panic | 证明 `nw_wifi_start` 安全；复位在主循环开始前后 |
| 持久日志 | N848/N849 | 驱动自建 UFS 日志写入器，`trace()`/`pLog()` 全部落盘 | **复位后仍可读**（关键工具） |

## 四、下一步

1. 用 N874 复现复位 → 读回日志 → 看栈内部 `[wifi] athN ...` 的最后几行，定位到 MHI/QRTR/WMI 的具体调用；
2. 若停在 MHI 门铃/固件下载：对照 `wcn/hackios-mhi/`（同芯片可用实现）核对 power-up、MHI reset 时序与 DMA 窗口；
3. 若已进入 WMI：检查 QRTR/QMI 握手与固件（`amss20.bin`、`bdwlan.elf`、`regdb.bin`、`tmel_peach_20.elf`、`aux_ucode20.elf`、`phy_ucode20.elf` 均已从 Data seed 读出）；
4. 调试参数速查：`pagani-wifi-log=7`、`pagani-wifi-cp=N`、`pagani-wifi-stackpanic=N`、`pagani-wifi-blackoutms=N`。


## 2026-11-26 下午补记

- **`wf=2 → 重启` 已解决**：每次启动重写 Data 种子（大量 UFS 写）会干扰阶段 3 上电时序。加 `sheng-data-persist=2` 后，
  栈正常启动（面板 `wf=601 e=0`）。
- 复位仍在：栈启动后 30–60 秒一次。已把复位范围缩到 `ath12k_wifi7_pci_init → ath12k_pci_power_up` 内部。
- **延时验证（N881/N882）**：在 power_up 的三处（sw_reset 后、msi_enable 后、mhi_start 前）分别插入 5 ms / 200 ms 延时，
  **仍然复位** → 复位不是简单的"访问太快"，下一步应在 `mhi_start` 内部（BHI 门铃 → BHIe 传输之间、MHI 上下文/EV 环）继续细分。
- 参数：`pagani-wifi-pwrdelay=<ms>`（N881 起可用）、`sheng-data-persist=2`（不再重写种子）。
- 持久日志：机制可用（`sheng-log=1` + 驱动自建 writer），但会写 unixnu 分区尾部（有碰种子的风险）；要用请改写到 export 区。


## 2026-11-26 深夜 / 11-27 凌晨：复位点钉死到 BHI 门铃

### 一、分层检查点结果（`pagani-wifi-cp=N`，panic 屏读回）

| 检查点 | 位置 | 结果 |
| --- | --- | --- |
| 20 | `mhi_prepare_for_power_up` 之前 | ✅ panic，安全 |
| 21 | `mhi_prepare_for_power_up` 之后 | ✅ panic，安全（MHI 初始化、上下文编程都没问题） |
| 22 | 写 BHI 门铃 `IMGTXDB` 之前 | ✅ panic，安全 |
| 23 | 写 BHI 门铃之后 | ❌ **没有 panic → 黑屏重启** |

**结论：复位就发生在"写 BHI 门铃 `IMGTXDB`"这一行（或紧随其后），卡片重启 PCIe 核心的那一刻。**

### 二、门铃前三要素实测（panic 打印）

```
stack checkpoint 22 round 0 stage 1 img 00000000 c0800000 size 00080000 db 00000000
```

- SBL 地址 = `0xc0800000`（在 gDma 32 位窗口 `0xc0000000–0xc3000000` 内、对齐）✅
- SBL 大小 = `0x80000`（512 KiB）
- 门铃值 = `0x00000000`（正常 session id）✅

### 三、已排除项
- ❌ 访问太快：N881/N882 在 power_up 三处加 5 ms / 200 ms 延时，仍复位
- ❌ 门铃前 BAR 丢失：N890 在门铃写前强制 `mhiLinkCheck`（修 BAR0/decode），仍复位
- ❌ Data 种子干扰：已由 `sheng-data-persist=2` 修复（栈能正常到 `wf=601`）
- ❌ 门铃值/地址错误：见上，均正常

### 四、剩余唯一高价值怀疑：**SBL 大小 `0x80000` 是否等于真实 SBL 长度**
该值来自 MHI 核心的 `mhi_buf->len`；WCN7850 的 fbc 下载路径里应等于 `amss.bin` 中 SBL 段的 `p_filesz`。
若不一致，卡片按错误长度取 SBL → 启动失败 → 复位。

### 五、下一步（下次开工）
1. 把**阶段5（`pagani-wifi=5`，已知成功的自举路径）**的 SBL 参数上屏：
   `load.layout.sbl_size`、`load.sbl_bus`（注意用唯一插入点，`pagani_wifi_diag_set(14, int32_t(gBar.size));` 附近）；
2. 与 `0x80000 / 0xc0800000` 对比：
   - 不同 → 修栈的 SBL 大小来源（用 amss.bin 首个可加载段 `p_filesz`），基本就是根因；
   - 相同 → 转 BHIe/fbc 下载模式与 MHI 通道/事件环配置。

### 六、当前可用的调试参数与状态
- `pagani-wifi=6`、`pagani-wifi-past-link=1`、`sheng-data-persist=2`（**正确配置，923 字节**）
- `pagani-wifi-cp=N`（检查点 panic：20/21/22/23 = MHI 启动路径；0..14 = lx_pump/nw_wifi_step）
- `pagani-wifi-stackpanic=N`（第 N 轮 pump panic）
- `pagani-wifi-pwrdelay=<ms>`（power_up 三处延时）
- 镜像：`~/boot894.img`（已 staged 到 `Desktop\fbstock\boot.img`）
- 持久日志：`sheng-log=1` + 驱动自建 writer（写 unixnu 尾部有碰种子风险，正式用请改 export 区）

---

# 2026-11-27 凌晨：门铃打通，固件跑起来了（N891–N901）

## 一、一句话

**PCIe 链路、MHI 引导、固件启动、QMI 通道全部打通**：卡片第一次在 XNU 下把 AMSS 跑起来并自报版本，看板 `wf=602 e=0`。
现在唯一的失败点收窄到**芯片内部的 LDO 链/PMM 上电握手**（固件自己的断言 `wal_pm_wmac_assert_phy_off`），不再有任何 SoC 侧可疑项。

## 二、根因：门铃后第一拍状态读是假错误（N891–N893）

`mhi_fw_load_bhi` 写 `BHI_IMGTXDB` 后立刻读 `BHI_STATUS`；而我们的 blackout（门铃后 3.5 s 屏蔽 BAR 访问）让 `readl` 返回 `0xffffffff`，
`0xffffffff & BHI_STATUS_MASK(31:30) = 3 = BHI_STATUS_ERROR` → 栈打印 `Image transfer failed` → `-EIO` → 门铃永远走不过去。
（之前表现为“门铃后 SoC 复位”，本质是同一条路径。）

三处改动：

| 编号 | 改动 | 文件 |
| --- | --- | --- |
| N891 | 读侧钩子 `lx_mmio_read_trace`；门铃起每次 BAR 访问写持久日志并强制落盘（预算 128 条） | `shim/include/lx.h`、`lx_rt.c`、`PaganiWifi.cpp` |
| N892 | **blackout 期间 `readl` 返回 0 而不是 0xffffffff**；`nw_mhi.c` `timeout_ms` 2 s→6 s；trace 只记真实访问 + 3 条被拦 | 同上 + `src/nw_mhi.c` |
| N893 | 栈看门狗 2 s→15 s（6 s 的 MHI 等待不再被误判成 hang） | `PaganiWifi.cpp` |

上机结果：**`wf=602 e=0`，`mhi: contexts programmed`，固件自报 `fw_version 0x100b802f` / `WLAN.GNG.1.0.c2-00047-QCAG`（2026-06-23）**，QMI 与固件对话成功。

## 三、被排除的四条线 + 一条真问题（都是这轮亲手验的）

| 编号 | 假设 | 结论 |
| --- | --- | --- |
| N888/N889 | SBL 大小 `0x80000` 不对 | **排除**：`amss20.bin` 在 0x80000 处正好是第二个 ELF 头，phdr 覆盖到 0x2e630 |
| N894/N898 | aux_uc 没加载/格式不对 | **排除**：固件 `fw_caps = 0xF`，bit6(`CNSS_AUX_UC_SUPPORT_V01`)=0，它**不支持** aux_uc；按能力位门控后 `err 90` 消失、断言不变 |
| N894 | tme-lite 被拒（err 83）是问题 | **排除**：厂商 cnss2 在能正常工作的 Android 上同样打 `TME patch information request failed, result: 1, err: 83` |
| N895 | M3 镜像带 ELF 头 | **真问题，已修**：剥出 PT_LOAD（`0x44000`=278528 B）后固件少了两条 PCSS 断言 |
| N899 | BDF 变体用错 | **是差异，但不是根因**：厂商用 `peach/bd_o11u.elf`(125368, HW_XPA:1)，我们原用通用 `bdwlan.elf`(125288)；换对后断言不变，但种子已做干净 |

## 四、种子重建（Mac 侧，一次性）

payload 里原来的 `scratch-data.img` 是 g10 种子（6,521,200 B）。真正的 Data 种子工具在 `I:\miro-seed`（macOS，hdiutil）：

- `prepare-miro-data.py`：从 OS dmg 重建整棵 `private/var` + 拷 `fw-peach/` 到 `ngpu/firmware/wlan`；
- 本次只换一个文件，用了 `work/swap-bdf.py`（解包 DBRDISK1 → 挂载 → 覆盖 `ngpu/firmware/wlan/bdwlan.elf` → 重打包），19 秒；
- 产物 `out-g11/owner-data-g11.dbr`（6,754,720 B，sha256 `95cc94bf…`，卷 UUID 不变 `3F48B01C-…`）。

注意：Mac 侧必须把临时 raw 放在**本地 APFS**（共享盘是 ExFAT noowners，稀疏/`SEEK_DATA` 不可靠），且要 `env -u PYTHONPATH -u NODE_OPTIONS …` 否则 `os.chown` 被沙箱拦。

## 五、RDDM 原始转储落盘（N900/N901，新工具）

固件断言后进 RDDM。之前驱动只做 ASCII 扫描（且 `kLogDump` 没开，导出从未执行）。现在：

- `rddmExport()` 在 `MHI_CB_EE_RDDM` 时把**原始 RDDM 写进 NativeUfs 的 export 区**（日志窗正下方 256 MiB，`native_ufs_export_write`），先写 `RDDMDMP1 bytes=<n> blocks=<n>` 头；
- **教训（N901）**：`native_ufs_export_write(rel, blocks, src)` 一次搬 `blocks×4096` 字节，第一版把 128 字节栈字符串当 1 个块传进去 → `Kernel data abort`（pc 0xfffffff00c1ac378）。header 也必须用整块 4096 缓冲。
- 主机侧读法：`export 区起点 = 分区4K块数 − 8192(日志窗) − 65536(export 区)`，`dd bs=4096 count=4096` 即可；脚本 `_wifi/read_rddm.sh`，解析 `_wifi/parse_rddm.py`。

抓到的东西：`SHEXR001` 归档 7,865,125 B = `table.bin` + 15×512 KiB，覆盖 **0xc0080000–0xc0800000**。

## 六、固件断言前在等什么（RDDM 里读出来的检查表）

| 检查函数 | 轮询的硬件字段 |
| --- | --- |
| `whal_wmac_enable_chain_ldo_v2` | `PMM_TOP_MSIP_CONFIG/LEVEL2_MSIP_CH01_TXRX_READY`、`…RFA_CH01…`、`…MSIP_CH23…`、`…RFA_CH23…` |
| `whal_wmac_fw_assisted_sleep_pmm_wlan_seq_dmac_pwr_check___RAM` | `WCORE_DMAC_GDSCR/PWR_ON` |
| `whal_wmac_phy_off_check___RAM` | `WFSS_PMM_R2_WLAN0_STATUS_REG1/H2S_GRANT_ISSUED`、`WLAN1/…` |
| `whal_wmac_h2s_grant_check___RAM` | 同上（H2S grant） |
| `whal_wmac_check_mac_idle___RAM` | `PMAC_RRI_R1_ERR_INT_STATUS/SW_TRIG_REININT_DONE` |

⇒ 固件的顺序是「打开片内 LDO 链 → 等 PMM 的四条 LEVEL2 `*_TXRX_READY` → 等 `WCORE_DMAC_GDSCR/PWR_ON` → H2S grant → MAC idle」，
它卡在**LDO 链打开之后 READY 一直不来**，最后 `wal_pm_wmac_assert_phy_off` + `AUX FATAL error: 0`。

另外两条静态搜索的负结果（省得重复）：

- 这些 `BLOCK/REGISTER/FIELD` 名字在 `amss20.bin` 里**没有任何地址引用**（绝对/段内相对/MOVW+MOVT 三种编码都扫过，全 0），它们是**崩溃转储用的注记名表**；
- `cnss2.ko` / `qca_cld3_peach.ko` 里**没有** `WCSS_*`/`PMM_TOP_*` 这类名字——纯固件内部。

## 七、当前状态与镜像

- 启动参数不变（`pagani-wifi=6`、`pagani-wifi-past-link=1`、`sheng-data-persist=2`，约 923 B，上限 1000 B）；
- 最近一版：`~/boot900.img`（99,065,856 B，kernel sha `bf0d9394…`，含 g11 种子 + 正确 BDF + RDDM 导出），已 stage 到 `Desktop\fbstock\boot.img`；
- 驱动备份：`PaganiWifi.cpp.before-n891/n892/n893/n900/n901`、`lx.h.before-n891/892`、`lx_rt.c.before-n891/892`、`qmi.c.before-n894/895/897/898`；
- adb 小坑：`%TEMP%\adb.log` 写不进去时 adb server 起不来，把 `TMP`/`TEMP` 指到 `default-workspace\_tmp` 即可。

## 八、下一步（按顺序）

1. **查 `LEVEL2_*_TXRX_READY` 的寄存器地址**：固件用 `BLOCK/REGISTER/FIELD` 三段式命名，寄存器数据库在 rodata 里；拿到地址后先看它们是否在 BAR0（已映射 2 MiB）窗口内，若可读就做一个纯读探针，在 `mode CALIBRATION` 前后各读一次，直接看是哪一位不动；
2. 若不可读：改从固件的检查代码反查掩码/期望值（断言前那几张检查表的字符串池在 RDDM 的 `seg02+0x119200` 一带，代码引用它们的邻近位置就是检查函数）；
3. 并行一条：`whal_wmac_enable_chain_ldo_v2` 是“打开片内 LDO 链”，它的输入是 `VDDA_RFA_1P9/1P3/0P9`、`VDDA_PCIE_1P2/0P9`——对照 DT `qcom,pmu_vreg_map`（`s5f/s3g/s7i/s4d`），确认这几路在我们的 rail 表里不仅“已使能”，而且**模式是 HPM、电压在窗口内**；
4. 每次复位后固定动作：`_wifi/read_rddm.sh` 拉 export 区 → `parse_rddm.py` 解段 → 看检查表里哪一项的 READY/grant 位是 0。


### 2026-11-27 上午补记：寄存器地址追寻的两条负结果 + 厂商侧新对照点

**1. 静态找 `LEVEL2_*_TXRX_READY` 的地址：三条路都堵死**

- 这些 `BLOCK/REGISTER/FIELD` 名字在 `amss20.bin` 里没有任何地址引用（绝对 VA、段内相对、Thumb-2 `MOVW/MOVT` 三种编码全 0 命中）；
- RDDM 抓下来后确认它们是**成组的检查项字符串池**（`seg02+0x119200` 一带），同组第一个成员是检查函数名（`whal_wmac_enable_chain_ldo_v2`、`whal_wmac_phy_off_check___RAM` …），但池里**没有** `{地址, 掩码}` 表；
- RDDM 里也找不到 `{代码地址, 名字}` 形式的符号表（扫描 0xc0080000–0xc0800000 无命中），所以没法直接给检查函数定位。

**2. 厂商的 PMU vreg 路径（cnss2.ko）**

- 有一张 48 字节/项的表，每项 `{name, …, f20, f24, f28, f2c}`，逐项打 `FW_PMU Data: %s %d %d %d %d`（引用点 `.text 0x26aec`），随后对 rail 调 `cnss_vreg_on_single`；
- 底层走 **AOP/TCS**（`TCS CMD not configured for IPA Vreg enable`、`AOP interface / OL CPR Vreg not configured`），配的仍是 `s5f/s3g/s7i/s4d` 四路 host 轨——我们已经在投，机制不同但效果等价。

**3. Android 侧新增两个可比对的口子（`/sys/kernel/debug/cnss/`）**

```
State: 0x106f26107 (QMI_WLFW_CONNECTED | FW_MEM_READY | FW_READY | DRIVER_PROBED | COEX_CONNECTED |
       IMS_CONNECTED | COLD_BOOT_CAL_DONE | DMS_CONNECTED | DAEMON_CONNECTED | PCI PROBE DONE |
       DRIVER REGISTERED | FS READY | DRIVER REGISTERED | SOL GPIO REGISTERED)
Host SOL: 0        Dev SOL: 1

pin_connect_result:
  FW power pin result: 0001
  FW PHY IO pin result: 0000      ← 工作状态下也是 0，不能当失败判据
  FW RF pin result: 490af89
  Host pin result: 00ff
```

⇒ 工作状态是 `Dev SOL = 1`、`COLD_BOOT_CAL_DONE` 已置位。我们这边下一步至少要把 `Dev SOL` 在同一时刻读出来比较；`pin_connect_result` 说明「PHY IO pin = 0」在正常机器上也成立，别拿它当判据。

**下一步（新一轮）**

1. 在 XNU 侧把 `Dev SOL`（gpio203）在 `mode CALIBRATION` 前后各读一次，与 Android 的 `Dev SOL=1` 对齐；
2. 若 `Dev SOL` 仍为 0 → 回到模块 PMU/电源域（chip 侧），而不是 host 轨；
3. 若 `Dev SOL=1` → 说明固件活着但片内 LDO 链没起来，去查 `VDDA_RFA_1P9/1P3/0P9`、`VDDA_PCIE_1P2/0P9` 的实际电压（SPMI 读回），特别确认 `s7i`（UFS 共享）在那一刻的电平；
4. 静态那条线暂时封存：`BLOCK/REGISTER/FIELD` 是运行时按字符串解析的，没有静态地址表。


### 2026-11-27 上午（二）：dev_sol / rails 探针 + QMI 载荷对齐（N902–N904）

**1. `dev_sol`：模块是活的**

在 `nw_peach_cold_boot` 的三个时刻读 gpio203（N902）：

```
[wifi] dev_sol before cal mode = 1 raw=0x1      ← 与 Android 的 Dev SOL=1 一致
[wifi] dev_sol after cal mode  = 0 raw=0x0      ← 固件断言之后才掉
```

⇒ 「模块 PMU 从没起来 / dev_sol 恒 0」这条持续多日的假设**作废**：固件把模块拉起来之后它是活的，是 `mode` 请求触发的固件断言把它打死。

**2. rails：请求前后一模一样**

同一时刻读七路 rail（N903，`pagani_wifi_pmic_probe`；N904 修了 en/mode 字符串的下标 bug）：

```
[wifi] rails before cal mode E1111111 M7777777 mV=1800,1200,1800,974,954,1970,1200
[wifi] rails after  cal mode E1111111 M7777777 mV=1800,1200,1800,974,954,1970,1200
```

⇒ 七路**全部使能、全部 HPM(mode 7)、全部在目标电压**，且 `mode` 请求前后完全一致。**供电不是差异点**。

**3. 跳过标定路径也无效（`pagani-wifi-cbc=0`）**

关掉自定义的 cold-boot 标定（`cal report` + `mode 7`），走标准 `WLAN_INI → WLAN_CFG → mode NORMAL`：**同样断言**。
注意 `mode 0` 是 `ATH12K_FIRMWARE_MODE_NORMAL`（`core.h` 枚举首项），不是 OFF。⇒ 与标定路径无关，是「进入工作模式时给 PHY 上电」这一段本身失败。

**4. QMI 载荷与厂商逐项对齐（INI / CFG / mode）**

| 消息 | 厂商（cnss2.ko 反汇编 / wlan_firmware_service.ko 元素表） | 我们 | 结论 |
| --- | --- | --- | --- |
| WLAN INI | msg id **0x2F**、max len 4、请求体 2 字节 `{valid=1, value}`（`cnss_wlfw_ini_send_sync` @0x2e530） | `ATH12K_QMI_WLANFW_WLAN_INI_REQ_V01 = 0x002F`，`{enable_fwlog_valid, enable_fwlog}` | 一致 |
| WLAN mode | msg id **0x22**、max len 0x1A、`req.mode` 偏移 0（`cnss_wlfw_wlan_mode_send_sync` @0x2cf58） | `QMI_WLANFW_WLAN_MODE_REQ_V01 = 0x0022`，`{mode, hw_debug_valid, hw_debug}` | 一致 |
| WLAN cfg | msg id **0x23**，TLV 0x10..0x18（含 17 字节 string、多个变长结构数组） | `QMI_WLANFW_WLAN_CFG_REQ_V01 = 0x0023`，同一套 TLV | 一致 |

⇒ QMI 载荷层面**已无法与厂商区分**。

**5. 结论与剩下的两个疑点**

host 侧清单（链路、MHI、固件启动、QMI host/target cap、BDF/M3、INI/CFG/mode 载荷、七路供电、dev_sol）**全部与工作机一致**。
固件断言那一刻：链路在、供电在、模块活着、QMI 全通，失败的是**芯片内部**的 LDO 链/PMM 握手（`wal_pm_wmac_assert_phy_off`，等 `PMM_TOP_MSIP_CONFIG/LEVEL2_*_TXRX_READY`、`WCORE_DMAC_GDSCR/PWR_ON`）。

剩两个疑点：

1. **芯片自己的参考时钟**：断言等的是 `LEVEL2_*_AUXPLL_READY`，PLL 锁定必须有参考源（模块 76.8 MHz 晶振，N663 那笔 `+4` 使能）；host 只能间接看 `clkreq`/`dev_sol`，无法直接量。
2. **厂商的 AOP/TCS 供电路径**：cnss2 用 AOP/TCS 命令开这四路 SMPS（`TCS CMD not configured for IPA Vreg enable`、`AOP interface / OL CPR Vreg not configured`），我们用 RPMh 静态投票；读回都是 en=1/mode=7/电压对，但可能还差一条只有 TCS 才发的「LDO 链输入使能」。


### 2026-11-27 上午（三）：厂商 AOP/TCS 路径解到哪一步

`cnss2.ko` 里这条路径的骨架已还原：

| 符号 | 地址 | 作用 |
| --- | --- | --- |
| `cnss_vreg_list` | `.data` 672 B | 静态 rail 表（每项含 name/resource/电压/mode） |
| `cnss_get_tcs_info` | `0x25cec` | 从 DT 取 TCS 命令数据地址（失败时打 `Failed to find proper TCS CMD data address`） |
| `cnss_vreg_on_type` / `_off_type` | `0x233fc` / `0x23788` | 按 type 组装 TCS 命令（`tcs_cmd`）并提交 |
| `cnss_aop_set_vreg_param` | `0x26ecc` | 把 rail 名与参数格式化成 64 字节文本消息，走 `cnss_aop_send_msg` |
| `cnss_aop_send_msg` | `0x26674` | AOP mailbox（日志 `Sending AOP Mbox msg: %s` / `Sending AOP QMP msg: %s`） |
| `cnss_aop_interface_init` | `0x261a8` | 建 AOP 通道 |

也就是说厂商是 **TCS 命令表 + AOP/QMP 文本消息** 双通道；我们是 **RPMh cmd-db 静态投票**（`db=0`、RSC 接受）。两者最终都写 RSC，读回一致。

**DT 的 `qcom,pmu_vreg_map`（芯片内部 vreg ↔ host SMPS）**：

```
VDDD_AON_0P9→s5f  VDDA_RFA_1P9→s3g  VDDA_RFA_1P3→s7i  VDDA_RFA_0P9→s5f
VDDD_WLMX_0P9→s4d  VDDD_WLCX_0P9→s5f  VDDD_BTCX_0P9→s5f  VDDD_BTCMX_0P9→s5f
VDDA_PCIE_1P2→s7i  VDDA_PCIE_0P9→s7i
```

四条 SMPS 在我们的七路投票里覆盖了三条（dig=s5f、rfa1=s3g、aon=s4d），`s7i` 不投但我们和 Android 都确认它在跑：
Android `regulator_summary` 实测 **`pm_v8i_s7`: use=3、opmode=fast、1224 mV**（min 1224 / max 1340）。

**结论**：host 侧供电机制上的差异只剩「AOP/QMP 文本消息」这一条，而它配置的是**同一批 SMPS**；在读数层面已经无法与厂商区分。下一步若继续，只剩两条：

1. 硬件测量模块 76.8 MHz 参考时钟是否真的在振（对应固件等的 `LEVEL2_*_AUXPLL_READY`）；
2. 反向 `whal_wmac_enable_chain_ldo_v2` 的固件实现，看它到底在等哪一路输入（需要先解决 `BLOCK/REGISTER/FIELD` 的运行时解析）。


---

# 2026-11-27 白天：从 PHY 断言到扫描（N902–N925）

## 一、一句话

起点是每轮必现的 `wal_pm_wmac_assert_phy_off`；终点是**固件完整启动 → 标定成功 → mission mode → HTC → WMI → 扫描请求已发出**。
扫描请求被固件静默丢弃，但**host 侧能查的项已全部排除**，剩余差异锁定在 `WMI_INIT` 的内容。

## 二、关键时间线

| 编号 | 做了什么 | 结果 |
| --- | --- | --- |
| N902 | 在 mode 请求前后读 `dev_sol` | **=1**：模块是活的（推翻“模块 PMU 没起来”） |
| N903/N904 | 同一时刻读七路 rail | `E1111111 M7777777`，mV 与目标一致，前后不变 |
| N905–N912 | CAP 响应 TLV 0x22 = 固件 PMU/OL-CPR 计划 | 10 项 × 48 B（32 名 + wake/sleep）解析成功 |
| N909 | 按计划值投四路 rail（首次投 **s7i/smpi7**） | `smpf5 814 / smpd4 822 / smpg3 1866 / smpi7 1314`，4/4 rc=0 |
| N913 | RDDM 段 0x780000 → 0xE00000 | 拿到 14.68 MB 全套转储（后因吃 DMA 窗口回退） |
| — | RDDM 解析 | `SHEXR001`：header{ver=1, bytes=776} + 12×64B 条目，文件首尾相接；`AUX_DBG_DUMP` 全是 `0xbac0badd`（未采集） |
| **N914** | **下发 QDSS trace 配置**（`pagani-wifi-qdss=1`） | **断言消失、冷启动标定成功**（本阶段转折点） |
| N916 | HTC/WMI 信用诊断 + 看门狗 15 s→120 s | 证明 WMI 通路正常、信用池只有 2 |
| N917–N919 | vdev create 阶段的 set_param 全部跳过 | 固件对**未 start 的 vdev** 不回 set_param，超时会吃掉信用 |
| N920/N922 | 试“扫描前发 HW_MODE / VDEV_START” | 无效（HW_MODE 位置不对、VDEV_START 同样被丢） |
| N923 | HW_MODE 移到 `ath12k_core_start`（DBS） | 固件接受（rc=0），但顺序修正后扫描仍无响应 |
| N924 | 监管域事件确认 | `country CN, rules 2g 1 / 5g 3, status 0` ✅ |
| N925 | 打印全部 WMI 事件 | 全程 10 个事件，**START_SCAN 之后一个都没有** |

## 三、两个决定性结论

**1. 断言根因：QDSS trace 配置没有下发。**
厂商驱动在启动时默认下发 `qdss_trace_config_v2.cfg`，而我们的栈里 `nw_board_option("qdss", 0)` **默认关闭**。打开后固件活过 PHY 上电、标定成功、一路走到 HTC/WMI。
（这一条与 OL-CPR/PMU 无关——PMU 补丁 N905–N912 是同时做的，但回看日志：PMU 计划生效的那一版仍在断言，真正解锁的是 qdss=1。）

**2. 扫描失败：固件收到 `START_SCAN` 后静默丢弃。**
已排除：链路/MHI/HTC/WMI 通路、信用、硬件模式（接受）、监管域事件（收到）、通道列表（由监管域生成）、vdev create（成功）、START_SCAN 编码（与参考实现逐字段一致：num_bssid=1+广播、四个 TLV 全写、dwell/rest/notify 全部相同）。
WMI 事件全集显示 START_SCAN 前后**没有任何事件**，即固件根本没进扫描处理。

## 四、改动清单

| 文件 | 改动 |
| --- | --- |
| `PaganiWifi.cpp` | `nw_probe_devsol`(N902)、`nw_probe_rails`(N903)、`nw_pmu_apply`+`pmuVoteRail`(N905/N909)、看门狗 30→240 轮 (N916) |
| `out/ath12k-src/qmi.h/.c` | CAP TLV 0x22（PMU 计划）解析 + `nw_pmu_apply` 钩子；名字必须按**裸字节**解（QMI_STRING 会毁掉整条响应） |
| `out/ath12k-src/wifi7/hw.c` | `.rddm_size` 0x780000 → 0xE00000（N913，已回退 0x780000，因为 14 MB 吃掉 DMA 窗口致 HTC ENOMEM，见 N915） |
| `out/ath12k-src/{mac,core,reg,wmi,htc}.c` | N916–N925 的诊断与顺序修正（wmi send/credit/event 日志、vdev 参数门控、HW_MODE 位置、监管域日志） |
| 启动参数 | 新增 `pagani-wifi-qdss=1`（args 976 B） |

## 五、踩过的坑（重要）

1. **`tools/prepare.sh` 会抹掉所有栈补丁**：跑 `tools/peach-sim.sh` 时它重新生成 `out/ath12k-src`，把 N89x–N92x 的改动全删了（连 `.before-*` 备份一起）。补丁脚本已保存：`_wifi/restore_pmu3.py`、`pmu_stack_patch.py`、`patch9{02..25}.py`，重建后按序重跑。
2. **RDDM 段开大会吃掉 DMA 窗口**：14 MB 的 RDDM 段让 HTC 的接收缓冲分配失败（`dma window full … -12`），转储分析完必须退回 7.5 MB。
3. **QMI 结构建模**：TLV 0x22 里的 32 字节名字**不能**当 `QMI_STRING` 解（`String len 86 >= Max Len 32` 会毁掉整条 CAP 响应）；用 `U1/STATIC_ARRAY` 裸字节。
4. **固件对未 start 的 vdev 的 `set_param` 不回应**，且超时会消耗 WMI 信用（池子只有 2）——所以 vdev create 路径上的所有参数默认跳过。
5. RDDM 记录表布局：段 0 开头 `header{version, bytes}` + 每条 64 B `{dev u64, phys u64, size u64, desc[20], name[20]}`，文件按顺序首尾相接（这也解释了为什么 PHY/AUX 数据本来就在转储里）。

## 六、下次的起点

1. **对照 `WifiWmi.h` 的 `wmiBuildInit()` 与我们的 `WMI_INIT`（0x1，328 B）**：固件很可能因为 init 里声明的能力/模式位而拒绝扫描——这是目前唯一剩下的 host 侧差异。
2. 或者按参考实现**手写最小 WMI 扫描路径**（START_SCAN 的字段布局已确认一致，可直接照抄 `WifiWmi.h`），绕开 mac80211 的扫描栈。
3. 保留的诊断（下次直接用）：`n916`（每条 WMI 发送/信用）、`n924`（监管域事件）、`n925`（全部 WMI 事件）、`n923`（硬件模式）。


### 2026-11-27 下午：固件代码区定位（RDDM 静态分析）

**1. 工具链确认可用**

```bash
# Hexagon（Q6）：每行一个 4 字节指令字，内存字节顺序
llvm-mc -triple=hexagon -disassemble --hex < words.txt
# Thumb（M3）：整段 hex 串一次喂入，按字节流解码
llvm-mc -triple=thumbv7m -disassemble --hex
```

WSL 的 LLVM 带 Hexagon 后端（`llvm-objdump --version` 里 `hexagon - Hexagon`），capstone 5 没有。

**2. 滑窗扫描（`_wifi/codescan.py` / `scanall.py`）**

按 4 KiB 窗口统计“llvm-mc 有效解码率”，对 12 个转储段逐一扫描：

| 段 | 规模 | 架构 | 结论 |
| --- | --- | --- | --- |
| Q6-SRAM | 4.6 MB | hexagon | **代码候选**：`0x072000`、`0x40f000–0x413000`、`0x44e000`、`0x45f000–0x464000` |
| PHYA-M3 / PHYB-M3 | 278 KB ×2 | thumbv7m | **不是代码**（见下） |
| AUX-M3 | 49 KB | thumbv7m | 同上 |
| PHYA/PHYB/AUX_DBG_DUMP | 32/32/8 KB | — | 数据 |
| ETB_* | — | — | trace 数据，0% |

**3. 关键教训：零填充会被评分器当成“合法代码”**

- Thumb 里 `0x0000` 解码为 `movs r0, r0`（合法指令），所以全零数据段得分 100%；
- 三个 M3 段前 8 个字**全 0**（没有 Cortex-M 向量表），排除平凡指令后最好的窗口反汇编出来也是无意义序列（`rev r5,r1; cmp r1,#239; …`）→ **M3 段是数据，不含可反汇编代码**；
- Hexagon 对 `0x00000000` 报 invalid，所以 Q6 的 100% 窗口不是零填充假象，仍可信。

**4. WMI 分发表没找到**

- 全 Q6-SRAM 搜 `u32 0x3001`：1 处（`0x40ccfc`，在数据区）；`0x3002`：0 处；
- 三处代码候选区反汇编后搜 `0x3001`：**0 命中**；
- 说明固件的 WMI 分发不是对完整 id 做立即数比较，更可能是 `id >> 16` 分组 + 组内查表/掩码比较。

**5. 下次的扫描器要加两个过滤器**

1. **平凡指令剔除**：`nop`、`movs rX,rX`、`mov rX,rX`、零立即数；
2. **控制流自洽性**：窗口内要有若干 `b/bl/cbz` 且目标落在本窗口或邻近窗口（真实代码的跳转是局部的）；
3. 重扫后用 **`0x3000`（分组基址）** 而非 `0x3001` 作为搜索目标，或直接找“跳转表 + 边界检查”模式。

**6. 当前状态**：host 侧已与参考实现完全对齐，唯一阻塞仍是固件静默丢弃 `WMI_START_SCAN`；固件侧的守卫条件需要从 Q6 代码候选区（或更完整的转储）里继续挖。

