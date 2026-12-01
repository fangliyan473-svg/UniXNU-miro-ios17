# 彻底解决 WCN7880 Wi-Fi + 全自动流程 的工程方案（2026-11-28 晚）

## 1. 自动化（先解决，否则没法迭代）
目标：设备无论怎么卡住都能自己回 Android；脚本自动拉日志、自动刷回桌面。

### 1.1 早期看门狗（关键）
- 已验证机制：Gunyah Hypervisor 看门狗（SMC 0x86000008 set_time / 0x86000005 CONTROL / 0x86000007 PET）
  在 w5 轮生效：WiFi bring-up 卡住后约 20 秒由 Hypervisor/安全世界复位，不需要 XNU 线程存活。
- 缺陷：目前只在 WiFi 线程入口 arm；WiFi 没启动/桌面先崩时不会 arm → 卡死只能手动。
- 方案：在 Stage7Probe 最早期无条件 arm（boot arg pwwd 或专用 miro-wdog），
  由专用内核线程每 5 秒 PET，直到进入 WiFi bring-up 后把喂狗交给 bring-up 循环；
  桌面镜像不带该 arg，因此桌面永不被看门狗重启。

### 1.2 无人值守流水线
- run 脚本：清 UFS 窗口 → fastboot boot 实验镜像 → 等 adb 自动回归（超时判失败）→
  拉 32MB 日志 → fastboot boot boot-g1.img 恢复桌面 → 记录到 _wifi/summary7.md。
- 桌面镜像固定用 boot-g1.img（桌面+触摸+日志+可用）。

## 2. WiFi 驱动（分阶段推进，每阶段有验收日志）
已达成：rails/CESTA/PHY/ref clock/QMP 投票/GPIO/wlan_en/PCIe link → endpoint(0x133)。
卡点：`guard config`（bring-up 的 config-space 阶段）及之后的 DMA/SMMU/MHI。

### 2.1 保留 g1 内核作为实验基准
- g1 内核 sha 2e7e0d38…（127,102,976 B）：桌面+触摸正常、UFS 日志可用、看门狗已验证；
- 后续只改参数/代码，不在新内核上盲目实验；每次用 g1 内核 + 增量补丁。

### 2.2 修 `guard config`
- 目标日志：`guard config` 之后应出现 `endpoint id=0x110e17cb class=0x2800001 subsys=0x110e17cb`、
  `guard dma`、`dma window … bus=0xc0000000 bytes=0x3000000`、`smmu sid stream=0x1400/0x1401`、
  `guard bar0`、`mhi regs … ver=0xdeadbeef`、`soc hw version raw=0x40210200 major=0x2`。
- 手段：打开 N1005 LTSSM-gated config read 的三种 trace（n1009 atu enter/wrote/ctrl2），
  在 g1 内核上把这些 patch 逐个移植并验证；必要时回退 N1009 之后的改动。

### 2.3 endpoint → DMA/SMMU → MHI
- 复用 ArmSmmu4K kit（内核已有符号）；确认 apps-SMMU sid 0x1400/0x1401 的 stream table；
- MHI host 初始化 + 寄存器版本校验；失败则记录原因。

### 2.4 固件加载
- 固件已随 GPU addon 注入 /private/var/ngpu/firmware/wlan/：
  amss20.bin、bdwlan.elf、peach/*.elf、regd.bin、qdss_trace_config_v2.cfg、tmel_peach_20.elf；
- 走 MHI 固件下载，等待 FW_READY。

### 2.5 HTC/WMI → START_SCAN
- HTC connect service、WMI init、REG 扫描规则，发出 START_SCAN 并收 SCAN_EVENT；
- 验收：扫描结果（BSS 列表）出现在日志，最终 Apple80211/BSD en0 可关联。

### 2.6 备选路线（若 2.2–2.5 停滞）
- 移植 u0er/unixnu-wcn7860-wifidriver（WCN7860=Peach v2，同 PCI id 17cb:110e，真机验证过扫描/关联）：
  已拷贝源码到 miroboard-26/drivers/PeachWifi，17/18 对象可用内核 ABI 编译通过；
  需要写 miro 平台层（PCIe/RPMh/SMMU/固件读取）并替换其 SM8850 板级序列。

## 3. 原则
- 一次只改一个变量；每轮必须有日志或看门狗证据；
- 设备绝不能留在实验镜像上：每个脚本最后一步恢复 boot-g1.img；
- 桌面恢复优先于任何 WiFi 实验。
