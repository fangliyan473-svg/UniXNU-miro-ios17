# patches/xnu-26 —— miro 在 xnu-12377（iOS 26.5.2 / 23F84）上的补丁层

上游 `xnu-12377`（commit `ac9718f`）需要按下面的顺序应用，**四段全部干净通过**：

```
arch    profiles/arch/arm64e/patches/xnu/series                   64 条  ✓ 原样
soc     UniXNU-sm8750-common @ b79d675                             2 条  ✓ 1 原样 + 1 本目录
os      profiles/os/ipados-26.5.2-23F84/patches/xnu/series         1 条  ✓ 本目录（miro 版）
device  本目录 series                                             18 条  ✓ 全部本目录
```

合计 80 files changed, +4234 −93。

## 本目录里三个"本地变体"的由来

| 文件 | 原版 | 为什么要改 |
|---|---|---|
| `soc-sm8750-smp.patch` | `UniXNU-sm8750-common/patches/xnu/sm8750-smp.patch` | 它的 `board_config.h` hunk 把 `MAX_CPUS` 4→8、`MAX_CPU_CLUSTERS` 1→2；**12377 已经是 8/2**，该 hunk 过时，直接丢弃，其余 4 个文件原样 |
| `os-boot-progress.patch` | `UniXNU-main/patches/xnu-12377/zzz-boot-progress.patch` | 上游是按 sheng 板写的：`bsd_init.c` 的 `XNU_SHENG_PMGR` 段 miro 没有（丢弃）；`load_init_program` 的 mount 打点因上下文移动需手工重加（并去掉 sheng watchdog 块） |
| 其余 18 条 | `miroboard-main/patches/xnu/*.patch`（17.x 时代） | 见 `PORT_26_STATUS.md` 的逐条说明 |

## 应用方式

```bash
# 顺序不能变：arch → soc → os → device
git -C <xnu-12377 源码> checkout ac9718f
for p in <arch series>; do git apply -p1 $p; done
git apply -p1 $SOC/patches/xnu/sheng-platform-power-from-UniXNU.patch   # 见 soc series 第一行
git apply -p1 patches/xnu-26/soc-sm8750-smp.patch
git apply -p1 patches/xnu-26/os-boot-progress.patch
while read -r p; do case "$p" in \#*|"") continue;; esac; git apply -p1 "patches/xnu-26/$p"; done < patches/xnu-26/series
```

## 还没做的

- **23F84 IPSW（约 10 GB）**：`unixnu build kernel --os 26` 的 UFS/display bindings 与驱动编译配方都需要它；
- 驱动本身（11.4k LOC）尚未在 12377 头文件下编译验证；
- `board.toml` 的 `os_profile` / `patch_series` 还没切到 26（等 IPSW 到位一起改）。
