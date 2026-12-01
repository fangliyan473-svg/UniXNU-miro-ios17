# Redmi K80 Pro Wi-Fi 阶段总结（2026-11-28）

日期：2026-11-28　平台：UniXNU（自研 XNU）+ 旧 seed payload + 扩展 GPU/WiFi 固件 addon
设备：Redmi K80 Pro（miro / SM8750 / WCN7880 Peach v2，PCI id 17cb:110e）
目标：START_SCAN 发出并收到扫描结果 / 能关联；修好后恢复并保持 iOS 桌面（Data 卷 + 显示交接）

---

## 一、一句话结论

今晚最大的收获不是又推进了哪个 WiFi 寄存器，而是把两条卡死链分清楚了：

1. **桌面为什么坏**：19:06 之后的内核改动（N1009+ / Peach 集成 / Stage7Probe 改动）会让 SpringBoard 以 status=5 崩溃循环，桌面出不来；**最后确认可用的桌面内核是 g1 镜像里的 2e7e0d38…**。
2. **自动复位为什么时灵时不灵**：只有 WiFi 线程已经起来、Gunyah 看门狗已 arm 的情况才会自己复位（w5 那轮已验证，约 20 秒后自己回 Android）；WiFi 没起来 / 桌面先崩的镜像，看门狗根本没 arm，只能手动按电源。

**因此下一阶段顺序明确：先做「最早期看门狗 + 先桌面后 WiFi」的架构改造，再继续推进 WiFi。**

---

## 二、今晚新增的关键证据

### 2.1 镜像解包方法（以后查历史镜像都能用）

boot 镜像布局：ANDROID! 头 + gzip( BootShim + UEFI FD + payload ) + DTB。payload 是 FAT，起点 = 解压数据里 MIROESP 字符串位置 − 71。

得到两个基准内核：

| 来源镜像 | 内核 sha256 | 大小 | 补丁情况 | 结论 |
| --- | --- | --- | --- | --- |
| boot-d1 / boot-w2 | 557128bf… | 127,086,592 B | 无 N1005/N1006/N1009~N1015 | 旧内核；桌面可用但无触摸参数；曾走到 MHI/firmware 阶段 |
| boot-g1 | 2e7e0d38… | 127,102,976 B | 有 past-link/wdog:armed/thread started，无 N1009+ | **桌面+图标+触摸可用**；WiFi 到 endpoint(307) 停止 |

g1 参数（994 B）：触摸/显示全参 + pagani-wifi=6 + 双 SSID + pkey + pwar=240 + pwwd=20；
d1 参数（986 B）：显示/GPU 全参，缺 pagani-touch=1 / sheng-touch-bb=1，所以 d1 桌面没触摸。

### 2.2 wf 计数与阶段

BootProgress 诊断页第 10 行 wf= e= lt= v=：

- wf=307 = endpoint（kStepEndpointId）；
- 更早历史镜像上用户见过 wf=603＝扫描阶段，但这条路径当前已复现不出来；
- e 是错误码，lt 是 PARF LTSSM，v 是 DEV_SOL。

### 2.3 桌面崩溃的判据

屏幕出现 [XNU] exit pid=xxx SpringBoard status=5 ns=2 code=5 重复行 + setconf returned / disk5s1 / root value 0x0 = SpringBoard 反复 SIGTRAP，桌面不会出现，但内核/用户态其实还活着。

---

## 三、无人值守（看门狗）现状

### 3.1 已验证有效

- 机制：pwwd=20 → Gunyah Hypervisor 看门狗（SMC 0x86000005/06/07/08），在 wifiThread 入口由 N975 wdogArm() 武装；
- bring-up 主循环定期 PET；卡住后停止喂狗 → 约 20 秒后由 Hypervisor + TZ 直接复位，不需要 XNU 线程存活、不需要人按电源；
- 实测：**w5 轮**（g1 内核 + past-link 参数）卡在 guard config 后约 20 秒自己回到 Android（用户确认）。

### 3.2 未解决

- 看门狗只在 WiFi 线程入口武装；以下情况完全不生效：WiFi 参数缺失/驱动没启动；启动路径在 Stage7Probe 之前卡死；桌面先崩、WiFi 线程还没起来（w6/w7 就是这种，只能手动按）。
- 已尝试的 MIRO_WDOG（Stage7Probe 里创建内核线程，屏幕标记 WDOG start/armed/fire，多路 SMC/HVC 复位）**尚未验证成功**。

### 3.3 下一步架构（M1）

**在 Stage7Probe 最早期无条件 arm 看门狗**，专用内核线程每 5 秒 PET；进入 WiFi bring-up 后把喂狗交给 bring-up 循环。实验镜像带参数，桌面镜像不带 → 桌面永不被看门狗重启。
同时把 **WiFi 启动推迟到桌面 handoff 之后**：先出桌面，再跑 WiFi；WiFi 崩只影响 WiFi。

---

