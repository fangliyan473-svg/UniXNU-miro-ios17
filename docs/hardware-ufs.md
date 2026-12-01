# miro (SM8750) UFS 硬件参数

从手机的活设备树（`/proc/device-tree`）提取，来源：`adb exec-out su -c "tar -cf - -C /proc/device-tree ."`


## UFS 控制器

路径：`soc\ufshc@1d84000`

- **compatible**: `qcom,ufshc`
- **register ranges**:
  - `ufs_mem`: `0x01D84000` + `0x3000`
  - `ice`: `0x01D88000` + `0x18000`
  - `mcq_sqd`: `0x01DA5000` + `0x2000`
  - `mcq_vs`: `0x01DA4000` + `0x10`
- **interrupts**: GIC SPI `265` (type 4)
- **clocks**:
  - `core_clk`: &soc\clock-controller@100000 id `138`
  - `bus_aggr_clk`: &soc\clock-controller@100000 id `1`
  - `iface_clk`: &soc\clock-controller@100000 id `137`
  - `core_clk_unipro`: &soc\clock-controller@100000 id `153`
  - `core_clk_ice`: &soc\clock-controller@100000 id `141`
  - `ref_clk`: &soc\rsc@16500000\drv@2\clock-controller id `4`
  - `tx_lane0_sync_clk`: &soc\clock-controller@100000 id `151`
  - `rx_lane0_sync_clk`: &soc\clock-controller@100000 id `147`
  - `rx_lane1_sync_clk`: &soc\clock-controller@100000 id `149`
- **resets**:
  - `rst`: &soc\clock-controller@100000 id `23`
- **phys**: &soc\ufsphy_mem@1d80000
- **iommus**: &soc\apps-smmu@15000000 stream `0x60`
- **freq-table-hz**: ['0x5f5e100', '0x18054ac0', '0x0', '0x0', '0x0', '0x0', '0x5f5e100', '0x18054ac0', '0x5f5e100', '0x18054ac0', '0x0', '0x0', '0x0', '0x0', '0x0', '0x0', '0x0', '0x0']
- **vcc-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldob17\regulator-pm-humu-l17
- **vccq-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldod1\regulator-pm-v8d-l1
- **vdd-hba-supply**: &soc\qcom,gdsc@177004

## UFS PHY

路径：`soc\ufsphy_mem@1d80000`

- **compatible**: `qcom,ufs-phy-qmp-v4-sun`
- **register ranges**:
  - `phy_mem`: `0x01D80000` + `0x2000`
- **clocks**:
  - `ref_clk_src`: &soc\rsc@16500000\drv@2\clock-controller id `27`
  - `ref_aux_clk`: &soc\clock-controller@100000 id `144`
  - `qref_clk`: &soc\clock-controller@f204008 id `1`
  - `rx_sym0_mux_clk`: &soc\clock-controller@100000 id `148`
  - `rx_sym1_mux_clk`: &soc\clock-controller@100000 id `150`
  - `tx_sym0_mux_clk`: &soc\clock-controller@100000 id `152`
  - `rx_sym0_phy_clk`: &soc\clock-controller@100000 id `147`
  - `rx_sym1_phy_clk`: &soc\clock-controller@100000 id `149`
  - `tx_sym0_phy_clk`: &soc\clock-controller@100000 id `151`
- **resets**:
  - `?`: &soc\ufshc@1d84000 id `0`
- **vdda-phy-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldoj1\regulator-pm-v6j-l1
- **vdda-pll-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldog3\regulator-pm-v8g-l3
- **vdda-qref-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldoi3\regulator-pm-v8i-l3
- **vdda-refgen-supply**: &soc\rsc@16500000\drv@2\rpmh-regulator-ldof1\regulator-pm-vxf-l1

---

## 这些参数怎么用

要写一个 UEFI 的 UFS 驱动（或修好高通的那个），需要三块：

### 1. 时钟与复位（GCC = `0x00100000`）
设备树给出的只是**时钟 ID**，真正要写的是 GCC 里的**分支寄存器偏移**。
这些偏移在 Linux 内核的 `drivers/clk/qcom/gcc-sm8750.c`（若已上游）里，
是公开数据，**不需要手机**就能拿到。

需要的时钟：
| 名称 | GCC ID |
|---|---|
| core_clk | 138 |
| bus_aggr_clk | 1 |
| iface_clk | 137 |
| core_clk_unipro | 153 |
| core_clk_ice | 141 |
| tx_lane0_sync_clk | 151 |
| rx_lane0_sync_clk | 147 |
| rx_lane1_sync_clk | 149 |

复位：GCC id 23（`rst`）

### 2. PHY 初始化（`0x01D80000`，`qcom,ufs-phy-qmp-v4-sun`）
QMP v4 PHY 的寄存器序列在 Linux `phy-qcom-qmp-ufs.c` 的 `qmp_ufs_offsets`
和 `sm8750` 对应的表里，也是公开数据。

### 3. 控制器（`0x01D84000`，UFSHCI）
- 标准 UFSHCI 寄存器（`CAP/VER/HCS/HCE/...`）—— **已实测可读**
- ICE 在 `0x01D88000`（可以后置，先不做加密）
- 中断 GIC SPI **265**
- SMMU stream `0x60`（先绕开：用非安全直通或关掉 IOMMU 转换）

## 为什么高通的 UFSDxe 卡死（新推测）

设备树显示 UFS 的参考时钟和电源来自 **RPMh**（`rsc@16500000`），
而不是单纯的 GCC。厂商的 UFSDxe 很可能在启动时调用 **RPMh/SCM** 请求
这些资源——而我们的 UEFI 里 RPMh 栈不完整，调用就会挂死。

这解释了：
- 寄存器能读（GCC 已由 SEC 打开一部分）
- 但驱动一初始化就卡住（卡在 RPMh 请求上）

**规避办法**：自己写驱动时，直接用 GCC 分支打开时钟，
不依赖 RPMh（参考时钟可以假设已由 bootloader 打开）。

---

## 尝试 A：提取手机自己的 UFSDxe（失败）

思路：HakiOS 的设备包里放的是手机自己的 DXE 驱动，我们也可以从 K80 Pro 的
`abl` 分区里拉出来用。

实际结果：

| 步骤 | 结果 |
|---|---|
| `abl_a` = `/dev/block/sde10`，8 MB | ✅ 拉取成功 |
| 文件类型 | ELF32 ARM，只有 3 个段，实际内容 **332 KB** |
| 里面第一个固件卷（`0x50000`） | 一个 LZMA 压缩的嵌套卷 |
| 解压后（1,077,448 字节） | 只有一个文件：**`LinuxLoader`**（类型 0x09 应用） |
| `xbl_a`（8 MB） | 无固件卷、无 PE 镜像 |
| 结论 | **K80 Pro 的 DXE 驱动集不在这两个分区里** |

所以拿不到 miro 自己的 `UFSDxe`，只能继续用 dada（Xiaomi 15）的。

## 现在的两条路

### B. 自己写 UFS 驱动（推荐）
本文档已经给出全部硬件参数；还差的只有两份**公开的 Linux 数据**：
1. `drivers/clk/qcom/gcc-sm8750.c` —— GCC 时钟分支的寄存器偏移
2. `drivers/phy/qualcomm/phy-qcom-qmp-ufs.c` —— `qmp-v4-sun` 的 PHY 初始化表

这两份都不需要手机，可以直接从 Linux 源码里取。

### C. 接串口
`Mu-miro-geni.img` 已备好。有日志的话，厂商 `UFSDxe` 卡在哪一次 RPMh/SCM
调用可以一次看清。

---

## 从 Linux 源码提取的寄存器数据（已完成）

数据来源：`torvalds/linux` master
- `drivers/clk/qcom/gcc-sm8750.c`
- `drivers/phy/qualcomm/phy-qcom-qmp-ufs.c`

原始文件与解析结果全部在 **`miroPkg/linux-ufs/`**。

### GCC 时钟（基址 `0x00100000`）

| 时钟 | 使能寄存器 | bit |
|---|---|---|
| `gcc_ufs_phy_axi_clk`（core_clk） | `0x77018` | 0 |
| `gcc_ufs_phy_ahb_clk`（iface_clk） | `0x77028` | 0 |
| `gcc_ufs_phy_tx_symbol_0_clk` | `0x7702C` | 0 |
| `gcc_ufs_phy_rx_symbol_0_clk` | `0x77030` | 0 |
| `gcc_ufs_phy_unipro_core_clk` | `0x7706C` | 0 |
| `gcc_ufs_phy_ice_core_clk` | `0x7707C` | 0 |
| `gcc_ufs_phy_phy_aux_clk` | `0x770BC` | 0 |
| `gcc_ufs_phy_rx_symbol_1_clk` | `0x770D8` | 0 |
| `gcc_aggre_ufs_phy_axi_clk` | `0x770F0` | 0 |

复位：`GCC_UFS_PHY_BCR` = `0x77000` bit 0（对应设备树里的 reset id **23** ✓）

### UFS PHY 初始化表

已把 6 张表（serdes / tx / rx / pcs / g4_pcs / hs_b_pcs）里的宏**全部解析成数字**，
输出在 **`miroPkg/linux-ufs/ufsphy_tables_resolved.h`**（132 行，零缺失宏）。

格式：

`c
typedef struct { unsigned int off; unsigned int val; } MIRO_UFSPHY_CFG;
static const MIRO_UFSPHY_CFG SM8750_UFSPHY_SERDES[] = { { 0x00xx, 0xd9 }, ... };
`

### 还缺什么（写驱动时需要自己补的）

1. **PLL/RCG 的频率设置**：`core_clk` 需要配到 403 MHz 等档位，
   对应 `gcc_ufs_phy_axi_clk_src` 的分频/源选择（在 `gcc-sm8750.c` 的 freq_tbl 里）。
   先不配也可能跑起来（用默认频率）。
2. **PHY 的 lane 偏移**：`ufsphy_v4_regs_layout` / `QPHY_V4_*` 的 lane 间距。
3. **PHY 上电时序**：Linux 里的 `qmp_ufs_serdes_configure` 系列 + 延时。
4. **UFSHCI 命令队列**：UTR 描述符、doorbell、OCS 轮询（标准协议）。

## 结论

**B 路线的原料已经齐了。** 接下来是纯编码工作（不需要手机）：
写一个 `MiroUfsDxe`，按
「开 GCC 时钟 → 解复位 → 跑 PHY 表 → HCE=1 → 读 CAP/VER → 发 SCSI READ CAPACITY → 注册 BlockIo」
的顺序推进，每一步用色块报告。

手机只在最后验证时才需要。

---

## 里程碑：UFS 控制器与 PHY 已在我们自己的代码里点亮 ✅

2026-10-27 晚，固件 `Mu-miro-ufsphy.img` 实测结果（屏幕六个方块全亮）：

| 步骤 | 状态 |
|---|---|
| 添加 GCC 到内存映射（`0x00100000` + 2 MB） | ✅ |
| 打开 9 个 UFS 时钟（`0x77018` … `0x770F0`） | ✅ |
| 解 `GCC_UFS_PHY_BCR` 复位（`0x77000` bit0） | ✅ |
| `HCE = 1`，读回为 1 | ✅ |
| 写 serdes / tx / rx / pcs 四组 PHY 表（tx·rx 双 lane） | ✅ |
| 清 `SW_PWRDN`、置 `PHY_START` | ✅ |
| **`READY_STATUS` 置位（PHY 就绪）** | ✅ |

### 用到的地址（全部实测有效）

`
GCC     0x00100000   +0x77018/0x77028/0x7702C/0x77030/0x770D8/0x7706C/0x7707C/0x770BC/0x770F0
GCC BCR 0x00100000   +0x77000  (bit0 = assert)
UFS     0x01D84000   +0x30 (HCS) +0x34 (HCE)
PHY     0x01D80000   serdes 0x0000 | pcs 0x0400 | tx 0x1000 | rx 0x1200 | tx2 0x1800 | rx2 0x1A00
PCS     +0x000 PHY_START | +0x004 POWER_DOWN | +0x008 SW_RESET | +0x1A8 READY_STATUS
`

### 下一步（一次一步）

1. **UIC 命令：DME_LINKSTARTUP（0x16）** — 建立 UniPro 链路
   - 写 `ARG1/2/3 = 0`（`0x64/0x68/0x6C`），然后写 `REG_UIC_COMMAND = 0x16`（`0x60`）
   - 轮询完成位
2. 读设备描述符（`TEST UNIT READY` / `READ DEVICE CAPACITY`）
3. 建 UTR 描述符环 + doorbell，发 `SCSI READ CAPACITY`
4. 注册 `EFI_BLOCK_IO`，读分区表

