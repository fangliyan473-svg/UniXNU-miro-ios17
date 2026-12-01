# UniXNU-miro-ios17

Porting progress record for iOS 17 (iPadOS 17.7.11 / 21H461) on the Redmi K80 Pro (`miro`, SM8750).

## Scope

This repository publishes the device's **porting progress documents, structured records, and the device-layer files required for reproducible builds**. The device-layer files were taken from the device owner's `miroboard-26` working tree and include the board configuration, DTS, patch series, build scripts, `package`, and `kits`.

Not included:

- iOS IPSWs, Apple proprietary images, or firmware
- Vendor firmware (modem / Bluetooth / GPU / camera)
- A full build tree, XNU kernel source, or prebuilt boot images
- Compiler-generated `.o`, `.ko`, and object files
- Wi-Fi driver source and firmware under `drivers/` (173 MB, part of the Pagani driver submodule, maintained separately)

All hardware parameters, logs, and readings in the documents come from the device owner's observations on real hardware and are recorded verbatim, without inferential completion.

## Device

| Item | Value |
| --- | --- |
| Device | Redmi K80 Pro |
| Codename | `miro` |
| SoC | SM8750 |
| OS profile | `ipados-17.7.11-21H461` |
| Display | 1440 x 3200, pitch 5760 |
| Wi-Fi | WCN7850 Peach v2, PCI `17cb:110e` |
| Touch | Focaltech |
| Desktop status | Usable on the g1 kernel; touch works |
| Wi-Fi status | Scanning and association achieved; blocked at the TX data path (auth frame constructed, DP ring completion count is 0) |

## Contents

- `board.toml`: schema version 2 device configuration from `miroboard-26`, OS profile iOS 17
- `board-26.toml`: iOS 26 skeleton configuration (`ipados-26.5.2-23F84`), kept alongside the iOS 17 profile; not used for device-page generation
- `porting.toml`: schema version 1 structured porting record
- `feeds.toml`, `unixnu.lock`: SoC feed `UniXNU-sm8750-common` @ `b79d675e...` and its pinned revision
- `configs/`, `dts/`, `patches/`, `scripts/`, `package/`, `kits/`: device-layer build files copied from `miroboard-26` (backups, firmware, and build artifacts excluded)
- `proprietary-files.txt`, `local.toml.example`: proprietary file list and local override example
- `docs/handover-2026-11-29.md`: Wi-Fi handover document with evidence of successful scanning and association (N1014)
- `docs/wifi-plan.md`: automation and staged bring-up plan
- `docs/gpu-conclusion-2026-11-16.md`: working GPU composition configuration and remaining issues
- `docs/hardware-ufs.md`: UFS hardware parameters extracted from a live device tree
- `docs/handoff-2026-11-28.md`: earlier handover document
- `docs/wifi-status-2026-11-23.md`, `docs/wifi-status-2026-11-28.md`: status summaries
- `docs/history/wifi-engineering-log.md`: detailed engineering log through 2026-12-01 (168 sections)
- `docs/history/pcie-link-2026-11-15.md`: PCIe link debugging conclusions
- `docs/history/k90-pcie-compare.md`: static comparison of the K90 PCIe power-up sequence

## Key findings

1. **Desktop and Wi-Fi are two independent failure chains.** Kernel changes that crash the desktop (N1009+ / Peach integration / Stage7Probe) were decoupled from Wi-Fi progress. The last confirmed working desktop kernel is the g1 image, `2e7e0d38...`.
2. **Automatic reset only holds when the Wi-Fi thread has started and the Gunyah watchdog is armed** (verified on w5, about 20 seconds). The watchdog does not fire when Wi-Fi has not started or when the desktop crashes first.
3. **Scanning and association have been achieved.** After N1014 added `cal_done=1` and `max_mlo_peer=32` in line with cnss2 behavior, the log showed `n986: joined` (NW_STA_UP). This matches the root cause of fatal 386 in the K90 project.
4. **The current blocker is the TX data path.** In the N1069 run on 2026-12-01, an auth frame was constructed and submitted using a real channel obtained from scanning for the first time, but `rings txc 0/0/0 rel 0 exc 0` shows the frame was never completed. The next step is to inspect txq mapping, vdev-link binding, and DP ring configuration rather than continuing to tune WMI credits.
5. **Success rate remains the main stability issue**: scanning starts about 3/17 times and association about 1/17; after a second startup the WMI channel occasionally stops responding. Full-core workqueue recovery and image-only MHI release have been implemented.
6. **Porting the native Peach driver is an alternative path**: source from u0er/Unixnu-WCN7860-WiFiDriver has been obtained, 17/18 objects compile, and the platform shim is written, but it has not been enabled on device.

## Publishing

After publication, add the `unixnu` GitHub topic so the UniXNU directory workflow can scan the repository and generate the device page.

```sh
gh repo edit OWNER/UniXNU-miro-ios17 --add-topic unixnu
```
