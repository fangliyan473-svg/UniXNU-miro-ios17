# UniXNU-miro-ios17

Redmi K80 Pro (`miro`, SM8750) 的 iOS 17（iPadOS 17.7.11 / 21H461）移植进度记录仓库。

## 范围

本仓库发布设备的**移植进度文档、结构化记录，以及可复现构建所需的设备层文件**。设备层文件取自设备所有者的 `miroboard-26` 工作树，包括板级配置、DTS、补丁序列、构建脚本、package 与 kits。

不包含：

- iOS IPSW、Apple 专有镜像或固件
- 手机厂商固件（modem / Bluetooth / GPU / 相机）
- 完整构建树、XNU 内核源码或预编译启动镜像
- 编译器生成的 `.o`、`.ko` 和目标文件
- `drivers/` 下的 Wi-Fi 驱动源码与固件（体积 173 MB，属于 Pagani 驱动子模块，另行维护）

文档中的硬件参数、日志与读数均来自设备所有者的真机观测，按原文记录，未做推断性补全。

## 设备

| 项 | 值 |
| --- | --- |
| 设备 | Redmi K80 Pro |
| 代号 | `miro` |
| SoC | SM8750 |
| OS profile | `ipados-17.7.11-21H461` |
| 屏幕 | 1440 × 3200，pitch 5760 |
| Wi-Fi | WCN7850 Peach v2，PCI `17cb:110e` |
| 触摸 | Focaltech |
| 桌面状态 | g1 内核可用，触摸正常 |
| Wi-Fi 状态 | 扫描与关联已达成；卡在 TX 数据路径（auth 帧已构造，DP ring 完成计数为 0） |

## 内容

- `board.toml`：格式 2 设备配置，取自 `miroboard-26`，OS profile 为 iOS 17
- `board-26.toml`：iOS 26 骨架配置（`ipados-26.5.2-23F84`），与 iOS 17 并列，不参与本次设备页生成
- `porting.toml`：格式 1 设备移植记录
- `feeds.toml`、`unixnu.lock`：SoC feed `UniXNU-sm8750-common` @ `b79d675e…` 及固定版本
- `configs/`、`dts/`、`patches/`、`scripts/`、`package/`、`kits/`：从 `miroboard-26` 复制的设备层构建文件（已排除备份、固件与编译产物）
- `proprietary-files.txt`、`local.toml.example`：专有文件清单与本地覆盖样例
- `docs/handover-2026-11-29.md`：Wi-Fi 交接文档，含扫描成功与关联成功（N1014）的证据
- `docs/wifi-plan.md`：自动化与分阶段推进方案
- `docs/gpu-conclusion-2026-11-16.md`：GPU 合成已跑通的配置与遗留问题
- `docs/hardware-ufs.md`：从活设备树提取的 UFS 硬件参数
- `docs/handoff-2026-11-28.md`：早期交接文档
- `docs/wifi-status-2026-11-23.md`、`docs/wifi-status-2026-11-28.md`：阶段总结
- `docs/history/wifi-engineering-log.md`：详细工程日志，记录到 2026-12-01（168 节）
- `docs/history/pcie-link-2026-11-15.md`：PCIe 链路排查结论
- `docs/history/k90-pcie-compare.md`：K90 PCIe 上电序列静态比对

## 关键结论

1. **桌面与 Wi-Fi 是两条独立的失败链**。会崩桌面的内核改动（N1009+ / Peach 集成 / Stage7Probe）与 Wi-Fi 推进解耦；最后一个确认可用的桌面内核是 g1 镜像的 `2e7e0d38…`。
2. **自动复位只在 Wi-Fi 线程已启动且 Gunyah 看门狗已 arm 时成立**（w5 已验证，约 20 秒）。WiFi 未启动或桌面先崩时看门狗不生效。
3. **扫描与关联已达成**。N1014 按 cnss2 行为补上 `cal_done=1` 与 `max_mlo_peer=32` 后，日志出现 `n986: joined`（NW_STA_UP），这与 K90 项目 fatal 386 的根因一致。
4. **当前卡点是 TX 数据路径**。2026-12-01 的 N1069 轮首次用扫描得到的真实信道构造并下发 auth 帧，但 `rings txc 0/0/0 rel 0 exc 0`，帧从未完成发送；下一步应查 txq 映射、vdev-link 绑定和 DP ring 配置，而不是继续调 WMI 信用。
5. **成功率仍是主要稳定性问题**：扫描约 3/17 启动，关联约 1/17；第二次启动后 WMI 通道偶发无响应。已实现 workqueue 全核恢复与 image-only MHI 释放。
6. **Peach 原生驱动移植是备选路线**：u0er/Unixnu-WCN7860-WiFiDriver 源码已取得，17/18 对象编译通过，平台 shim 已写，尚未在设备上启用。

## 发布

本仓库发布后添加 `unixnu` GitHub topic，由 UniXNU 目录工作流扫描并生成设备页。

```sh
gh repo edit OWNER/UniXNU-miro-ios17 --add-topic unixnu
```