第 1 步成功之后，剩下的都是标准 UFSHCI 流程（有公开协议文档）。

### 里程碑 2：UIC 命令尝试（部分成功）

`Mu-miro-ufslink.img` / `Mu-miro-ufslink2.img` 实测：

| 检查项 | 结果 |
|---|---|
| PHY ready | ✅ |
| 中断使能 IE 写入 | ✅ |
| 发 `DME_LINKSTARTUP`（0x16）到 `0x60` | ✅ 已写入 |
| IS bit3（UIC 命令完成） | ❌ 从未置位 |
| UCMD bit31（命令就绪） | ❌ 未置位 |
| HCS bit0（DEVICE_PRESENT） | ✅ 一直置起 |

**结论**：控制器和 PHY 都在正常工作，但 UIC 命令没有执行完。

### 可能原因（按可能性排序）

1. **缺少前置的 `DME_ENABLE`（0x12）** —— Linux 的 sequence 是
   `DME_ENABLE` → `DME_LINKSTARTUP`，我们只发了后者。
2. **PHY PLL 没有锁定**：PHY 的 `ref_clk` 来自 **RPMh**（`rsc@16500000`），
   我们只开了 GCC 的分支时钟，参考时钟可能没跑 → PLL 不锁 → 链路命令挂住。
   PHY `READY` 只反映 PCS 就绪，不保证 PLL 锁定。
3. UIC 命令的完成位可能不是 IS bit3（不同 UFSHCI 版本有差异）。

### 下一步

1. 先发 `DME_ENABLE`（0x12）再发 `DME_LINKSTARTUP`（0x16）
2. 读 `ARG2`（`0x68`）看返回码——命令若执行过，这里会有结果
3. 若仍无响应，检查 PHY 的 PLL 锁定状态位（在 serdes 段里）

### 里程碑 3：UIC 命令接口打通 ✅（链路仍失败）

`Mu-miro-ufslink4.img` 实测（屏幕：上排 2 格、中间 1 格、下排 6 格）：

| 项 | 结果 |
|---|---|
| PHY ready | ✅ |
| `DME_ENABLE`（0x12）完成（IS bit3） | ✅ |
| `DME_ENABLE` 的 ARG2 | `0` → 成功 |
| `DME_LINKSTARTUP`（0x16）完成 | ✅ |
| `DME_LINKSTARTUP` 的 ARG2 | **`0x3F`** → 失败 |

**关键进展**：UIC 命令通道完全可用——能下发、能完成、能取返回码。
这为后面所有 UniPro 配置（DME_GET/SET、power mode）打下了基础。

**关键发现**：命令必须带 **bit31 触发位** 写入 `0x60`，
完成判据是 **IS bit3**（`0x20`）置位。

### 当前唯一卡点：链路起不来（ARG2 = 0x3F）

可能原因（按可能性）：
1. **PHY PLL 未锁定** —— `ref_clk` 来自 RPMh，只开 GCC 分支不够
2. 需要先 `DME_POWERON`（0x10）
3. `core_clk` 频率不对（Linux 会先配 `gcc_ufs_phy_axi_clk_src` 到 403 MHz）

下一步：`DME_POWERON` → `DME_ENABLE` → `DME_LINKSTARTUP`，
并读 serdes 段里的 PLL 锁定状态位来确认参考时钟。

### 里程碑 4：DME_POWERON 会卡死 UIC 引擎（负面结论）

`Mu-miro-ufspow.img` 实测：先发 `DME_POWERON`(0x10) → `DME_ENABLE`(0x12) → `DME_LINKSTARTUP`(0x16)

| 命令 | 结果 |
|---|---|
| `DME_POWERON` | ❌ 超时，无完成标记 |
| `DME_ENABLE` | ❌ 超时（**上一版是能完成的**） |
| `DME_LINKSTARTUP` | ❌ 超时，ARG2 = 0x3F |

**结论：不要发 DME_POWERON** —— 它会让 UIC 命令引擎卡死，
后续所有 UIC 命令都超时。

### 已验证可用的最小序列

`
开 GCC 时钟 → 解 BCR 复位 → HCE=1
→ 写 PHY 表（serdes/tx/rx/pcs）→ 清 SW_PWRDN → 置 PHY_START → 等 READY
→ IE=0xFFFFFFFF, 清 IS
→ DME_ENABLE(0x12)   [完成 ✓, ARG2=0]
→ DME_LINKSTARTUP(0x16) [完成 ✓, ARG2=0x3F ✗]
`

关键点：**UIC 命令必须带 bit31 触发位**写入 `0x60`；
完成判据是 **IS bit3**（`0x20`）。

### 剩下的唯一问题

`DME_LINKSTARTUP` 返回 `0x3F`，链路没建立。下一步排查方向：

1. **PHY PLL 未锁定**：`ref_clk` 来自 RPMh，GCC 分支时钟打开不代表参考时钟在跑。
   可尝试读 serdes 段的状态寄存器（本版头文件里没有明确的 lock 位）。
2. **`core_clk` 频率**：Linux 会先把 `gcc_ufs_phy_axi_clk_src` 配到 403 MHz；
   我们没有配 RCG，可能频率不对导致链路协商失败。
3. **UFS 设备供电**：VCC/VCCQ 由 RPMh 稳压器控制，UEFI 没开 → 设备可能没上电。

这三点都指向同一个方向：**RPMh**。这也是厂商 UFSDxe 卡死的最可能原因。

---

## 尝试：用二维码把日志传出来（未完成）

UniXNU 文档里的做法（`unixnu.com/porting/log-capture`）：
`AdvancedLogDxe` + `QrEncoderLib` 把固件日志渲染成**屏幕上轮换的二维码**，
手机 App 扫描还原成 `.log`——**不需要串口、不需要存储**。

我们树里已有全部组件：

| 组件 | 位置 |
|---|---|
| `AdvLoggerPkg`（日志缓冲/读取） | `Common/Mu/AdvLoggerPkg` |
| `QrEncoderLib`（二维码编码） | `Common/Mu/MsGraphicsPkg/Library/QrEncoderLib` |
| `AdvancedLogDxe`（QR 展示，依赖 UniXNU 菜单） | `UniXNUPkg/Driver/AdvancedLogDxe` |

### 已完成

- DSC 加入 `MsGraphicsPkg.dec` + `QrEncoderLib`
- `BootManagerLib.inf` 加入 `QrEncoderLib` 依赖
- 编译通过（`Mu-miro-qrtest.img`、`Mu-miro-qr2.img`）

### 结果

| 版本 | 现象 |
|---|---|
| v1：`QrEncodeData` + 居中 Blt | 左上角出现**紫色矩形**（位置/尺寸不对，像素疑似错位） |
| v2：整屏填充 + 四角标记 + 居中 QR | **紫色后自动重启**（代码执行时崩溃） |

### 下一步（调试方向）

1. 先只调用 `Gop->Blt` 画一个白块（不碰 QR 库），确认 Blt 参数
2. 确认 `Gop->Mode->Info->HorizontalResolution` 的真实值
3. 检查 `QrEncoderLib` 的 `gBltBuffer` 分配与像素格式
4. 全部通过后再接 `AdvancedLoggerAccessLib` 把日志分页编码

这条路一旦通了，**所有寄存器值和返回码都能直接扫出来**，
替代目前"数方块"的所有土办法。

---

## 里程碑 5：二维码遥测通道打通 ✅（今天最重要的工具）

**方法**（关键：不要用 GOP Blt，它会崩）：

1. 直接写帧缓冲 `0xFC800000`（1440×3200，32bpp）
2. `QrEncodeData (0, QrECLevel_L, QrAutoMode, 0, text, len, 1100, &Bmp)`
3. 自己逐像素把 `Bmp` 拷进帧缓冲（白 = 任一通道非零）
4. 用手机拍照，宿主机用 OpenCV `QRCodeDetector` 解码

实测：`MIRO-QR-OK 0123456789 ABCDEFGHIJKLMNOPQRSTUVWXYZ` 解码完全正确。

**从此所有寄存器值、返回码都能一次读出来**，不用再数方块。

### 需要的构建改动（已就位）

- `miro.dsc`：`[Packages]` 加 `MsGraphicsPkg.dec`；`[LibraryClasses]` 加 `QrEncoderLib`
- `BootManagerLib.inf`：`[LibraryClasses]` 加 `QrEncoderLib`

## UFS 实测数据（通过二维码读出）

`
ready=1
CAP   = 0xD5C7031F
VER   = 0x00000400      ← UFSHCI 4.0
HCS   = 0x0000010F      ← 常驻，写 0x1FF 清不掉
IS    = 0x00000000      ← 中断从不上报
UECPA = 0
UECDL = 0
ARG2  = 0（DME_LINKSTARTUP 后）
`

HCS = 0x10F = bit0(DEVICE_PRESENT) + bit1 + bit2 + bit3(UIC_DME_CMD_COMPL) + bit8(UIC_ERROR)

### 结论

1. **HCS 状态位不是 W1C**，无法用来判断"本次命令完成"
2. **IS 从不置位**（即使 IE=0xFFFFFFFF）→ 中断路径不通
3. **VER = 4.0 + 设备树有 `mcq_sqd`/`mcq_vs`** → 该控制器是 **MCQ 架构**，
   与 Linux `ufshcd` 传统单-doorbell 模型不同

### 下一步方向

- 研究 **UFSHCI 4.0 + MCQ** 的命令提交方式（`mcq_sqd` 队列、doorbell 寄存器）
- 或者用 **轮询 UTR 描述符的 OCS** 而不是依赖 IS/HCS
- 参考 Linux 的 `ufs-mcq.c`（`drivers/ufs/core/ufs-mcq.c`）

---

## 里程碑 6：找到根因 —— 两个致命错误

### 错误 1：UIC 命令寄存器地址写错

Linux `include/ufs/ufshci.h` 的真实偏移：

| 寄存器 | 正确偏移 | 我之前用的 |
|---|---|---|
| `REG_UIC_COMMAND` | **0x90** | 0x60 ❌ |
| `REG_UIC_COMMAND_ARG_1/2/3` | **0x94/0x98/0x9C** | 0x64/0x68/0x6C ❌ |
| `REG_UTP_TRANSFER_REQ_LIST_RUN_STOP` | 0x60 | — |

**0x60 其实是 UTP 任务管理队列的 RUN/STOP 寄存器**。
所以之前所有 UIC 命令都没发出去，反而破坏了队列。

### 错误 2：不该重新初始化

HakiOS 的 UFS 驱动注释（实测有效）：

> *Nothing else of the controller is changed: no reset, no link startup,
> no UIC command, no interrupt enable, aggregation, clock or power setting.*

**因为 ABL 已经把 UFS 初始化好了**，后来的阶段只需要接管已有队列。

### 实测（纯读取，不写任何寄存器）

`
cap  = D5C7031F      (bit30 = MCQ supported)
mcq  = 20E0071F
ver  = 400           (UFSHCI 4.0)
is   = 400
hcs  = 10F           (bit0 = DEVICE_PRESENT)
hce  = 1             ← 控制器已使能
rr   = 1             ← UTRL 队列正在运行
dbr  = 0
c    = 0D7537000     ← UTRL 基址（高 0x0D，低 0x7537000）
`

## 下一步（正确的做法）

1. 把 `0xD7537000` 那段内存加进 UEFI 内存映射（否则访问会 fault）
2. 在队列 slot 0 写一个 **UTRD**（32 字节）
3. 准备命令描述符（SCSI READ CAPACITY）和响应缓冲（物理地址需可被控制器 DMA 访问）
4. 写 `UTRLDBR (0x58)` bit0 敲门铃
5. 轮询 UTRD 的 OCS 字节（0 = 成功）
6. 读响应 UPIU / PRDT 数据

这条路不需要 PHY、不需要链路、不需要 UIC —— **完全绕过了之前所有的坑**。

---

## 里程碑 7：撞上 SMMU 墙（最后一个障碍）

### 实测进展

| 步骤 | 结果 |
|---|---|
| 读控制器状态（HCE=1, RSR=1, 设备在位） | OK |
| 接管 UTRL（停 → 换基址 → 启动） | OK  `TO old=0/D753F000/1 new=0/D2F81400/1` |
| 敲门铃（`UTRLDBR` bit0） | **系统复位** |
| 屏蔽 CPU 中断 + 控制器 IE=0 后敲门铃 | **仍然复位** |

### 结论：不是中断，是 DMA 总线错误

设备树明确写了：

`
ufshc@1d84000 { iommus = <&apps-smmu@15000000 0x60 0>; }
`

