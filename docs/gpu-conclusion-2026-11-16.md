# GPU（Adreno 830 + AdrenoMetal）进展与结论 — 2026-11-16

结论先行：**GPU 合成已经真正跑通**（帧由 GPU 缩放拷贝进扫描输出，颜色正确），
遗留问题只有桌面滑动时的接缝/轻闪，根因是扫描输出架构（单缓冲 + 无 vblank），
需实现双缓冲翻转或 TE 锁相。以下按「怎么坏 → 怎么查 → 怎么修」记录，便于以后接着做。

---

## 1. 最终可用的配置

| 项 | 值 | 说明 |
|---|---|---|
| `sheng-gpu-addon` | 1 | 传 `--gpu-addon ~/gpu-addon-run12.img` |
| `sheng-fb-gpu` | **1** | 打开帧交接（内核 presenter） |
| `sheng-fb-gpu-b3` | **1** | **决定性开关**：按十位双平面 `b3a8` 格式交接 |
| `sheng-fb-gpu-ms` | 200 | 客户端等待超时 |
| `sheng-vsync` | **60** | 固件 GOP 实际扫描 60Hz，**不要改成 120** |
| `pagani-panel-dbg` | 0 | 六行诊断页，只在需要读数时打开 |
| `miro-gpu` / `pagani-gpu-status` / `pagani-gpu-irq` | 1 / 2 / 1 | 板级，原样 |

addon 必须是 `gpu-addon-run12.img`（见 §3），镜像 `bootN245.img` 为观感最佳版；
`bootN246.img` 为同版但保留六行读数。

## 2. 两个真正的阻塞点（各自都卡了很久）

### 2.1 表面格式：合成器交的是 `b3a8`，不是 BGRA

显示驱动 `NativeLegacyDisplay.cpp` 里决定是否发起交接的地方只有两条分支：

```cpp
if (b3a8) {                     // RGB10A8_2P_XR10，十位双平面
    if (gpuB3 && b3row0) { gpuFormat = 4 /*NGP_B3A8*/; ... }   // ← 需要 sheng-fb-gpu-b3=1
} else {                        // 8 位 BGRA
    if (sw==width && sh==height && sourceStride==sw*4) gpuFormat = 1 /*NGP_BGRX8888*/;
}
if (!gpuFormat && !gpuBypass) nativeNoOfferCount++;   // 只加计数，不发 offer
```

实测这台机器**永远走 `b3a8` 那一支**（N243 用初值 `0xffffffff` 反证：BGRA 分支从未被进入）。
在 `gpuB3=0` 时 `gpuFormat` 恒为 0，于是每帧只加一次 no-offer，`offers` 永远是 0。

**修法**：`sheng-fb-gpu-b3=1`。客户端 `GpuScanoutPresenter.h` 本来就有这条路：

```cpp
if (frame.format == kFormatB3A8) return scale(frame);   // 注释：该格式尺寸只是碰巧等于面板，永远缩放
```

教训：之前几版一直在改 `else` 分支的 BGRA 判定（还引入过 `sheng-fb-bgra=1` 去改 QuartzCore 的
`framebuffer_pixel_format`），那条代码在这台机器上从未执行。

### 2.2 信任缓存与 addon 不同代：`dlopen` 被 AMFI 拒

`owner-trust.bundle` 里的三个 cdhash 与 `gpu-addon-run11.img` 里的二进制对不上：

| 二进制 | run11（旧） | 构建树（受信） |
|---|---|---|
| 插件 `NativeAdrenoMetal` | `fa0c7e2a…` ✗ | `696ae5dc…` ✓ |
| `adrenoprobed` | `cc614f2b…` ✗ | `4796d1b7…` ✓ |
| `libvulkan_freedreno.dylib` | `918bb112…` ✓ | 相同 |

`gpu-build.json` 两代逐字相同，只是重新链接过（UUID 变 → cdhash 变）。
表现是：`name_reads` 一直涨（有进程反复读 `MetalPluginName`，说明发现路径通），
但 `opens=0`、`marks=0`（插件从未载入）。

**修法**：重打 addon，把插件与守护进程换成构建树里那两份受信的（`~/gpu-addon-run12.img`，
重打脚本 `addonrebuild.py`，校验脚本 `trustcheck12.py`）。三个哈希全部命中后，
`opens=13`、`marks=37`，插件立刻被 backboardd 载入。

## 3. 诊断链（这套读数是把问题一步步逼出来的关键）

六行面板读数（`pagani-panel-dbg=1`）每版换内容，历史版本对应关系：

