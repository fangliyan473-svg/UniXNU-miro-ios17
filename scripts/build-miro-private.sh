#!/bin/bash
# miro board-private drivers (format 2 shim).
# Runs as a [kernel] archives entry with cwd = the assembled tree.
set -euo pipefail
DEV=${UNIXNU_DEVICE:-$PWD}
KC=../../../../ipsw/21H461/kernelcache.decompressed
while [ $# -gt 0 ]; do
  case "$1" in
    # The pinned 21H461 cache above is the only kernel the PMGR shim can be audited
    # against (audit-original-pmgr.py checks its sha256).  unixnu passes the profile
    # cache, which is not the pinned one, so keep the pin and consume the argument.
    --kernelcache) shift 2 ;;
    *) shift ;;
  esac
done
ROOT=$PWD

echo "miro-private: linking drivers from $DEV"
mkdir -p drivers kits
for d in PaganiArmCpu PaganiArmDTPlatform PaganiDarwinBoot ShengPlatformPower \
         Stage7Probe PaganiInput PaganiPanel BootProgress NativeMobileDisplay \
         NativeKeyStoreEvents NativeUfs NativeRamBlock Adreno830 AdrenoMetal PaganiWifi PeachWifi; do
  [ -d "$DEV/drivers/$d" ] || { echo "missing driver $d"; exit 1; }
  ln -sfn "$DEV/drivers/$d" "drivers/$d"
done
# Sm8750Platform comes from the SoC feed, not from the board repository.
for candidate in "$DEV/kits/Sm8750Platform" \
                 "$ROOT"/../../../../feeds/UniXNU-sm8750-common-*/kits/Sm8750Platform; do
  if [ -d "$candidate" ]; then
    ln -sfn "$(readlink -f "$candidate")" kits/Sm8750Platform
    echo "miro-private: Sm8750Platform <- $candidate"
    break
  fi
done
[ -e kits/Sm8750Platform ] || { echo "Sm8750Platform kit not found"; exit 1; }

# The A830 driver addresses memory through the SM8750 SMMU.
for candidate in "$DEV/kits/ArmSmmu4K" "$ROOT"/../../../../feeds/ArmSmmu4K-*/; do
  if [ -d "$candidate" ]; then
    ln -sfn "$(readlink -f "$candidate")" kits/ArmSmmu4K
    echo "miro-private: ArmSmmu4K <- $candidate"
    break
  fi
done
[ -e kits/ArmSmmu4K ] || { echo "ArmSmmu4K kit not found"; exit 1; }

# Packet/command building for the A830 command processor.
for candidate in "$DEV/kits/AdrenoPM4" "$ROOT"/../../../../feeds/AdrenoPM4-*/; do
  if [ -d "$candidate" ]; then
    ln -sfn "$(readlink -f "$candidate")" kits/AdrenoPM4
    echo "miro-private: AdrenoPM4 <- $candidate"
    break
  fi
done
[ -e kits/AdrenoPM4 ] || { echo "AdrenoPM4 kit not found"; exit 1; }

# Compatibility: the copied stage7 scripts import from kits/NativePrelink.
[ -e kits/XnuPrelink ] && ln -sfn "$ROOT/kits/XnuPrelink" kits/NativePrelink

echo "miro-private: ArmCpu + ArmDTPlatform"
python3 scripts/build-arm-platform.py

if [ "${UNIXNU_XNU_ARCH:-arm64}" = "arm64e" ]; then
  # arm64e profile (iPadOS 26): the remaining steps are tied to 21H461.
  #   - ShengPlatformPower and the legacy display builder audit original ABI addresses that only
  #     exist in the 21H461 kernelcache (audit-original-pmgr.py pins its sha256);
  #   - the storage archives below are already produced by build-sheng-source-storage.py, so
  #     appending a second NativeUfs/NativeRamBlock object would duplicate symbols.
  echo "miro-private: arm64e profile: stopping after the platform drivers"
  echo "miro-private: skipped ShengPlatformPower, legacy display and the storage archive merge"
  echo "miro-private: done"
  exit 0
fi

echo "miro-private: Adreno830"
python3 scripts/miro-link-adreno830.py "$ROOT"   # [/miro-adreno830-link]
python3 scripts/build-adreno830.py --tree "$ROOT" --source "$ROOT/drivers/Adreno830" --out "$ROOT/build/adreno830"

# Appends the board glue and the pinned gen80000 firmware to libAdreno830.a.
echo "miro-private: A830 board glue + firmware"
python3 scripts/build-miro-gpu.py   # [/miro-adreno830-glue]

echo "miro-private: ShengPlatformPower"
python3 scripts/build-sheng-platform-power.py --kernelcache "$KC"

echo "miro-private: legacy display"
export UNIXNU_BOARD_KIT="${UNIXNU_BOARD_KIT:-miro}"
# The peripherals stay in the archive: the display reads the panel's brightness state from them
# (pagani_panel_*, pagani_input_stage), and a display-only archive leaves those undefined at link.
export UNIXNU_DISPLAY_NO_PERIPHERALS="${UNIXNU_DISPLAY_NO_PERIPHERALS:-0}"
export UNIXNU_DISPLAY_STUB_SRC="${UNIXNU_DISPLAY_STUB_SRC:-$DEV/package/panel_stub.cpp}"
python3 scripts/build-stage7-display.py --kernelcache "$KC"