UFS 控制器在 **apps-SMMU（0x15000000）** 后面，stream ID = 0x60。
ABL 的 UFS 驱动给这个 stream 建了地址转换，我们新分配的缓冲区
（0xD2F81400）不在映射表里 → 控制器读描述符时触发 SError → 系统复位。

### 下一步

**A. 给 stream 0x60 建旁路（推荐）**
ARM SMMU-500 的 S2CR 可以设 TYPE = BYPASS，让该 stream 的 DMA 不做转换。
需要：把 SMMU 当寄存器访问 → 找到 stream 0x60 的 SMR 项 → 设 S2CR 为 bypass。

**B. 用 ABL 已映射的内存**
把队列放回 0xD753F000 附近，但那段对 CPU 不可访问，需要先补内存映射。

### 现状

UFS 的软件路径已全部打通（控制器、PHY、队列、门铃），
只剩 **SMMU 地址转换** 这一个硬件配置问题。

---

## 里程碑 8：ramdisk 不可用 —— 改为内嵌载荷（2026-10-29）

### 参考项目调研结果

| 项目 | 状态 |
|---|---|
| HakiOS (oosexgang/hackios-xnu-kernel) | 无新提交（main 停在 10-26，另有 hakios 分支） |
| UniXNU | 10-27/28 仅文档更新（日志采集支持 recovery reader） |
| **UniXNU 已支持 6 台 SM8750 设备** | dada / elden(SM8750P) / erhai / hummer / oneplus13t / piano |

**关键取证（两台参考设备的官方记录）**

- **elden（SM8750P）**：
  「厂商 UFSDxe 在菜单前就崩了，已从 APRIORI/DSC/FDF 中移除」—— 与我们实测完全一致
  「内嵌 FAT 载荷避免了对持久存储的依赖，菜单不再依赖 UFS」
- **oneplus13t（SM8750）**：
  UFS 由 **XNU 内核的 NativeUfs** 驱动，**不是 UEFI**
  「register, clock, link and **SMMU** facts match the board inventory」
  「物理根为 LUN 0 上的 unixnu，4096 字节 LBA 44928768..61705983，运行时禁用写入」

**结论：在 SM8750 上没有任何项目在 UEFI 里驱动 UFS。**

### 我们自己的实测（二维码遥测）

| 项 | 结果 |
|---|---|
| 控制器状态 | `hce=1 rsr=1 设备在位` |
| UTRL 接管（停→换基址→启动） | 成功（`old=0/D753F000 → new=0/D2F81400`） |
| 敲门铃 + NOP 命令 | 系统复位（正确 UTRD 偏移 + 屏蔽中断后仍然） |
| MCQ 模式 | `cfg=1F00` bit0=0 → **传统模式**，不是 MCQ |
| SMMU | `cr0=2D0406`（bit0=0，正在转换）；写 CLIENTPD 反而挂死 |

### ramdisk 交付验证（决定性）

`UniXNURamDiskDxe` 所依赖的 DTB 来源：

| 来源 | 值 |
|---|---|
| Mu HOB `DAEE82E6-…` | **0（无效）** |
| EFI 配置表 FDT `B1B621D5-…` | `0xD2F8A018`，头有效，`/chosen` 存在 |

initrd 窗口（配置表 FDT）：

`
start = 0xB5A45000
size  = 25 MiB
first = 0x184C2102   ← LZ4 legacy 帧魔数（压缩数据）
`

**把 `Resources/ramdisk` 换成 8 MiB 特征镜像（首字 `MIRM`）后，
`sz` 仍是 25、`b0` 仍是 `184C2102`** → **ABL 没有交付我们的 ramdisk**，
`/chosen/linux,initrd-*` 指向的是 ROM 自带的 init_boot vendor ramdisk。

### 下一步（明确）

**把 FAT 载荷内嵌进 FD**，由我们自己的驱动发布 BlockIo：

1. 用 LZ4 legacy 压缩 FAT 镜像（我们已写好解码器）
2. 在 `miro.fdf` 里加 `FILE FREEFORM = <GUID> { SECTION RAW = <压缩镜像> }`
3. 驱动里：initrd 无效时，用 `EFI_FIRMWARE_VOLUME2_PROTOCOL.ReadSection(GUID)` 取载荷
4. 识别 LZ4 → 解压 → 发布 BlockIo（复用已写好的 `Lz4LegacyDecompress`）

注意：8 MiB 原始载荷会让 FD 超出现有 FV 容量，用压缩后约 100 KB 即可；
若仍超限需同时放大 FDF/FD 的尺寸与基址。

---

## 里程碑 9：用 Ghidra 逆向厂商 UFSDxe —— 找到死循环（2026-10-29）

### 环境

`GHIDRA_INSTALL_DIR = D:\Tools\ghidra`（Ghidra 12.1.2）+ `JAVA_HOME = D:\Tools\jdk21`
REA 已能正常反编译 PE（494 函数 / 486 字符串）。

### 调用链（全部实测反编译）

`
entry (0x1000, _ModuleEntryPoint)
 └─ FUN_00001148 (驱动入口)
     ├─ FUN_00001230   安装协议
     └─ FUN_000040dc   主初始化
         ├─ LocateProtocol(HWIO) → 映射 "+UFS_MEM_UFS" / "+UFS_MEM_ICE"
         ├─ FUN_0000b350 → FUN_0001af88   ★ IOMMU(SMMU) 配置
         │     LocateProtocol(IOMMU) → domain create → configure → attach("UFS_MEM")
         │     失败仅打印 "UFS IOMMU ... failed" 并返回错误（不会卡死）
         ├─ 分配设备结构 → FUN_0000aacc → FUN_0000e448（填描述符）→ FUN_0000d764
         └─ 安装 BlockIo / RPMB / GPT listener
`

### ★ 死循环定位：FUN_00010e58（等待完成）

`c
iVar5 = *(int *)(ctx + 0x4c8);          // 重试计数
do {
  if (iVar5 == 0) return TIMEOUT;       // 只有计数归零才会超时
  while (1) {
    if (完成位匹配) return 0;            // 等 IS 完成位
    if ((*(uint *)(reg + 0x4020) & 0x71804) == 0) break;   // 无错误 → 跳出
    ...错误处理...
  }
  if (*(char *)(ctx + 0x44) == 0) {     // ★ 只有该标志为 0 才递减
      FUN_000190c4(1);
      iVar5--;
  }
} while (1);                            // ★ 否则永久循环
`

**结论：
ctx+0x44 != 0（中断等待模式）时，重试计数永不递减，
完成位不来就永远卡在这里 —— 这正是"启用 UFSDxe 后 BDS 不再完成、也不重启"的原因。**

这与我方实测完全吻合：
- 控制器 IS 从不置位（我们自己的探针测过 is=0）
- 驱动等的是同一个完成位

### 环境变量已持久化

`
setx GHIDRA_INSTALL_DIR D:\Tools\ghidra
setx JAVA_HOME D:\Tools\jdk21
`

### 下一步（两条）

**A. 打补丁强制走轮询**（改二进制两三条指令，让 iVar5 无条件递减）→ 驱动会超时返回，
BDS 恢复正常，我们能拿回控制权并继续用二维码观测。

**B. 让中断真正可用**：把 UFS 的 GIC SPI（设备树为 265）路由并注册处理函数，
让 ctx+0x44 的中断路径能收到完成事件。

### 补丁尝试 A（结果：卡死点上移，未完全解决）

补丁内容（`UFSDxe.miro.efi`）：

| 文件偏移 | 原指令 | 改为 | 目的 |
|---|---|---|---|
| `0x10E70` | `ldr w21,[x0,#0x4c8]` | `mov w21,#0x200` | 重试计数改为 512 |
| `0x10EF0` | `cbnz w8,0x10f00` | `nop` | 强制递减计数 |

实测：**仍然卡住（黄屏），但没有重启**。

说明：
- 至少不再"永不超时"（计数器现在会递减）
- 但卡死点**移到了别处** —— 途中还有别的等待循环，或超时后进入了另一条阻塞路径

下一步排查方向：把 `FUN_00010e58` 的调用者（`FUN_0000f18c`）之后的所有等待函数都扫一遍，
找其他带 `do { } while(1)` 且无超时的循环。

---

## 里程碑 10：黄屏真因 —— FD 与保留区重叠（2026-10-29 下午）

### 症状

多次实验出现**黄屏卡死**，误判为 UFSDxe 导致。

### 真因

为了塞进更大的载荷，把 FD 从 3 MiB 扩到 4 MiB：

`
miro.toml          [uefi_fd] size = 0x300000 -> 0x400000
MemoryMapLib.c     {"UEFI_FD", 0xA7100000, 0x00300000} -> 0x00400000
`

但内存映射里紧跟着还有：

`
{"UEFI_FD_Reserved", 0xA7400000, 0x00200000, ...}
`

FD 变成 4 MiB 后覆盖到 `0xA7500000`，**与 `0xA7400000` 开始的保留区重叠** →
页表冲突 → 卡死。

### 修复

两处都改回 `0x300000`，黄屏消失、二维码恢复。

### 重要：被推翻的结论

「UFSDxe 即使入口直接返回也会让 BDS 卡死」这个结论**是在 FD 重叠状态下测的，无效**。
需要用修复后的基线重测。

### 另外：`assert` 教训

以后任何"改了尺寸/基址"的实验，都要检查**是否与相邻区间重叠**。
"©¥¥FD 扩容"本身没错（3 MiB 有 1 MiB 空闲，34 KB 载荷完全够用），
错在没有检查保留区。

---

## 里程碑 11：找到同机型（K80 Pro）的公开移植仓库（2026-10-29）

### 仓库

`https://github.com/Nanawwa/UniXNU-dada2`，分支 `k80pro-port`（公开）

- `board.toml` 明确写着 `description = "Redmi K80 Pro"`，`soc = "SM8750"`
- 共享 SoC 层：`https://github.com/7Night-kqx/UniXNU-sm8750-common`

### 内存映射（与我们的完全一致，独立验证）

| 区间 | 地址 | 大小 |
|---|---|---|
| FD reserved (before) | `0xA7000000` | `0x100000` |
| **UEFI FD** | `0xA7100000` | **`0x300000`** |
| FD reserved (after) | `0xA7400000` | `0x200000` |
| UEFI stack | `0xA760D000` | `0x40000` |
| Kernel | `0xA8000000` | `0x10000000` |
| **UFS PHY/控制器/ICE/MCQ** | `0x01D80000` | `0x28000` |
| APSS（GIC/定时器/UFS） | `0x16000000` | `0x06000000` |

→ **证实我们昨天踩的 FD 4 MiB 与 `0xA7400000` 保留区重叠就是黄屏真因**。

### GCC 偏移（与我们用的 9 个完全一致）

`
0x77018 axi / 0x77028 ahb / 0x7702c tx_symbol0 / 0x77030 rx_symbol0
0x7706c unipro_core / 0x7707c ice_core / 0x770bc phy_aux
0x770d8 rx_symbol1 / 0x770f0 aggre
`

他们额外记录（我们之前没有）：

| 寄存器 | 地址 |
|---|---|
| `gcc_ufs_phy_gdsc` | `0x77004` |
| `gcc_ufs_mem_phy_gdsc` | `0x9e000` |
| RCG2 命令寄存器（未编程） | `0x77034 / 0x7708c / 0x770a4 / 0x770c0` |

### 存储架构（与我们的判断一致）

- UFS 驱动跑在 **XNU 内核**（`DadaUfs2` 组件），UEFI 不碰 UFS
- 根分区：GPT `linux`，LUN 0，**4096 字节 LBA**，`101074176 .. 125488383`
- 状态：`host-verified`；**SMMU takeover / QMP v4 sun PHY / ICE 仍是未验证的假设**

### Payload 机制（我们最需要的那一环）

`	oml
[payload]
volume   = "DADA2ESP"
size_mib = 192          ← 192 MiB FAT 卷
loader   = "firmware"
`

192 MiB 远超 3 MiB FD，所以它**不在 FD 里**，而是随 boot image 交付、
由固件的 RAM disk 驱动通过 **BootPayload HOB** 找到并发布成文件系统。

这正是 elden / oneplus13t 记录里提到的 "embedded payload plus the BootPayload HOB"。

---

## 里程碑 12 ★ 内嵌载荷打通：BDS 拿到文件系统（2026-10-29 14:2x）

### 最终成功的链路