| 版本 | 六行内容 | 得到什么 |
|---|---|---|
| N228 | GPU stage / 提交数 | `015` = `A830SRunning`，驱动完整起来 |
| N230/N231 | presenter 状态 / 插件标记 | `017` = 参数读到且 presenter 建好；标记 `000` = 插件没跑 |
| N232/N235 | `opens` / `marks_total` / `name_reads` / `foreign_opens` | `000/000` 而 `name_reads` 在涨 ⇒ 载入被拒（§2.2） |
| N236 | 同上 | `013 / 037` ⇒ 受信 addon 生效 |
| N237/N239/N240 | 提交数 / scanout 步骤 | 客户端 `open()` 六步走完、首次等待已发、但收不到帧 |
| N241 | `nativeNoOfferCount` / offers / refusals / … | 第 1 行滑动即涨、其余全 0 ⇒ 格式判定挡在 offer 之前 |
| N243 | 帧几何（宽高/每像素字节） | 宽高仍是初值 ⇒ 从未进入 BGRA 分支（§2.1） |
| N244 | offers / completions / 结果码 | **`433 / 433 / 000`** ⇒ 交接跑通 |
| N246 | 格式码首尾字节 / 平面数 / 丢帧数 | `098 056 002 000 676 676` ⇒ 全 `b3a8`、零丢弃 |

## 4. 遗留：桌面滑动的接缝与轻闪

**已排除**（都有读数支撑）：格式不对、丢帧、交接失败率、诊断页写入、信任、插件未载入。

**根因**：GOP 扫描输出是单缓冲直写，且代码注释明写「The GOP scanout has no vblank interrupt」，
`sheng-vsync=60` 只是用 work-loop 计时器顶替的假节拍。GPU 在任意相位写正在被扫描的内存 → 撕一条缝。

**已试过无效**：把节奏抬到 120（N247）反而更差，`offers = completions + 1`
（恒有一帧压在客户端手里），证明固件扫描确实 60Hz。

**下一步两条路**（本仓库都没有代码，属独立课题）：

1. **双缓冲翻转**：文档里叫 `pagani-fb-flip=1`。需要换扫描输出基址（硬件 panning）；
   若 GOP framebuffer 支持写基址寄存器即可做 flip，否则要先确认硬件能力。
2. **TE 锁相**：文档里叫 `pagani-te=1`，用实测 TE 信号锁相，并用同一寄存器的读指针行计数校正相位。
   文档另提到 `pagani-vsync`（默认 120）——本仓库无此参数，属另一分支。

参考条目位置：`drivers/Adreno830/docs/ARCHITECTURE.md:1671`、`IMPLEMENTATION_PLAN.md:737/744/751`、
`PROGRESS.md:122`（「M12 120 Hz 与三缓冲 | 代码完成，待真机」）。

另外 `pagani-fb-async=1`（写合并拷贝放到 thread call）也在文档里，本仓库未实现，
若将来做双缓冲可作为配套减少门内耗时。

## 5. 复现这套结果的步骤

```
# 1. addon：确保插件与守护进程是受信那份
python3 addonrebuild.py          # 产出 ~/gpu-addon-run12.img
python3 trustcheck12.py          # 三个哈希必须全部命中 owner-trust.bundle

# 2. board.toml：sheng-fb-gpu=1、sheng-fb-gpu-b3=1、sheng-vsync=60
#    需要读数时加 pagani-panel-dbg=1

# 3. 构建与打包（注意 kernel_args 上限 1000 字节，超了会静默丢参）
./unixnu kernel
./unixnu payload --unique-chip-id 4d49524f00000001 \
    --kernel-arg panic_on_crash_disabled=1 \
    --gpu-addon ~/gpu-addon-run12.img \
    --owner-trust-cache <tree>/build/owner-trust.bundle \
    --data-ramdisk /mnt/i/MacShare/mirofix/out/owner-data-g8-phone.dbr
./unixnu bootimg --uefi ~/mu/Mu-Silicium-main --target RELEASE \
    --dtb <tree>/device-tree/hardware.dtb -o ~/bootN2xx.img
# 打包后核对 payload.json 的 kernel_sha256 与 kernel.macho 一致

# 4. 刷入
adb reboot bootloader && fastboot boot bootN2xx.img
```

## 6. 踩过的坑（避免重复）

- **`marks[16]` 是环形缓冲**：补丁/早期标记会被 `0x6700` 段高频标记挤掉，读「最后一个标记」不可靠，
  要单独锁存（N243 的 `native_adreno_fb_mark_kept`）。
- **`nativeB3a8Number` 有 999 饱和**：`999` 常表示「≥1000」或「初值 0xffffffff」，
  不是真实数值，判读前先算一遍。
- **`unixnu payload` 失败可能被管道吞掉**：`| tail` 拿到的是 tail 的退出码。
  seed 与镜像都要核对 `kernel_sha256`。
- **initrd 尺寸**：`scratch-data.img` 超过约 2 MB 会让 Mu 报 `BAD BUFFER SIZE`；
  用 1,908,960 B 的 `owner-data-g8-phone.dbr`（且它带 `SetupDone`）。
- **`--data-ramdisk` 不做裁剪**：13.6 MB 的 dbr 会整块塞进 initrd 直接启动失败。
