# AGENTS.md

## 必读

1. `README.md`：仓库范围与边界。
2. `porting.toml`：设备记录的权威来源。
3. `docs/handover-2026-11-29.md`：扫描与关联达成的配置与证据。
4. `docs/history/wifi-engineering-log.md`：工程日志，按节追加，最新到 2026-12-01 第 168 节。
5. `docs/wifi-status-2026-11-28.md`、`docs/wifi-status-2026-11-23.md`：早期阶段总结。
6. `docs/gpu-conclusion-2026-11-16.md`：GPU 合成已跑通的配置与遗留问题。

UniXNU 文档规范：

- https://unixnu.com/zh/contributing/documentation
- https://unixnu.com/zh/porting/records
- https://unixnu.com/zh/porting/device-repository

## 边界

- 不把日志、镜像、固件、`.o`、`.ko` 或 IPSW 提交进仓库；证据使用相对路径引用 `evidence/` 或外部发布链接。
- `board.toml` 是 iOS 17 的权威配置，`board-26.toml` 是 iOS 26 骨架；两者不要互相覆盖。
- 修改硬件事实时同时更新 `board.toml`、`porting.toml` 与 README 的对应项。
- `patches/`、`scripts/`、`package/`、`kits/` 来自 `miroboard-26`，更新时从该工作树同步，不要在仓库内单独改出分叉。
- `porting.toml` 的每个 `[[area]]` 必须包含 `findings`、`limits`、`next_action` 与 `evidence`。
- 未验证的项目标 `planned`，不写 `device-verified`。
- 设备特定数值放在设备记录中，不写入公共指南。