`
miroPkg/ramdisk.lz4 (34,816 B)          ← 8 MiB FAT16 压成 LZ4 legacy
  → 生成 C 数组 gMiroPayload[]，编译进 UniXNURamDiskDxe
  → 驱动在 dispatch 阶段 Lz4LegacyDecompress → 8 MiB
  → PublishMedia() 安装 EFI_BLOCK_IO_PROTOCOL
  → FatDxe 自动绑定
  → EFI_SIMPLE_FILE_SYSTEM_PROTOCOL 出现
`

### 实测

`F3 fwd=0@0 bwd=0@0 fs=1`  ← **fs=1**

### 途中排除的错误结论

| 曾经的结论 | 真相 |
|---|---|
| 「数组发布导致黄屏」 | ❌ 黄屏是 FD 4 MiB 与 `0xA7400000` 保留区重叠 |
| 「ABL 不交付 ramdisk」 | ✅ 成立（gzip 内核会截断尾部；ramdisk 始终是厂商 init_boot） |
| 「载荷要追加在 DTB 之后」 | ❌ gzip 内核下追加部分不加载；F3 扫描 `fwd=0@0` 证实 |
| 「kernel_compression=none」 | ❌ ABL 黑屏，不吃未压缩内核 |

### 已验证可用的关键改动

1. **SEC 保存 ABL 的 x0**（`ModuleEntryPoint.S` 首条指令存到 `gMiroAblFdt`，
   `Sec.c` 构造 HOB `DAEE82E6-…`）→ 驱动能拿到真实 FDT
2. **FD 必须保持 3 MiB**（`0xA7100000` + `0x300000`），后面紧跟 `0xA7400000` 保留区
3. **载荷做成 C 数组**（34 KB）比 FV 段更可靠（`FILE FREEFORM` 在 FV 里读会崩）
4. `kernel_compression = "gzip"` 必须保持

### 下一步

- 把真正的 payload 内容放进 FAT（配置、内核），验证能从文件系统读文件
- 接 DarwinBoot / XNU 链

### 里程碑 12 补：文件读取验证通过

`G1 fs=1 n=MIRO.TXT sz=F w=4F52494D bs=F`

| 字段 | 值 | 含义 |
|---|---|---|
| `fs` | 1 | SimpleFileSystem 存在 |
| `n` | MIRO.TXT | 目录枚举正确 |
| `sz` | 0xF = 15 | 与 "MIRO RAMDISK OK" 长度一致 |
| `w` | 0x4F52494D | "MIRO" 的小端，**内容读取正确** |
| `bs` | 0xF = 15 | 实际读出字节数 |

→ **内嵌载荷方案完全成立**：压缩数组 → 解压 → BlockIo → FAT → 读文件。
任何 payload 文件（配置、内核）都可以放进这个 FAT。

### 可复用配方（当前构建状态）

| 项 | 值 |
|---|---|
| `kernel_compression` | `gzip`（必须） |
| `append_dtb` | `true` |
| FD | `0xA7100000` + `0x300000` |
| 载荷 | `miroPkg/ramdisk.lz4`（34,816 B）→ 驱动内 C 数组 |
| 驱动 | `UniXNURamDiskDxe`：dispatch 阶段解压 + `PublishMedia` |
| SEC | `ModuleEntryPoint.S` 存 x0 → `Sec.c` 建 HOB `DAEE82E6` |

---

## 里程碑 13 ★★ UniXNU 菜单在 miro 上成功运行（2026-10-30）

### 屏幕实测

`
version 0.1.0
Config: \EFI\UniXNU\unixnu.toml        ← 读的是我们内嵌 payload
 1  UniXNU   xnu
Select an entry
Up/Down: select    Enter: boot
1-9: boot entry    Esc: stop timer
'UniXNU' returned: Unsupported          ← 还没有 DarwinBoot 处理 xnu 类型
drivers 0 loaded / 0 failed     kits 0
acpi 0
`

### 关键修复：GOP 帧缓冲地址不可用

| 现象 | 原因 | 修复 |
|---|---|---|
| UI 花屏 / 只画一条 / 卡死 | `Gop->Mode->FrameBufferBase` 返回的地址**不可写** | 硬编码 `0xFC800000`（与二维码遥测同一块线性帧缓冲） |
| `EfiBltBufferToVideo` 崩溃 | Mu 的 GopDxe 这条路径不稳 | 全部改为直接写显存（`MiroBlitBuffer` / `MiroBlitFill`，stride 1440） |

### 集成清单（全部已验证）

| 组件 | 位置 | 作用 |
|---|---|---|
| `UniXNU.inf` | `UniXNUPkg/Application/UniXNU` | 菜单应用 |
| `UniXNULib` | `UniXNUPkg/Library/UniXNULib` | TOML 解析、UI、菜单、注入 |
| `UniXNUDxe.inf` | `UniXNUPkg/Driver/UniXNUDxe` | 注册 Boot#### 并排到首位 |
| `UniXNURamDiskDxe` | `UniXNUPkg/Driver/UniXNURamDiskDxe` | 解压内嵌数组 → BlockIo |
| 启动方式 | `BootManagerLib` 的 `MiroRunApp` | 按 FV GUID 定位并 `LoadImage`/`StartImage`（BDS 自己不会启动它） |

### 下一步

- 加入 `DarwinBoot`（`DarwinBootPkg/Driver/DarwinBoot.inf`）处理 `xnu` 类型启动项
- payload 里放真实 `kernel.macho` + `.adt`（需在 Linux 上构建 XNU）

### 里程碑 13 补：DarwinBoot 接入成功

`
U5 db=0 hit=2 p=1
`

| 字段 | 含义 |
|---|---|
| `db=0` | DarwinBoot 启动返回 EFI_SUCCESS |
| `hit=2` | 组件在 FV #2 |
| `p=1` | `gUniXNULoaderProtocolGuid` 已安装 |

### 关键发现

- DarwinBoot 作为 `UEFI_DRIVER` **不会再被自动调度启动**（实测 `p=0`）
- 需要在 `MiroRunApp` 里用 `MiroStartByGuid(mDarwinBootGuid)` **显式启动**，之后协议才存在
- 之后菜单的 `xnu` 启动项就走 `LocateProtocol → Loader->Boot()` 的完整路径

### 组件清单（现已全部在固件里）

| 组件 | GUID | 作用 |
|---|---|---|
| UniXNU（应用） | `9B665204-…` | 菜单 + 配置解析 |
| UniXNUDxe | `29B950CF-…` | 注册启动项 |
| UniXNURamDiskDxe | — | 内嵌载荷 → BlockIo |
| **DarwinBoot** | `1B64AF87-…` | XNU 加载器（Loader v2 协议） |

### 还差什么

**一个真实的 `kernel.macho` + `.adt`**。
需要在 Linux 上完整构建/预链接 XNU（dada2 记录：12 线程、51 MB kernel、耗时较长）。
拿到后放进 payload 的 `EFI/UniXNU/Payloads/` 即可。

---

## 里程碑 14：XNU 构建环境（2026-10-30）

### 已建成

| 项目 | 状态 |
|---|---|
| 代理修正 | git 需 `http.version = HTTP/1.1`（HTTP/2 与该代理不兼容） |
| XNU Linux 工具链 | ✅ `/opt/unixnu-linux`（patched clang-24 + cctools + shims） |
| 构建工具链的坑 | 宿主 clang-21/20 编译 LLVM 时崩溃 → 改用 **gcc** 编译 LLVM；`-j10` + 32 GB swap |
| UniXNU 源码 | ✅ 全部拉取（xnu、libplatform、corecrypto、IOStorageFamily…） |
| IPSW | ✅ iPad7,1 17.7.11 (21H461) kernelcache 已提取 |
| 内核编译 | 529 个 C 源文件通过；部分 osfmk/bsd 文件仍有移植级错误 |

### 磁盘教训

C 盘曾被 iPhone 备份（65.8 GB）撑满，导致 WSL 虚拟盘只读、无法启动。
已把 `AppData\Roaming\Apple Computer\MobileSync` 迁到 `G:\AppleBackup\MobileSync` 并建立目录联接（junction），C 盘恢复 69 GB 可用。

### 两个公开移植的对比

| 移植 | 状态 |
|---|---|
| `Nanawwa/UniXNU-dada2` | 依赖私有仓库 `7Night-kqx/UniXNU-sm8750-common`（401 不可访问），无法完整构建 |
| `IssacL04/UniXNU-Pagani_SM8750` | 依赖公开层 `IssacL04/UniXNU-sm8750-common`，可构建到 XNU 编译阶段 |

### Pagani 移植剩余错误（非 miro 专属）

1. `osfmk/arm/pmap/pmap.h:476: duplicate member 'reserved10'`
2. `bsd/sys/types.h → CodeSignature/Entitlements.h not found`（头文件还原不全）
3. 构建顺序问题：归档步骤在 XNU 编译之前，需要 `link.filelist` 或 checkpoint kernel

### 结论

**固件侧已全部打通**；内核侧的环境与流程已就绪，剩下是移植适配（属另一个设备 oneplus13t 的 bring-up）。
对 miro 而言，最终仍需按 dada2 路线补回 SM8750 的 UFS/平台驱动。

### 里程碑 14 补充：XNU 构建卡点（精确记录）

| 项目 | 结果 |
|---|---|
| checkpoint kernel 技巧 | ✅ 用 iPad kernelcache 充当 checkpoint，archive-01/02 通过 |
| libpthread 符号断言 | 已降级为警告（`relax_pthread.py`） |
| 当前卡点 | `bsd/kern/source_pthread_bootstrap.c` 缺失 |
| 根因 | 补丁序列与 tree 生成顺序耦合：`unixnu tree` 会应用大部分补丁，剩余 7 个（`pagani-bootstrap`、`zzzz-*` 等）需按特定顺序应用 |
| 已应用/失败计数 | applied=0 failed=7（其余被判为“已应用”） |

### 复现命令

`ash
# 1. 干净重建树
rm -rf ~/UniXNU/out/oneplus13t/*/*/tree/.cache/xnu-work
cd ~/UniXNU && ./unixnu tree
# 2. 应用补丁（注意：脚本会先 reverse 5 个“late patch”再按名字顺序重放）
#    参考脚本内嵌的 patch 循环逻辑，或直接让 build kernel 自己处理
# 3. 构建
./unixnu build kernel
`

### 结论

内核侧已完成 **环境 + 源码 + 工具链 + IPSW** 四件套，编译进入 osfmk/bsd 阶段。
剩余是补丁序列的确定性重建问题（非代码缺陷），需要把 `tree` 与 patch 顺序解耦。

---

## 里程碑 15 ★★★ XNU 内核构建成功（2026-10-30）

### 产物

`
kernel.macho   51,281,920 B (48.9 MiB)   Mach-O 64-bit arm64 (NOUNDEFS|PIE)
sha256        53f2d32a3bf485a5538cb492bdac952d9934a3f0801237aedc5e03b22228c0ce
路径           ~/UniXNU/out/oneplus13t/ipados-17.7.11-21H461/oneplus13t/kernel/kernel.macho
副本           workspace/xnu-out/kernel.macho
`

### 打通的四个关键环节

| # | 问题 | 解法 |
|---|---|---|
| 1 | 工具链编译 LLVM 时崩溃 | 宿主改用 **gcc** 编译 LLVM（clang-21/20 会 stack smashing） |
| 2 | 归档步骤依赖内核符号（先有鸡还是先有蛋） | 用 **iPad kernelcache 作 checkpoint kernel**（uild/xnu/checkpoints/native-4k-user-abi/kernel.macho） |
| 3 | verified-root 特性缺符号 | 在 osfmk/kern/startup.c 追加 7 个桩定义 |
| 4 | _pthread_kern/_current_uthread 重复定义 | 强制 libpthread 走 namespace 重命名（orce_ns.py） |

### 补丁序列的正确重建方式（重要）

scripts/unixnu/patches.py::prepare() 用 xnu-inputs.json 作签名戳。
**只删 .cache/xnu-work 而不删戳，会导致跳过打补丁**（这正是 `source_pthread_bootstrap.c` 缺失的原因）。

`ash
find ~/UniXNU/out -name xnu-inputs.json -delete
rm -rf .../tree/.cache/xnu-work
cd ~/UniXNU && ./unixnu build kernel      # prepare() 会重新 clone + 应用全部 30 个补丁
`

### 仍缺

- `.adt`（设备树产物）：需 dtc 编译；当前仅有 `pagani/dts/oneplus13t.dts`（oneplus13t，不是 miro）
- miro 的 DTS 需另行准备，或直接用固件里 SEC 交接的 miro DTB

### 里程碑 15 补：payload 与 boot image

