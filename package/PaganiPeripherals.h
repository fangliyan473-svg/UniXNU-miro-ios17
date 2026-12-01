// SPDX-License-Identifier: BSD-2-Clause-Patent
// PKX110 live.dtb and AA594_P_7_A0020 panel configuration; installed as kits/oneplus13t.
#pragma once
#define PAGANI_GCC_BASE 0x100000ULL
#define PAGANI_TOUCH_SE 0xa88000ULL
#define PAGANI_TOUCH_WRAPPER 0xac0000ULL
#define PAGANI_TOUCH_SMMU 0x15000000ULL
#define PAGANI_TOUCH_SMMU_SIZE 0x100000
#define PAGANI_TOUCH_SMMU_SID 0xa3
// Measured, not documented: 0xf128000 (base 0xf100000 + 0x1000*40) is readable and holds what
// is written to it, while 0xf029000 (base 0xf000000 + 0x1000*41) takes the whole board down
// with no panic and no pstore record. So the window the live DT names is not the one this
// kernel can use, and 0xf100000 is the one that behaves like TLMM.
#define PAGANI_TLMM_BASE 0xf100000ULL
#define PAGANI_TLMM_GPIO(n) (PAGANI_TLMM_BASE+0x1000ULL*(n))
// PKX110 live DT: gpio40-43 mux to qup1_se2_l0..l3; mainline pinctrl-sm8750 exposes the
// group as a single qup1_se2 function at index 1. The pads keep whatever index the
// bootloader programmed when it is non-zero, and fall back to this one otherwise.
#define PAGANI_TOUCH_MUX_FUNC 1
// Half-period of the hand-toggled fallback bus, in microseconds. ~250 kHz is far below the
// 15 MHz the controller accepts and slow enough that no delay granularity matters.
#define PAGANI_TOUCH_BB_DELAY 2
#define PAGANI_TOUCH_RESET 161
#define PAGANI_TOUCH_ATTN 162
#define PAGANI_TOUCH_PINS {41,40,42,43,PAGANI_TOUCH_RESET,PAGANI_TOUCH_ATTN}
#define PAGANI_TOUCH_DRIVES {2,1,2,1,3,3}
// touch_avdd_vreg (regulator-fixed) is gated by this TLMM gpio, per the live DT node
// focaltech_ts@0 -> focaltech,avdd-name = "avdd_focal".
#define PAGANI_TOUCH_AVDD_GPIO 114
#define PAGANI_TOUCH_AVDD_MS 20
#define PAGANI_TOUCH_RESET_MS 10
#define PAGANI_TOUCH_STARTUP_MS 100
// Live DT caps this link at 0xe4e1c0 (15 MHz) and the FTS boot ROM is slower still;
// stay low until the part actually answers, then raise it once the protocol is proven.
#define PAGANI_TOUCH_HZ 1000000
#define PAGANI_TOUCH_CS_DELAY 50
#define PAGANI_TOUCH_WORD_DELAY 0
// Android live DT and cmd-db: apps DRV-2, ldob4 (0x40800), ldob16 (0x41a00).
#define PAGANI_TOUCH_RSC 0x16520000ULL
#define PAGANI_TOUCH_RSC_SIZE 0x10000
#define PAGANI_CMD_DB 0x81c60000ULL
#define PAGANI_CMD_DB_SIZE 0x20000
// Live DT: focaltech_ts@0 -> iovdd-supply = pm_humu_l12 (LDOB12, 1.8 V) and avdd-supply =
// the gpio-gated touch_avdd_vreg. The old ldob4/ldob16 pair were rails of some other
// consumer, which is why voting them never brought the controller up.
#define PAGANI_TOUCH_VDD "ldob12"
#define PAGANI_TOUCH_VCC "ldob12"
#define PAGANI_TOUCH_VDD_VRM 0x40a00
#define PAGANI_TOUCH_VCC_VRM 0x40a00
#define PAGANI_TOUCH_VDD_MV 1800
#define PAGANI_TOUCH_VCC_MV 1800
#define PAGANI_TOUCH_POWER_MS 200
#define PAGANI_TOUCH_EDGE_PIXELS 48
#define PAGANI_SPMI_CORE 0xc400000ULL
#define PAGANI_SPMI_CNFG 0xc42d000ULL
#define PAGANI_SPMI_OBS 0xc440000ULL
#define PAGANI_SPMI_EE 0
#define PAGANI_PON_PPID 0x013
#define PAGANI_GPIO_PPID 0x18d
#define PAGANI_PON_POWER 0x80
#define PAGANI_PON_VOLUME_UP 0x40
#define PAGANI_GPIO_VOLUME_DOWN 1
#define PAGANI_DSI_BASE 0xae94000ULL
#define PAGANI_BRIGHTNESS_MAX 0xdbb
#define PAGANI_BRIGHTNESS_DEFAULT 0x599