## 四、WiFi bring-up 今天走到哪

### 4.1 已稳定达成（g1 内核，日志可落盘）

thread started stage=0x6 → crm scan nonzero=292 → survey v52008 gdsc halts → rails（投票后回读全部 in-regulation）→ ref clock rfclka1 / bus vote / qmp wlan_pdc 全部 rc=0 → wlan_en ctl=0x3c3 / perst / clkreq → rails cx/mx mx=2 cx=2 rc=0 step=9 → clocks v52008=0x4b3c026f v52000=0x79bd7f halts=0x792 → cesta sm start_before=0x0 start_after=0x1 seq=13 → phy readback bad=0 / pcs_status1=0x86 → guard dbi → guard config（g1 停止点，默认 stopAfter=307 之前）。

### 4.2 past-link 之后（w5，g1 内核）

参数加 pagani-wifi-stop=999 pagani-wifi-past-link=1 pwwd=20 后：

- 日志多出 55 行，走到 [wifi] guard config 后停止；
- 没有出现 endpoint id=0x110e17cb class=0x2800001 subsys=0x110e17cb 这一行（更早的 w2/d1 内核在 guard config 之后能出现 endpoint id）；
- 看门狗把这轮自动复位了（自动化闭环成立的最好证据）。

### 4.3 为什么无法复现 wf=603

- 历史 w2 镜像日志曾出现 endpoint id=…、guard dma、dma window … bus=0xc0000000 bytes=0x3000000、smmu sid stream=0x1400/0x1401、guard bar0、mhi regs … ver=0xdeadbeef、soc hw version raw=0x40210200 major=0x2，最后 thread ends step=0x192 err=0x4；
- g1 内核（更晚）反而在 guard config 前退化；d1/w2 内核较老、日志系统又不完整（w7 用 d1 内核日志为空）；
- 结论：**需要一个能记日志 + 能过 config 的内核**，这是下一阶段第一条要解决的事。

---

## 五、镜像 / 内核时间线（今晚）

| 镜像 | 内核 | 参数特征 | 结果 |
| --- | --- | --- | --- |
| boot-g1 | 2e7e0d38 | 桌面+触摸+wifi=6+pwar+pwwd | 桌面+触摸 OK；wf=307；w5 变体自动复位成功 |
| boot-d1 | 557128bf | 显示/GPU 全参，无 touch | 桌面 OK（无触摸），曾走到 MHI 阶段 |
| boot-w2 | 557128bf | 同上 + 旧 addon | 曾到 MHI（step 0x192 err=4） |
| boot-q2/q3 | 75e45543 等 | WiFi 全参 + panic-reset/pwar | 日志空/停在 endpoint，需手动复位 |
| boot-z1/z1b | f108384f 等（无 Peach） | stop=307/pwwd=30/delay=0 | 桌面崩/日志空，看门狗未生效 |
| boot-z3 | d9e79875（含 MIRO_WDOG） | stop=307 + miro-wdog=120 | 看门狗线程未验证成功 |
| boot-w5 | 2e7e0d38 | 触摸 + past-link + pwwd | 55 行日志到 guard config；自动复位成功 |
| boot-w6 | 557128bf（w2 payload） | past-link | 桌面崩（w2 payload 的 GPU addon 太旧） |
| boot-w7 | 557128bf（d1 payload） | 触摸 + past-link | 桌面崩（past-link 破坏桌面），手动复位 |

---

## 六、Peach 驱动移植（备选路线，进行中）

- 来源：u0er/Unixnu-WCN7860-WiFiDriver（GitHub 直连被墙，用 api/codeload 下载到 _wifi/ghrepo/src）；
- 内容：完整 BSD 原生驱动（pandora_wifi.c + qcom/Peach*.c 全栈 + IOKit 桥 + 预编译库），目标 Nezha/SM8850/WCN7860，**真机验证过扫描/关联**；
- 进展：源码拷入 miroboard-26/drivers/PeachWifi；scripts/build-peach-wifi.py 用内核 ABI 编译，**17/18 对象通过**（PeachWLAN.cpp 需 kext-class 绑定，暂排除）；已写 miro_peach_platform.c 平台 shim（固件读取 / RPMh 接受 / SMMU 锁 / MMIO 直通 / 诊断桩 / 弱符号）；集成补丁已加入 build 脚本，但**尚未在设备上启用**；
- 风险：需要把其 SM8850 板级序列替换成 miro 的 PCIe/RPMh/SMMU；建议作为 M2–M5 停滞时的主攻方向。

---

## 七、日志与观测（重要坑）

1. **UFS 持久日志**：分区 unixnu 末尾 32 MiB（first=64033536 blocks=8192），头 PWLOG001；
   清窗：adb shell "su -c 'dd if=/dev/zero of=/dev/block/by-name/unixnu bs=4096 seek=8380416 count=8192'"
   拉取：adb shell "su -c 'dd if=/dev/block/by-name/unixnu of=/data/local/tmp/log.bin bs=4096 skip=8380416 count=8192'" ; adb pull …