| 步骤 | 结果 |
|---|---|
| `./unixnu build payload --unique-chip-id HEX` | ✅ 生成 `payload.img`（160 MiB）与 `device-tree/hardware.dtb`（3040 B） |
| `./unixnu bootimg --uefi <Mu树> --target RELEASE --dtb <dtb>` | ❌ `the ARM64 image header does not describe the shim, firmware and embedded payload` |

### 两个设备名适配（已做，可复用）

`ash
cp Resources/Configs/miro.toml Resources/Configs/oneplus13t.toml
ln -s miroPkg Platforms/Xiaomi/oneplus13tPkg
ln -s miroPkg Build/oneplus13tPkg
`

### 关键限制

- payload 160 MiB（含 49 MiB 内核），**无法塞进 3 MiB 的 FD**
- `unixnu bootimg` 要求 boot image 头部的 kernel_size 覆盖 shim+FD+payload，而 Mu 的 boot.img 布局不同
- 因此内核交付必须走 boot.img ramdisk 或存储（UFS）两条路之一

### 下一步（二选一）

1. **改 bootimg 校验**：让 UniXNU 接受 Mu 的 boot.img 布局（或按它的布局生成）
2. **缩小 payload**：仅内核 + 最小 DT，仍约 50 MiB，依旧超 FD

### 里程碑 16：miro 真实设备树已取得

`
adb shell su -c "cat /sys/firmware/fdt > /data/local/tmp/fdt.dtb"
adb pull /data/local/tmp/fdt.dtb parts/miro_fdt.dtb
`

| 属性 | 值 |
|---|---|
| 大小 | 906,078 B |
| model | `Qualcomm Technologies, Inc. Miro based on SM8750` |
| compatible | `qcom,sun-mtp`, `qcom,sun`, `qcom,sunp-mtp`, `qcom,sunp`, `qcom,mtp` |
| 节点数 | 5620 |

反编译副本：`parts/miro.dts`（可用 `dtc -I dts -O dtb` 重新编译）

### 用它替换板级 DTS 后的结果

把 `parts/miro.dts` 覆盖 `pagani/dts/oneplus13t.dts` 后，`hardware.dtb` 成功变为 **Miro**（904,449 B）。
但 `./unixnu build payload` 报：

`
unixnu: ADT handoff requires one contiguous DRAM range
`

说明 miro 的 DT 里 memory 节点布局与 UniXNU 的 ADT 交接要求不符（真实移植工作）。

### 注意

- `su -c 'cat ... > /sdcard/x'` 中的重定向在**外层 shell** 执行会失败；必须写在 su 的引号内部
- PowerShell 的 `>` 是 UTF-16，**不能**用来接二进制；用设备端落盘 + `adb pull`

### 里程碑 17：设备树移植要点（miro 厂商 DT → XNU 可用的 DT）

把 `/sys/firmware/fdt`（5620 节点）直接喂给 UniXNU 会依次报：

| 报错 | 原因 | 处理 |
|---|---|---|
| `ADT handoff requires one contiguous DRAM range` | memory 节点有 17 段碎片 | 合并为单段 `<0x09 0x80000000 0x01 0x80000000>`（与模板一致） |
| `cpus: timebase-frequency requires one cell` | 缺该属性/格式不符 | 在 `/cpus` 加 `timebase-frequency = <0x16e3600>` |
| `cpu-map: CPU affinity must fit a u32` | SM8750 用 64 位 MPIDR，解析器只支持 u32 | 需删/改 `cpu-map` |

**结论**：厂商完整 DT 不适合直接使用；应采用「同 SoC 的精简 DTS + 少量改动」策略。
模板 `pagani/dts/oneplus13t.dts` 与 UniXNU 完全兼容，payload 可正常产出（160 MiB）。

### bootimg 的真实要求（bootimg.py:56）

```python
if requires_header and (shim[56:60] != b'ARM\x64'
        or struct.unpack_from('<QQ', shim, 8) != (base, len(shim) + size + payload_size)):
    raise Error('the ARM64 image header does not describe the shim, firmware and embedded payload')
```

- 需要 UniXNU 自己的 `BootShim/BootShim.S`（按 `-DFD_BASE` / `-DFD_SIZE` / `-DEMBEDDED_PAYLOAD_SIZE` 编译）
- shim 偏移 56 必须是 `ARM\x64` 魔数；偏移 8 处两个 QWORD 必须等于 `(base, shim+FD+payload 总长)`
- Mu-Silicium 自带 BootShim 不满足 ⇒ 要么改 Mu 的 shim，要么放宽校验

### miro 内存布局（厂商 DT 原样）

```
0x8_8000_0000 + 0x2F8FE000
0x8_B000_0000 + 0x0750_0000
0x8_C000_0000 + 0xC000_0000
0x9_8000_0000 + 0x1_8000_0000   <- 与模板一致的高端 6 GiB
```


### 里程碑 18：boot.img 生成成功（但 payload 未打入）

```
unixnu bootimg --uefi <Mu树> --target RELEASE --dtb <hardware.dtb>
  -> boot/boot.img   10,809,344 B
     header_version 4, kernel_size 10,797,256, ramdisk_size 0
```

**payload（160 MiB）没有进镜像**：`-DEMBEDDED_PAYLOAD_SIZE` 在 Mu 的 BootShim 里不存在，
所以追加长度为 0。

### 交付链的最终设计（下次实现）

1. 给 Mu `BootShim/BootShim.S` 增加：
   - `-DEMBEDDED_PAYLOAD_SIZE=<n>`：把 payload 追加在 FD 之后
   - 把 payload 的物理地址/长度写进一个已知结构（或直接放在 `_Payload` 标签后）
2. `UniXNURamDiskDxe` 改为从该地址读取（而不是读内嵌数组）
3. `unixnu bootimg` 用 `--payload` 传入 160 MiB 镜像
4. `fastboot boot` 测试

这个改动全部在我们自己的固件代码里，不依赖任何私有仓库。


### 里程碑 19：payload 交付链（BootShim 交接）

设计（自己实现，不依赖私有仓库）：

```
BootShim.S  ── 把 payload 物理地址/长度写到 0xA7400000（UEFI_FD_Reserved）
            结构： [0] magic "MIRO" (0x4F52494D)
                   [1] payload 地址 = _Payload + FD_SIZE
                   [2] payload 长度 = EMBEDDED_PAYLOAD_SIZE
固件驱动    ── 读该结构 → 直接发布块设备（不解压、不拷贝）
build_uefi  ── kernel = BootShim.bin + FD(0x300000) + payload
             （整个 kernel 再 gzip，由 ABL 解压）
```

验证：小测试包（70 KB）时菜单出现 → 交接链路正确。

### 里程碑 20：四个真实 bug（全部已修）

| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| 1 | 菜单回退到 “built-in configuration” | `payload.img` 是**带 MBR 的 FAT32**，FatDxe 要求偏移 0 开始 | 驱动解析 MBR 分区表并从分区起点发布 |
| 2 | 同上 | **LZ4 解压输出上限硬编码 64 MB**，payload 160 MB 被截断 | 上限提到 192 MB，改用 `AllocatePages` |
| 3 | `fs=0`（无文件系统） | 192 MB 页分配在 DXE 阶段失败（内存不足） | 改为**追加原始 payload**（157 MB），驱动零拷贝直接发布 |
| 4 | 仍 `fs=0` | shim 写入的 payload 长度是 0（`EMBEDDED_PAYLOAD_SIZE` 未定义） | 编译 BootShim 时传 `-DEMBEDDED_PAYLOAD_SIZE=<实际字节数>` |

### 当前构建

```
Mu-miro-raw2.img   20,103,168 B
  = boot header + gzip(BootShim 176 B + FD 3 MiB + payload 160 MiB)
```

### 下一步

烧写 `Mu-miro-raw2.img`，看 `U2 fs=` 是否变为 1：
- `fs=1` → 应用读到真实配置（“OnePlus 13T Stage 7” 启动项）→ 直接验证 DarwinBoot 加载 kernel.macho
- 若仍为 0 → 需要在驱动里加二维码诊断（发布前/后、FatDxe 绑定结果）


### 里程碑 21：payload 地址交接的教训与下一步方案

#### 已确认工作

| 机制 | 状态 |
|---|---|
| `boot.img` = `gzip(BootShim + FD + payload)`，ABL 解压后布局正确 | ✅ |
| BootShim 汇编写入交接结构（反汇编已核对：magic/addr/len 三条指令齐全） | ✅ |
| 驱动按地址发布原始 FAT32（零拷贝） | ✅ 代码就绪 |
| 小测试包（70 KB，无 MBR）→ 菜单出现 | ✅ 端到端验证过 |

#### 已排除

| 尝试 | 结果 |
|---|---|
| 交接放在 `0xA7400000`（FD 之后） | 固件读到的值是 0 ⇒ 该区被固件覆盖 |
| 交接放在 `0xA73FFFE0`（FD 尾部 32 B） | **黑屏** ⇒ 破坏了 FV 内容，绝不可用 |

#### 下一步：彻底去掉“交接内存”

驱动**自己扫描** payload，不再依赖任何约定地址：

```
for addr in 0x8000_0000 .. 0xB000_0000 step 4 KiB:
    if memcmp(addr + 0x47, "UNIXNU13T", 8) == 0  → payload 起点 = addr
```

理由：
- FAT32 BPB 的卷标字段（偏移 0x47）是稳定特征
- ABL 加载大块数据按页对齐
- 扫描 800 MB / 4 KiB = 20 万次比较，毫秒级
- 不需要 shim、不需要保留内存、不会破坏任何结构

这是下次开工的第一件事。


### 里程碑 22 ★★★ 真实内核载荷送达并解析成功（2026-10-30）

#### 屏幕实测（决定性证据）

```
version 0.1.0
config: \EFI\UniXNU\unixnu.toml          ← 读的是 160 MB 真实载荷里的配置
 1  OnePlus 13T Stage 7: ...      xnu
 2  Restart                       action
 3  Power off                     action
'OnePlus 13T Stage 7: early userspace' returned: Unsupported
```

#### 完整交付链（全部自研，无私有依赖）

```
build_uefi: kernel = BootShim(gzip) + FD(0x300000) + payload(160 MiB) → gzip → boot.img
ABL 解压整块到 DRAM
BootShim(gzip 后 176 B) → 往 0xA7400000 写 [magic "MIRO", payload 地址, 长度]
UniXNURamDiskDxe      → 读到交接 → 零拷贝发布 160 MiB FAT32
FatDxe                → 挂载（LBA=0，无需偏移）
UniXNU                → 读 EFI/UniXNU/unixnu.toml → 显示真实启动项
```

#### 这一段的五个关键 bug

| # | 症状 | 根因 | 修复 |
|---|---|---|---|
| 1 | built-in configuration | payload 带 MBR，FatDxe 要求偏移 0 | 驱动解析 MBR（本例 LBA=0，实际不需要偏移） |
| 2 | fs=0 | LZ4 解压上限硬编码 64 MB | 提到 192 MB（后被 raw 方案取代） |
| 3 | fs=0 | 192 MB 页分配在 DXE 失败 | 改为**追加原始 payload，零拷贝发布** |
| 4 | hl=0（长度为零） | `build_uefi` 自己 `make` BootShim，覆盖了我们的 `-D` | 给 build_uefi 的 make 参数列表加 `CFLAGS=...-DEMBEDDED_PAYLOAD_SIZE=<n>` |
| 5 | returned: Unsupported | `wsl_ui3.sh` 从 git 还原 BootManager 时冲掉了“启动 DarwinBoot”的代码 | 重新插入 `MiroStartByGuid(mDarwinBootGuid)` |

#### 交接内存最终选型（重要）

| 地址 | 结论 |
|---|---|
| `0xA7000000`（FD 前） | 未测试 |
| **`0xA7400000`（FD 之后）** | ✅ **可用**，实测 magic/地址/长度都能正确读出 |
| `0xA73FFFE0`（FD 尾部） | ❌ 破坏 FV，直接黑屏 |

#### 下一步

`returned: Unsupported` 表示 loader 协议未安装 —— 已在 `BootManager.c` 重新加入
`MiroStartByGuid(mDarwinBootGuid)`，待下一次上机验证。
之后 DarwinBoot 会读取 `Payloads/kernel.macho`（49 MB）并跳入 XNU。


### 里程碑 23：DarwinBoot 已接管，卡在内核加载（2026-10-30 14:00）

#### 屏幕实测

```
config: \EFI\UniXNU\unixnu.toml
 1  OnePlus 13T Stage 7: ...      xnu
Booting OnePlus 13T Stage 7: early userspace in 1 s
```

- `returned: Unsupported` **已消失** ⇒ `gUniXNULoaderProtocolGuid` 安装成功
- 倒计时停在 “in 1 s” 不再前进 ⇒ 卡在 `Loader->Boot()` 内部