# Wi-Fi bring-up: the chip's own PCIe link, MHI loader and firmware reader. Its archive is force-loaded
# by build-xnu-4k-baseline.sh, and Stage7Probe calls pagani_wifi_start as a weak symbol, so a kernel
# built without this step still links.
echo "miro-private: PaganiWifi"
python3 scripts/build-pagani-wifi.py
# Peach (WCN7860/7880) native driver: the ported BSD Wi-Fi stack from the u0er repository.
echo "miro-private: PeachWifi"
python3 scripts/build-peach-wifi.py
# The ath12k stack (stage 6): its own freestanding archive, force-loaded next to libPaganiWifi.a.
echo "miro-private: Ath12kWifi stack"
python3 scripts/build-pagani-stack.py

# [miro-link-fix] storage archives: use the BOARD drivers, then wire them into
# the archives build-xnu actually links. See HANDOVER 19:2x.
mkdir -p /tmp/miro-bin
ln -sfn "$(command -v llvm-nm-21)" /tmp/miro-bin/nm
ln -sfn "$(command -v llvm-ar-21)" /tmp/miro-bin/ar
export PATH="/tmp/miro-bin:$PATH"
export CCC_OVERRIDE_OPTIONS='# +-Wno-error +-Wno-missing-designated-field-initializers +-Wno-unknown-warning-option'
python3 scripts/build-native-ufs.py --root-windows
python3 - <<'PY_GEN'
import hashlib, json, subprocess
from pathlib import Path
root = Path.cwd()
obj = root / 'build/native-ufs/NativeUfs.o'
imports = [n for n in subprocess.check_output(
    ['llvm-nm-21', '-u', '-j', str(obj)], text=True).split()
    if 'IOBlockStorageDevice' in n]
(root / 'build/native-ufs/bindings.json').write_text(json.dumps({
    'compiled_object_sha256': hashlib.sha256(obj.read_bytes()).hexdigest(),
    'bindings': {n: 0 for n in imports}}, indent=2) + '\n')
print('miro-link-fix: native-ufs bindings', len(imports))
PY_GEN
python3 scripts/build-native-ufs.py --component NativeRamBlock --root-windows
AR="$(command -v llvm-ar-21)"
"$AR" r build/sheng-ufs/libShengUfs.a build/native-ufs/NativeUfs.o build/native-ufs/original-bindings.o
"$AR" r build/ram-block/libRamBlock.a build/native-ram-block/NativeRamBlock.o
cp build/native-ram-block/NativeRamBlock.o build/ram-block/NativeRamBlock.o
python3 scripts/build-native-aes-bindings.py
python3 - <<'PY_BIND'
import hashlib, json, shutil, subprocess
from pathlib import Path
root = Path.cwd()
common = json.loads((root / 'build/native-ufs/bindings.json').read_text())['bindings']
# The UFS table is a placeholder (every value 0).  build-miro-ufs-bindings.py resolves the same
# imports to real kernelcache addresses; when that table exists, every transport must adopt it,
# because the link check requires one identical table and zeros would bind the class at 0.
resolved = root / 'build/native-virtio-block/bindings.json'
if resolved.is_file():
    _candidate = json.loads(resolved.read_text())['bindings']
    if any(isinstance(v, str) for v in _candidate.values()):
        common = _candidate
pairs = (
    (root / 'build/virtio-mmio-block-verified-bundle/libVirtioMmioBlock.a',
     root / 'build/virtio-mmio-block-verified-bundle/NativeVirtioBlock.o'),
    # The kernel link reads this one (build-xnu-4k-baseline.sh:688), not the -verified-bundle copy.
    (root / 'build/virtio-mmio-block/libVirtioMmioBlock.a',
     root / 'build/native-virtio-block/NativeVirtioBlock.o'),
    (root / 'build/ram-block/libRamBlock.a',
     root / 'build/ram-block/NativeRamBlock.o'),
    # The kernel link reads these two (XNU_NATIVE_*_ARCHIVE), so they need the same table.
    (root / 'build/native-virtio-block/libNativeVirtioBlock.a',
     root / 'build/native-virtio-block/NativeVirtioBlock.o'),
    (root / 'build/native-ram-block/libNativeRamBlock.a',
     root / 'build/native-ram-block/NativeRamBlock.o'),
)
import shutil as _shutil
_ar = _shutil.which('llvm-ar-21') or _shutil.which('llvm-ar') or 'ar'
for archive, real in pairs:
    expected = archive.with_name(archive.stem.removeprefix('lib') + '.o')
    if real.is_file():
        # Always refresh from the object that defines the storage symbols, then rebuild the
        # archive with a symbol map: `ar r` leaves the map empty and the kernel link turns the
        # imports into "symbol(s) not found".
        if real != expected:
            _shutil.copy2(real, expected)
        if archive.is_symlink():
            archive.unlink()
        archive.unlink(missing_ok=True)
        subprocess.run([_ar, 'rcs', str(archive), str(expected)], check=True)
    archive.with_name('bindings.json').write_text(json.dumps({
        'compiled_object_sha256': hashlib.sha256(expected.read_bytes()).hexdigest(),
        'bindings': common}, indent=2) + '\n')
    print('miro-link-fix: bindings', archive.parent.name)
PY_BIND
# [/miro-link-fix]

echo "miro-private: done"