2. **空日志 ≠ 内核没跑**：可能 (a) 内核在第一次 flush 前就挂了/卡了；(b) 卡在 guard 的 quiet 模式；(c) 该内核没有持久日志支持。判断要结合屏幕照片与自动复位情况。
3. **看板（BootProgress 诊断页）**：wf/e/lt/v 行反映 WiFi 状态机；SpringBoard exit status 反映桌面是否健康。
4. **命令行上限**：XNU BOOT_LINE_LENGTH=1024（实际操作按 1000 字节预算）。超出会静默丢参数，必须先算长度。

---

## 八、方法学教训

1. **一次只改一个变量**：今晚多次把内核 / payload / addon / 参数一起换，导致桌面回归与 WiFi 退化混在一起，浪费了四五轮。
2. **实验镜像必须带自动复位**：要么 WiFi 线程 + pwwd 已 arm，要么最早期看门狗；否则设备会卡在诊断页，必须人按电源。
3. **永远不要删显示/加密参数**：offline-mobile-graphics-load=1、sheng-aks=1、sheng-fb-* 等一删，SpringBoard 直接 status=5。
4. **payload/addon 要和内核配套**：w2 的旧 addon 会让新组合进不了桌面；桌面实验固定用 g1 payload 或 d1 payload。
5. **每个脚本最后一步恢复桌面镜像**（boot-g1.img），设备绝不留实验镜像上。

---

## 九、下一阶段计划（按顺序）

### M1 自动化地基（必须先做）
- Stage7Probe 最早期 arm Gunyah 看门狗 + 专用喂狗线程；屏幕打 WDOG start/armed/fire 标记；
- 校准镜像验证：桌面正常启动，90–120 秒后看门狗自动复位（不需要按键）；
- WiFi 启动推迟到桌面 handoff 之后（先桌面后 WiFi）；
- 流水线：清窗 → boot → 等自动回归 → 拉日志 → 刷回 g1 桌面 → 记录。

### M2 找回 guard config 之后的路径
- 以 g1 内核为基准，把 N1005 LTSSM 门控读 + N1009 ATU trace 逐个移植并逐行 flush，确认能过 config；
- 目标日志：endpoint id=0x110e17cb class=0x2800001 subsys=0x110e17cb。

### M3 endpoint → DMA/SMMU/MHI
- 确认 apps-SMMU sid 0x1400/0x1401 的 stream table；
- 目标日志：guard dma、dma window … bus=0xc0000000 bytes=0x3000000、guard bar0、mhi regs … ver=0xdeadbeef、soc hw version raw=0x40210200 major=0x2。

### M4 固件
- 从 /private/var/ngpu/firmware/wlan/（amss20.bin、bdwlan.elf、peach/*.elf、regd.bin、qdss_trace_config_v2.cfg）走 MHI 下载，等 FW_READY。

### M5 HTC/WMI → START_SCAN
- HTC connect / WMI init / REG 扫描规则 → 发 START_SCAN → 收 SCAN_EVENT → BSS 列表落日志 → en0/Apple80211 关联。

### 备选
- 若 M2–M5 停滞，转 Peach 栈移植（已有源码与平台 shim 骨架）。

---

## 十、复现与观测速查

桌面镜像：boot-g1.img（桌面+触摸）。只允许 fastboot boot，禁止 flash。

adb reboot bootloader
fastboot boot boot-g1.img
# 实验镜像同理，末尾必须再 fastboot boot boot-g1.img 恢复桌面

内核构建：cd ~/UniXNU && UNIXNU_DEVICE=~/miroboard-26 ./unixnu kernel

关键产物：_wifi/summary7.md（工程记录，六十八～七十九节为今天）、_wifi/PLAN.md（彻底解决方案）、drivers/PeachWifi/（u0er 源码 + shim + build-peach-wifi.py）、_wifi/ghrepo/src（原始仓库解包）。

---

## 十一、明确不再做 / 风险清单

| 项 | 原因 |
| --- | --- |
| 在实验中保留会崩桌面的参数组合 | 用户无法使用手机，且每次都要手动复位 |
| 一次性换内核+payload+addon+参数 | 无法定位变量 |
| 依赖没有武装的看门狗自动复位 | 不生效，只能手动 |
| 用 w2 旧 payload 做桌面实验 | GPU addon 旧，SpringBoard status=5 |
| 超 1000 字节的 boot args | 静默丢失参数 |

---

## 十二、当前状态一句话

**桌面已回到 g1 桌面（可用、有触摸）；WiFi 稳定推进到 endpoint，past-link 后卡在 guard config；自动复位只在 WiFi 线程已启动 + pwwd 已武装时成立（w5 已验证）；下一阶段先做「最早期看门狗 + 先桌面后 WiFi」把无人值守彻底补齐，再逐段推进 config→MHI→固件→扫描。**