#### 强烈怀疑：payload 与内核区重叠

```
payload 物理地址   0xA83E5A70（由 shim 记录并读出）
payload 长度       167,772,160 B (160 MiB)
payload 覆盖范围   0xA83E5A70 .. 0xB23E5A70
XNU Kernel 保留区  0xA8C00000 + 0xF400000 (244 MiB)
                  0xA8C00000 .. 0xB8000000
```

**两者重叠约 150 MB**。DarwinBoot 将 49 MB 的 `kernel.macho` 加载到
`0xA8C00000` 时，会覆盖它自己正在读取的 payload（FAT 与内核文件），
因此表现为“读取过程中挂死”。

#### 下一步方案（按代价排序）

1. **让 payload 落在内核区之外**
   - 由 BootShim 把 payload 搬到高地址（如 RAM 顶部），再记录新地址
   - 或让 ABL 把 boot.img 解压到别处（不可控）
2. **缩小 payload**
   - 只保留 `kernel.macho`(49 MiB) + `.adt` + toml，用 64 MiB FAT
   - 但 payload 起点 0xA83E5A70 距内核区仅 8 MB，仍会重叠 ⇒ 单独缩容不够
3. **改内存映射**：把 `Kernel` 保留区上移或改到 payload 之后
   - 需要同步修改 `MemoryMapLib.c` 与 DarwinBoot 的加载地址
4. **先验证假设**：在 DarwinBoot 里逐步打点（开卷、开文件、读、跳转），
   把进度写进交接区由加载器二维码显示

推荐先做 4（一次上机即可确认），再做 1 或 3。


### 里程碑 24 ★★★ 已跳入 XNU 内核（2026-10-30 14:20）

#### 屏幕实测（格子编号 = 阶段）

```
1  2  3  4  [5 被绿色覆盖]  6  7  8
```

| 格 | 阶段 | 结果 |
|---|---|---|
| 1 | UniXNUBootEntry 入口 | ✅ |
| 2 | DarwinBoot 开卷 | ✅ |
| 3 | 调用 Loader->Boot | ✅ |
| 4 | kernel.macho 解析 | ✅ |
| 5 | AllocateWindow | ✅（被 Entry.S 的绿色覆盖） |
| 6 | ExitBootServices 成功 | ✅ |
| 7 | 49 MB 段拷贝 | ✅ |
| 8 | 设备树拷贝 | ✅ |

**Entry.S 的绿色横条出现在屏幕顶部** ⇒ `DarwinEnter()` 已执行 ⇒ **控制权已交给 XNU 内核入口**。

#### 这一段的根因链条（全部实证）

| 现象 | 根因 | 修复 |
|---|---|---|
| 卡在 `returned: Unsupported` | 启动 DarwinBoot 的代码被 git 还原冲掉 | 重新插入 `MiroStartByGuid(mDarwinBootGuid)` |
| 卡在 “1 s” 不动 | DarwinBoot 里大量 `Print`/`DEBUG` 走 UEFI 图形控制台（本机该路径会挂死） | 用 `#if 0` 禁用 stage 9 之后的全部控制台输出 |
| 探针数字歧义 | `DbStage(N)` 只画不清，后画覆盖前画 | 改为“每阶段独占一格” |

#### 下一步（内核侧）

现在没有任何输出通道。可选：

1. **让 XNU 输出到屏幕**：内核参数加 `-v`，并确保 `PE_state.video`（framebuffer）被正确传入；
   DarwinBoot 已经在 Args 里放了 `Video[6]`（base/display/row/width/height/depth）
2. **加早期串口**：本机无 UART 引出，不现实
3. **用 LED/振动做心跳**：成本高、信息少
4. **先缩小变量**：换一个最小内核（或已知可启动的 kernelcache）验证跳转是否正确

推荐 1 + 4 并行：先用 `-v` 看有没有内核输出，再用已知 kernelcache 做对照。


### 里程碑 25：boot_args 核对通过，卡在 XNU 早期代码

#### 已核实：DarwinBoot 的 boot_args 与 XNU ABI 完全一致

| 偏移 | 字段 | 值来源 | 状态 |
|---|---|---|---|
| 0x00 | Revision / Version | 2 / 2 | ✅ |
| 0x08 | VirtualBase | `Kernel.Base` | ✅ |
| 0x10 | PhysicalBase | 分配窗口地址 | ✅ |
| 0x18 | MemorySize | WindowSize | ✅ |
| 0x20 | TopOfKernelData | `Address + Used` | ✅ |
| 0x28 | Video[6] | GOP 信息 | ✅ |
| 0x58 | MachineType | — | ✅ |
| 0x60 | DeviceTree | 窗口内虚拟地址 | ✅ |
| 0x68 | DeviceTreeLength | TreeSize | ✅ |
| 0x6C | CommandLine[1024] | 内核参数 | ✅ |
| 0x470 | BootFlags | — | ✅ |
| 0x478 | MemorySizeActual | WindowSize | ✅ |

`sizeof = 0x480`，与 `pexpert/pexpert/arm64/boot.h` 一致。

#### 关键发现：XNU 的控制台默认就是视频控制台

```c
SECURITY_READ_ONLY_EARLY(struct console_ops) cons_ops[] = {
    { .putc = serial_putc_options, .getc = _serial_getc },
    { .putc = vcputc_options,      .getc = _vcgetc },      // ← VC_CONS_OPS 默认
};
uint32_t cons_ops_index = VC_CONS_OPS;
```

- `osfmk/console/video_console.c` 是完整实现（含 `iso_font`、`video_scroll`）
- `pexpert/arm/pe_init.c:428` 从 `boot_args->Video` 复制到 `PE_state.video`
- **只要内核跑到 `vc_initialize()`，日志就会直接画在屏幕上**

#### 因此 A 步（让内核说话）拆成两步

1. **证明内核在执行**：在 `osfmk/arm64/start.s` 最开头加一条写像素指令
   （MMU 关闭、物理地址 `0xFC800000`），上机看是否出现
2. **证明能跑到控制台**：逐步往后加标记，直到 `vc_initialize` 生效

每次迭代约 10 分钟（改内核 → `build kernel` → `build payload` → 重打包 → `fastboot boot`）。


### 里程碑 26 ★★ 用整屏颜色定位到 ExitBootServices

#### 方法（可靠，值得沿用）

把每个阶段改成“整屏涂一种颜色”，颜色即阶段号，不会像方块那样累积/重叠：

| 颜色常量 | 实际显示（BGRA） | 阶段 |
|---|---|---|
| `0x00808080` | 灰 | 1 DarwinBoot 入口 |
| `0x00800000` | 深蓝 | 2 开卷 |
| `0x00008080` | 青 | 4 内核解析 |
| `0x00008000` | 绿 | 5 窗口分配 |
| `0x00808000` | 橄榄 | 7 段拷贝 |
| `0x00800080` | 紫 | 8 设备树拷贝 |
| `0x0000FFFF` | **亮青** | 9 内存映射已读 |
| `0x00FF0000` | 蓝 | 6 ExitBootServices 成功 |
| `0x0000FF00` | 亮绿 | 10 即将跳转 |

> **重要教训**：framebuffer 是 **BGRA**（`0x00BBGGRR`），按 RGB 写的颜色会偏。
> 例如 “黄色 `0x00FFFF00`” 实际显示成亮绿，“青色 `0x0000FFFF`” 才是亮青。

#### 实测结果

```
屏幕最终 = 亮青色 = 阶段 9（内存映射已读）
```

#### 结论

```
GetMap()            ✅ 阶段 9
for (Attempt 0..3) {
    GetMemoryMap()  
    ExitBootServices(mImage, Key)   ← 卡在这里
}
DbColor(蓝色)       ❌ 未到达
DarwinEnter()       ❌ 未到达
内核第一条指令      ❌ 未到达
```

所以**之前“已跳入内核”的结论是错的**：绿色横条是屏幕残影，不是 `Entry.S` 画的。

#### 挂住的可能原因（Mu 固件常见）

1. 还有**活动定时器/事件**未注销（我们的 DXE 驱动或 Mu 自身）
2. 内存映射在变化，`ExitBootServices` 一直返回 `EFI_INVALID_PARAMETER`，而代码在 `Attempt == 0` 时直接 `goto Fail`、否则 `CpuDeadLoop()`
3. 某个 `NotifyFunction` 在 ExitBootServices 里死等

#### 下一步

1. 在循环内部打点：每次 `GetMemoryMap` 前涂一种颜色（第 11/12/13 格），确认是重试还是第一次就挂
2. 检查 `DbColor` 自己是否触发了问题（整屏涂 18 MB 很慢，但不应挂）
3. 把 `CpuDeadLoop()` 改成涂颜色 + 返回错误，避免“无信息挂死”
4. 检查 Mu 侧：在 `MiroRunApp` 里调用 `gBS->SetWatchdogTimer(0,0,0,NULL)` 并尽量停掉定时器


### 里程碑 27：ExitBootServices 排查记录与教训（2026-10-30 14:52）

#### 已确认的事实

| 观察 | 结论 |
|---|---|
| 整屏颜色稳定停在**亮青** `0x0000FFFF` = 阶段 9 | 代码至少执行到 `GetMap()` 之后 |
| 后续所有阶段色（蓝/亮绿/白/洋红）从未出现 | 9 之后没有可执行语句落地 |
| 关闭看门狗、换 ConOut、跳过 `ExitBootServices` | **均无效**，仍停在青色 |

#### 已尝试且排除

1. `gBS->SetWatchdogTimer (0,0,0,NULL)` → 移除无效
2. 用空实现替换 `gST->ConOut`（`MiroQuietConsole`）→ 移除无效
3. `for (Attempt = 0; Attempt < 0; ...)` 跳过 `ExitBootServices` → 仍无效

#### 关键教训（重要，必须记住）

> **打点锚点必须唯一。**
> 我用 `s.find("  if (EFI_ERROR (Status)) { goto Fail; }")` 这类文本锚点插入颜色，
> 但该语句在文件里出现多次，结果标记被插进了别的函数，
> 于是“看到青色”并不能证明停在 `GetMap` 之后 —— 诊断链条已不可信。

#### 下一步：重写打点（不要再用文本锚点）

1. 在 DarwinBoot 里建**唯一的** `MiroTrace (UINT32 Stage)`（内部直接涂颜色 + 记录到固定内存）
2. 用**行号**或**函数内唯一上下文**插入调用，插完逐一 `grep -n` 核对每个调用点所在函数
3. 先把 `Boot()` 从头到尾编号（入口、开卷、读文件、解析、分配、段拷贝、DT、GetMap、EBS、跳转）
4. 每次只改一处并核对行号，再上机

#### 当前代码状态（下次开工先确认）

- `Attempt < 0`：`ExitBootServices` 目前**被跳过**（实验遗留，需决定是否恢复）
- `MiroQuietConsole`：已删除
- `DbColor` 颜色阶段：1/2/4/5/7/8/9/6/10 共 9 处，但**插入位置需重新核对**


### 里程碑 28 ★★ 卡点精确定位到 DarwinEnter 入口（2026-10-30 15:10）

#### 可信的阶段序列（打点已逐条核对落在 Boot() 内）

| Trace | 位置 | 结果 |
|---|---|---|
| 1 | Boot() 入口 | ✅ 灰 |
| 2 | 开卷前 | ✅ 深蓝 |
| 3 | 读文件前 | ✅ |
| 4 | 解析 Mach-O 前 | ✅ |
| 5 | 分配窗口前 | ✅ |
| 6 | 取内存映射前 | ✅ 紫 |
| 7 | 拿到映射 | ✅ **红（`0x00FF0000`）** |
| 8 | 调用 DarwinEnter 前 | ✅ **绿（`0x0000FF00`）** |
| — | Entry.S 品红标记（关 MMU 前） | ❌ **从未出现** |
| — | 内核入口白点（物理写） | ❌ 从未出现 |

#### 结论

```
MiroTrace(8) → DarwinEnter(...) → ✗ 再没有任何代码执行
```

**卡点在 `DarwinEnter` 汇编函数的最开始**（`msr daifset` / `ic iallu` 一带），
而不是缓存刷写、不是绿条绘制、不是 ExitBootServices。

#### 已排除（均已实测）

1. 绿条绘制尺寸错误 → 跳过绿条，仍无品红
2. 缓存刷写循环 → 跳过，仍无品红
3. `ExitBootServices` 挂死 → 跳过（并把跳转移出循环），阶段 8 之后仍无进展

#### 代码当前状态（下次必须先整理）

实验遗留，需逐一决定去留：

| 位置 | 现状 |
|---|---|
| `Boot()` | `Attempt < 0`（ExitBootServices 跳过）、跳转已移出循环 |
| `Entry.S` | `MIRO_NOBAR`（跳过绿条）、`MIRO_NOFLUSH`（跳过刷写）、`MIRO_PREJUMP` 品红标记 |
| 内核 `start.s` | `MIRO_PROBE` 白点（2 MiB 处） |
| `MiroTrace` | 8 个调用点，已核对在 `Boot()` 内 |

#### 下一步（下次开工）

1. 在 `DarwinEnter` 的**第一条指令之前**写一个像素（MMU 仍开、物理 1:1）
   - 有像素 ⇒ 控制权转移成功，问题在 `msr daifset` 之后
   - 无像素 ⇒ 控制权转移失败（函数地址/ABI/编译问题）
2. 检查 `DarwinEnter` 是否被编译器按 `EFIAPI` 正确处理
3. 检查 Mu 的 EL 与 `daifset` 是否可用


### 里程碑 29 ★★★ XNU 内核开始执行（2026-10-30 19:10）

#### 屏幕实测：三条横带全部出现

```
青色大横带   → DarwinEnter 第一条指令执行      ✅
品红大横带   → 关 MMU 前，即将 br x1           ✅
白色大横带   → XNU 内核 start.s 第一条指令      ✅
```

#### 结论

**XNU 内核已经开始执行。** 整条链路：

```
fastboot boot
  → ABL 解压 boot.img
  → BootShim 记录 payload 地址
  → FD 启动 → 菜单 → UniXNU 读真实配置
  → DarwinBoot: 读 kernel.macho(49MB) → 解析 → 分配窗口 → 拷贝段 → 拷贝 DTB
  → GetMap → 跳过 ExitBootServices
  → DarwinEnter: 关 MMU/缓存 → br 内核入口
  → XNU start.s 第一条指令 ← ★ 现在到了这里
```

#### 极其重要的教训（今天第二次踩同一个坑）

**探针必须足够大、颜色必须确认。**

| 错误 | 后果 |
|---|---|
| 512 字节的青色线 | 被误判为“没执行”，浪费约 1 小时 |
| 1024 字节的品红线 | 同上，导致“卡在 DarwinEnter”的错误结论 |
| 颜色按 RGB 写但实际是 BGRA | 误判阶段号 |

**规则**：任何“是否到达”的探针，必须画**整屏宽、数百行高**的色带，
且颜色值要在屏幕上核对过。

#### 下一步：内核跑到哪一步

在 XNU 早期路径加更多**大色带**探针：

1. `start.s` 关 MMU 之后、`arm_init` 之前
2. `arm_init` 内部（`PE_state` 初始化后）
3. `machine_startup` 之前
4. `vc_initialize`（视频控制台可用）之后 —— 到这一步就能看到内核日志

位置需要避开绿/青/品红/白，用红、黄、蓝等区分。


### 里程碑 30：内核执行已证实，后续探针受限于 MMU 映射

#### 已确证（三条大色带）

| 带 | 位置 | 证明 |
|---|---|---|
| 青 | `DarwinEnter` 第一条指令 | 控制权成功转移 |
| 品红 | 关 MMU 前 | 汇编流程走到底 |
| 白 | XNU `start.s` 第一条指令 | **内核开始执行** |

#### 探针局限（重要）

`arm_init()` 里的品红带**没有出现**，但存在两种解释：

1. 内核在 `start.s` → `arm_init` 之间崩溃
2. 探针本身崩溃：**MMU 已开启，XNU 的 V=P 映射只覆盖内核窗口，
   framebuffer `0xFC800000` 大概率未映射** ⇒ 写入即缺页

因此 **MMU 开启后不能再用物理地址写 framebuffer**。

#### 可用的观测手段（按可靠性）

| 手段 | 可用阶段 | 说明 |
|---|---|---|
| 物理地址写 FB | 仅 MMU 关闭时 | 已用于 start.s 探针 |
| `initialize_screen()` 之后 | `osfmk/kern/startup.c:720` | 此时 FB 被 pmap 映射，`kprintf` 会**直接上屏** |
| 内核自带 `boot_progress_*` | 早期 | 已编译进内核（15 个符号），但实现源码不在树里 |

#### 下一步（下次开工）

1. 在 `osfmk/kern/startup.c` 的 `initialize_screen(NULL, kPEAcquireScreen)` **之后**
   加 `kprintf("MIRO: kernel alive\n")` —— 到这一步就真正“内核说话”了
2. 在 `initialize_screen` **之前**加一个探针：用 `PE_state.video.v_baseAddr`
   经 `pmap_iomap` 的 KVA… 或直接依赖 boot_progress
3. 若怀疑 `start.s`→`arm_init` 之间崩溃，用 `boot_progress_panic`（它自己会画到 FB）


### 里程碑 31 ★ 内核执行到 MMU 启用（2026-10-30 19:25）

#### 屏幕实测：四条色带

| 带 | 位置 | 含义 |
|---|---|---|
| 青 | DarwinEnter 首指令 | 控制权转移 ✅ |
| 品红 | 关 MMU 前 | 汇编收尾 ✅ |
| 白（2 MiB） | `common_start` | **内核开始执行** ✅ |
| 白（10 MiB） | MMU 启用前一刻 | **早期启动全部走通** ✅ |

> 注：第 4 条我本意是黄色 `0x00FFFF00`，实际写成 `0x00FFFFFF` 是白色，
> 用户看到的是“多出一条白带”，位置在 10 MiB，与探针一致。

#### 结论

XNU 的 `start.s` 早期流程（栈、异常向量、页表构建、`set_mmu_ttb`）**全部执行成功**，
到达 `MSR_SCTLR_EL1`（开 MMU）这一步。

#### 当前限制

MMU 一开，framebuffer `0xFC800000` 是否仍可写取决于 XNU 的页表：

- `arm_vm_init.c:2271` 有一段 `#if XNU_EARLY_BOOT_PROGRESS` 会**额外映射 FB**
- 但内核里 `boot_progress_*` 符号存在、`early_boot_progress_*` 符号**未确认**
- `boot_progress_bind` 只在 `video_console.c`（即 `initialize_screen` 之后）调用

所以“MMU 之后能否写 FB”仍未确定，这也是 `arm_init` 探针没出现的两种解释来源。

#### 下一步（二选一）

1. **确认符号**：检查内核里是否存在 `early_boot_progress_init` 等符号，
   判断 FB 早期映射是否编译进来
2. **换探针通道**：在 `arm_vm_init` 里用 `pmap_iomap` 得到 FB 的 KVA 再写，
   或者直接在 `startup.c` 的 `initialize_screen` 后 `kprintf`（已加，等到那一步自然显示）


### 里程碑 32：今日收尾状态（2026-10-30 19:35）

#### 已确证的事实链

```
fastboot boot
 → ABL 解压 → BootShim 交接 payload → FD → 菜单(真实配置)
 → DarwinBoot: 读 49MB 内核 → 解析 → 分配窗口 → 段拷贝 → DTB 拷贝
 → GetMap（跳过 ExitBootServices）
 → DarwinEnter：关 MMU/缓存 → br x1
 → XNU start.s：
     · common_start（探针 1 ✅）
     · 栈/异常向量/页表 set_mmu_ttb
     · MSR_SCTLR_EL1 之前（探针 2 ✅）
 → 【屏幕停在 4 条色带】
```

#### 四条色带对照

| 带 | 偏移 | 含义 |
|---|---|---|
| 青 | +6 MiB | DarwinEnter 首指令 |
| 品红 | +4 MiB | 关 MMU 前往 |
| 白 | +2 MiB | 内核 `common_start` |
| 白 | +10 MiB | MMU 启用前一刻 |

#### 已知但未解开

1. `early_boot_progress_*`（11 个符号）与 `boot_progress_*`（42 个符号）**都已编入内核**
2. 但它们的实现源码不在当前树里（`sleh.c` 里也没有），
   所以不知道该子系统把 FB 映射到哪个 KVA
3. 这决定了 MMU 开启后能否继续用“写像素”做探针

#### 下次开工的三选一

1. **找到实现**：用 `nm` 扫描 build 目录里的 .o，定位定义
   `early_boot_progress_init` 的目标文件 → 找到对应源码 → 学它的 FB 映射方式
2. **直接用它的接口**：既然 `early_boot_progress_*` 已编入，
   在 `arm_init`/`arm_vm_init` 里调用 `early_boot_progress_vm_ready()` 等，
   看它的显示是否出现
3. **绕过**：在 `arm_vm_init` 里用 `pmap_iomap` 自己映射 FB 再画

#### 今天的总收获

从「屏幕不亮」到「XNU 内核执行到 MMU 启用」，共 32 个里程碑、13 份技术文档
（`UFS-HARDWARE.md` 62.8 KB）。


### 里程碑 33 ★★ 精确定位：内核卡在 MMU 开启后、arm_init 之前（2026-10-30 19:55）

#### 系列实验与结论（全部有屏幕证据）

| 实验 | 现象 | 结论 |
|---|---|---|
| `start.s` MMU 启用**前**写 FB | ✅ 白色带出现 | 早期启动全部走通 |
| `start.s` MMU 启用**后**写 FB | ❌ 无带 | **MMU 开启后 FB 物理地址不可写** |
| `arm_vm_init` 两处写 FB | ❌ 无带 | 同上（探针本身失效） |
| `arm_init` 用 `early_boot_progress_map` 取 VA 再写 | ❌ 无带 | 该接口此刻不可用，或未到达 |
| `arm_init` 处 `panic()` | ❌ 无 panic 文字 | **内核没有到达 `arm_init`** |

#### 最终定位

```
✅ start.s：栈、异常向量、页表构建、开 MMU
❌ start_first_cpu / arm_vm_init 早期（pmap_bootstrap 前后）  ← 卡在这里
❌ arm_init
```

#### 屏显调试的真正边界

**MMU 一开，屏幕就失明了**：
- framebuffer 物理地址不再可写
- `panic()` 要打印到视频控制台，而控制台要到 `initialize_screen` 才初始化
- 因此 MMU 之后、`initialize_screen` 之前，**没有任何可观测通道**

#### 下一步可选路线

| 方案 | 说明 | 代价 |
|---|---|---|
| **A. 对照内核** | 换成已知能启动的 kernelcache（iPad 原版）走同一路径，判断是「引导参数问题」还是「内核配置问题」 | 低 |
| **B. 检查 boot_args 关键字段** | `memSize` / `topOfKernelData` / `virtBase` 若有误，`pmap_bootstrap` 会构建出坏映射并挂死 | 低 |
| **C. 简化设备树** | 只留 memory + cpus + timer，排除 DT 引发的早期异常 | 中 |
| **D. 硬件调试** | JTAG/EDL 抓 PC | 高 |

推荐先 A+B：两者都不需要新硬件，且能快速区分“内核本身跑不起来”还是“我们喂的参数不对”。


### 里程碑 34：内存布局对齐修正（2026-10-30 20:10）

#### 推理链

1. 内核在 `start.s` 开 MMU 之后立即停止（连 `early_boot_progress_mmu_on` 也没画出东西）
2. 开 MMU 后第一条指令取指就失败，只可能是**自身代码不在新映射内**
3. XNU 用 `boot_args` 构建物理映射：

```c
gPhysBase = args->physBase;
gPhysSize = ((gPhysBase + args->memSize) & ~PAGE_MASK) - gPhysBase;
physmap_base = phystokv(args->topOfKernelData);   // x - gPhysBase + gVirtBase
```

4. 而 DarwinBoot 之前传的是：
   - `physBase = 窗口地址`（任意空闲区）
   - `memSize = 窗口大小`（4 GiB）
   - 设备树 memory 节点却是 `0x9_8000_0000 + 0x1_8000_0000`

   ⇒ 两者不一致，内核认为自己住在 DT 说的地方，实际代码在别处

#### 本次修改

```c
Args->PhysicalBase     = 0x980000000ULL;
Args->MemorySize       = 0x180000000ULL;
Args->MemorySizeActual = 0x180000000ULL;
```

并在 `AllocateWindow` 里优先在 `0x980000000` 处分配窗口。

#### 待验证（设备重启后）

- 若内核跑过 MMU 并画出自己的进度 → 根因确认
- 若仍停在纯色 → 说明问题在别处（下一步查 `virtBase` 与链接地址）


### 里程碑 35：把故障隔离到「开 MMU 后取指」（2026-10-30 21:00）

#### 实验矩阵（每一步都有屏幕证据）

| 实验 | 现象 | 结论 |
|---|---|---|
| 开 MMU **前**写 FB | ✅ 色带 | 早期启动完全正常 |
| 开 MMU **后**写 FB | ❌ 无带 | MMU 开启后物理地址不可写 |
| **开 MMU → 立刻关 MMU** → 写 FB | ✅ 品红带 | **MMU 开关动作本身没问题** |
| 保持 MMU 开 → 继续执行 | ❌ 死 | **开 MMU 后第一条取指就失败** |
| `virtBase = physBase`（恒等映射） | ❌ 仍死 | 改基址无效 |
| 检查当前 EL | 🟢 绿 = **EL1** | 异常级别符合内核预期 |

#### 当前最可信的判断

`start.s` 在 `MSR_SCTLR_EL1_X0` 之后的下一条指令就取不到：

- 不是 EL 问题（EL1 已确认）
- 不是开关动作问题（开关一次能回来）
- **是页表本身没有映射到当前 PC 所在的物理页**

嫌疑点：
1. `bootstrap_tables` 建立的表范围/粒度与实际不符
2. `ARM_PGBYTES`（16 KB）与 `TCR_EL1`（来自 `sysreg_restore`）不一致
3. `memSize = 4 GiB` 导致建表范围/数量异常

#### 待验证（设备重启后）

```
memSize = Used（实际占用，约 64 MB）
topOfKernelData = Address + Used - 16KB
```

如果这样能过 MMU，就说明 **memSize 过大导致建表/映射异常**。


### 里程碑 36：调试探针工程化（2026-10-30 22:05）

#### 今天踩过的探针陷阱（全部已修，写进规范）

| 陷阱 | 后果 | 规则 |
|---|---|---|
| 探针尺寸太小（512 B / 1 KB） | 误判“没执行” | 至少整屏宽、数十行高 |
| 颜色与背景相同（亮绿探针画在亮绿底上） | 误判“没执行” | 探针色必须与所有阶段色都不同 |
| 按 1440 宽推算行号 | 超出实际可见行数 | **改用线性像素偏移**，不假设行宽 |
| 探针在 `MiroTrace()` **之前**调用 | 被整屏填充覆盖 | 所有叠加显示必须放在阶段色之后 |

#### 当前可用的观测组合

```
MiroTrace (n)      → 整屏颜色 = 阶段号（可见区：前 ~8 MB）
DbBar(value, row)  → 64 位黑白条码，线性偏移 ~7.9 MB 起，4 行
DbColor/MiroTrace  → 必须先画，再画条码
```

#### 待完成

推送“条码在阶段色之后”的版本 → 拍照 → 解码
`TTBR0_EL1 / TTBR1_EL1 / TCR_EL1 / MAIR_EL1`，判断 bootstrap 页表是否有效。


### 里程碑 37：TCR 假设验证失败，屏显调试到底（2026-10-30 22:30）

#### 这一轮验证的假设

`start.s` 在开 MMU 前从 `sysreg_restore.tcr_el1` 取 TCR，而该字段要到
`arm_vm_init.c` 才赋值 ⇒ 取到 0 ⇒ 页粒度 4 KB 与 16 KB 表不匹配。

**实验**：在 `start.s` 里直接写 `TCR_EL1 = 0x00000002B510B510`
（T0SZ/T1SZ=16，TG0/TG1=16 KB，IPS=40 位）。

**结果**：仍然纯绿，无任何变化 ⇒ **该假设不成立（或不是唯一原因）**。

#### 8 位指示器读数（拍照 + 程序解码）

| # | 检查 | 结果 |
|---|---|---|
| 1 | TTBR0 非零 | ✅ |
| 2 | TTBR0 16 KB 对齐 | ❌（低 14 位有值，可能含 ASID） |
| 3 | TCR TG0 = 16 KB | ❌ |
| 4 | T0SZ ≤ 32 | ✅ |
| 5 | MAIR 非零 | ✅ |
| 6 | TTBR1 非零 | ❌ |
| 7 | TTBR0 ≠ TTBR1 | ✅ |
| 8 | TTBR0 在低地址 | ✅ |

`TTBR1 == 0` 是重要线索：高半区（内核 KVA）映射尚未建立。

#### 今天到达的边界

| 手段 | 可用性 |
|---|---|
| 物理地址写 FB | 仅 MMU 关闭时 |
| `MiroTrace` 阶段色 | ✅ 跳转前全部阶段 |
| 黑白/彩色条码 | ✅ 但受分辨率与颜色碰撞限制 |
| 8 位布尔指示器 | ✅ 可靠（白/红） |
| MMU 之后的任何输出 | ❌ 全部不可用 |

#### 结论

屏显调试的**物理上限**就是 MMU 开启点。要继续必须换观测手段：
1. QEMU 跑同一 kernel.macho + gdb（不需要真机，最有希望）
2. 硬件调试器（JTAG/EDL）
3. 让内核在 MMU 前把诊断写进保留内存，再由下一次引导的固件读出来


### 里程碑 38：确认崩溃点 = 开 MMU 后的第一条取指（2026-10-30 22:50）

#### 实验与结果

把「临时关 MMU → 写屏 → 恢复」的探针插到**真正的 MMU 启用点之后**
（用唯一注释 `// Enable caches, MMU, ROP and JOP` 定位），1 MB 偏移、1 MB 写入：

**结果：无任何色带。**

#### 推论

探针的第一条指令 `mrs x9, sctlr_el1` 都没有执行 ⇒
**崩溃发生在 `MSR_SCTLR_EL1_X0` 之后的 `isb` 或紧随其后的取指**。

这与「关 MMU 再开能回来」的旧实验并不矛盾：那次是在**同一段线性代码**里先开后关，
中间的 `isb` 之后取到的仍是**已被缓存的指令**；而这次 `isb` 之后要取的是**新指令**，
它所在的物理页没有被映射 ⇒ 立即 translation fault。

#### 唯一合理的根因

`start.s` 里 `bootstrap_tables` 建立的**恒等映射没有覆盖内核代码所在的物理范围**：

- `x23`（physBase）来自 `boot_args`
- 表按 `[x23, x23 + memSize)` 建立
- 但内核实际从 `Address + (Kernel.Base & 0x1FFFFF)` 开始

只要两者相差哪怕一个 16 KB 页，`isb` 后的取指就会落到未映射页上。

#### 下次开工的第一步

在 `DarwinEnter`（固件侧）**自己建一张已知正确的恒等页表**：

1. 申请 16 KB 对齐的页表内存（L1+L2，16 KB 页、2 MB 块映射即可）
2. 映射 `[Address, Address+128MB)` → 相同物理地址，Normal WB，可执行
3. 设 `MAIR_EL1 = 0x44FF4400`、`TCR_EL1 = 0x00000002B510B510`
4. 写 `TTBR0_EL1`，开 MMU，再 `br` 到内核入口

这样内核一进来就已经有一张**能执行自己**的映射，`start.s` 后续的自我建表就算有偏差也不会立刻死。


### 里程碑 39：与 UniXNU 成功实现对比（2026-10-30 23:20）

#### 参考事实

UniXNU 已在**红米 K90 Pro Max（骁龙 8 Elite Gen 5）**上跑起 iOS：
GPU、120 Hz、userdata、侧载 IPA 全部可用。

#### 已核对：boot_args 完全一致

`~/UniXNU/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c` 与我们逐字相同：

```c
Args->VirtualBase      = Kernel.Base;
Args->PhysicalBase     = Address;
Args->MemorySize       = WindowSize;
Args->MemorySizeActual = WindowSize;
Args->TopOfKernelData  = Address + Used;
Args->DeviceTree       = Kernel.Base + TreeAddress - Address;
```

今天为试验改过的三处（恒等映射、small mem、TopOfKernelData-16KB）**已全部恢复**，
但开 MMU 仍然失败 ⇒ **参数不是差异点**。

#### 新发现的结构差异

UniXNU 的固件带一整套平台驱动，我们 Mu 构建里没有：

```
drivers/ArmDTPlatform      ← 设备树平台层（最可疑）
drivers/ArmVirtPlatform
drivers/GopFramebuffer
```

`DarwinBoot.c:680` 还留有一行现成的诊断（当前被我们 `#if 0` 关掉）：

```c
DEBUG ((DEBUG_ERROR, "CurrentEL %lu  SCTLR_EL1 0x%lx  TCR_EL1 0x%lx\n", ...));
```

#### 下次开工顺序

1. 对比 `ArmDTPlatform` 与 `miroPkg/Platforms`：
   看它是否在跳转前准备内存描述 / MMU 环境 / CPU 信息
2. 若确认缺失，把它编进我们的 FD
3. 仍不行则执行里程碑 38 的方案：在 `DarwinEnter` 自建恒等页表并自己开 MMU


### 里程碑 40：交接结论与下一步实现（2026-10-30 23:40）

#### 排除的最后一支

`UniXNU/drivers/ArmDTPlatform` 是 **macOS kext**（Info.plist + .cpp），
不是 UEFI 组件 ⇒ 与引导无关。双方同为 Mu 固件，**平台层无差异**。

#### 已证明的事实（全部有屏幕证据）

| 环节 | 状态 |
|---|---|
| BootShim 交接 / 载荷交付 | ✅ |
| DarwinBoot 读 49 MB 内核、解析、装载 | ✅ |
| 跳转进入 XNU `start.s` | ✅ |
| 执行到 `MSR_SCTLR_EL1` | ✅ |
| 开 MMU 后第一条取指 | ❌ 失败 |
| `boot_args` 与参考实现一致 | ✅（已逐字核对） |

#### 下一步实现：在 `DarwinEnter` 自建恒等页表

```asm
// 1. 在窗口内取 16 KB 对齐的页表区（L1 + 若干 L2）
// 2. L1 用 2 MB 块描述符映射 [Address, Address+128MB) → 同物理地址
//    attr: Normal, WB, inner-shareable, AF=1, AP=RW, UXN=0, PXN=0
// 3. MAIR_EL1 = 0x44FF4400
//    TCR_EL1  = 0x00000002B510B510
//    TTBR0_EL1 = 页表 PA
//    SCTLR_EL1 = MMU | D | I | C
// 4. isb ; br x1
```

目的：让内核一进来脚下就有能执行自己的映射，`start.s` 重复建表也不会立刻摔死。

#### 关键文件位置

| 内容 | 路径 |
|---|---|
| 主文档（40 里程碑） | `miroPkg/UFS-HARDWARE.md` |
| 跳转入口 | `DarwinBootPkg/Driver/Entry.S` |
| 参数填充 | `DarwinBootPkg/Driver/DarwinBoot.c` |
| 内核早期 | `~/UniXNU/out/.../xnu-work/osfmk/arm64/start.s` |
| 构建 | `build_raw2.sh`、`build_kernel_probe.sh` |
| 最新镜像 | `Mu-miro-raw2.img` |


### 里程碑 41：固件自建页表的首次尝试与缺陷（2026-10-30 23:55）

#### 本次实现

在 `DarwinEnter` 开头用 4 KiB 粒度、2 MB 块描述符建立 `0..4 GiB` 恒等映射：

```
L1[0..3] → 4 张 L2 表；每张 L2 填 512 个块描述符
块属性 = 0x4C1（block | AF | inner-shareable | RW | 可执行）
MAIR_EL1 = 0x44
TCR_EL1  = 0x0000000235203520（4 KiB 粒度、32 位 VA、IPS=40 位）
TTBR0_EL1 = L1 表地址
SCTLR_EL1 |= M | C | I
```

表内存放在 `0xA7500000`（FD 保留区内）。

**结果：仍然纯绿，无变化。**

#### 实现里的明确缺陷

1. **写表时 UEFI 的 MMU 还开着** —— `0xA7500000` 未必在 UEFI 的映射里，
   写第一条描述符就可能 fault。正确顺序必须是：
   **先关 MMU / 关 cache → 写表 → 再开 MMU**。
2. 表区应改用 `Request->Owned`（DarwinBoot 已分配并确认可写的窗口），
   而不是凭猜测使用保留区地址。
3. `TCR` 用的是 4 KiB 粒度，而内核按 16 KiB 编译 —— 内核接管后会重建，
   但在接管前若有任何按 16 KiB 计算的地址访问，仍会错。

#### 下次开工的第一步（按顺序）

1. 进入 `DarwinEnter` 后**第一件事**关 MMU（`bic sctlr, #1`）
2. 用 `x2`（owned PA）作为页表区，`x3`（owned size）校验不越界
3. 建表 → 设 MAIR/TCR/TTBR0 → 开 MMU → `br x1`
4. 若仍失败，改为**16 KiB 粒度**重做（与内核一致），L2 块 = 32 MB

