#!/usr/bin/env python3
"""Compile the ported PaganiWifi component with the kernel's own ABI and compiler flags.

Same recipe as build-stage7-driver.py, except that this component is a directory of translation
units rather than a single source file: the chip bring-up (PaganiWifi.cpp), its helpers, the MHI
loader, the firmware reader and, when the profile includes it, the ath12k stack.
"""
import argparse
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('MIRO_TREE') or Path(__file__).resolve().parents[1])
OUT = ROOT / 'build/pagani-wifi'
DEV = Path(os.environ.get('UNIXNU_DEVICE', ROOT))
DRIVER = ROOT / 'drivers/PaganiWifi'
if not DRIVER.is_dir():
    DRIVER = DEV / 'drivers/PaganiWifi'

# The bring-up path only: the stack (stage 6) is added separately because it needs its own include
# tree and, on a kernel that carries it, its own ABI check.
BASE_SOURCES = ['PaganiWifi.cpp', 'WifiBringup.cpp', 'WifiDma.c', 'WifiFirmware.c', 'FatVolume.c',
                'MiroMhi/miro_qrtr.c', 'MiroMhi/miro_qmi.c', 'MiroMhi/miro_mhi_boot.c',
                'MiroMhi/miro_mhi_fw.c', 'MiroMhi/miro_mhi_wlfw.c', 'MiroMhi/miro_glue.c',
                'WifiMhiLoad.c', 'MhiBoot.c', 'WifiPmic.c', 'WifiRddm.c', 'WifiFat.c',
                'PaganiWifiNet.cpp']


def c_flags(command):
    """build-stage7-driver's C conversion, kept identical so the ABI matches."""
    arguments = iter(command)
    result = []
    for value in arguments:
        if value == '-x':
            next(arguments)
        elif value not in ('-fapple-kext', '-fno-rtti', '-fno-exceptions', '-fno-threadsafe-statics',
                           '-fcxx-modules', '-fvisibility-inlines-hidden', '-fsized-deallocation',
                           '-fno-c++-static-destructors') and not value.startswith(
                               ('-x', '-std=', '-stdlib=', '--driver-mode=')):
            result.append(value)
    result[1:1] = ['--driver-mode=gcc', '-x', 'c', '-std=gnu11']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-stack', action='store_true',
                        help='also compile the ath12k stack sources (stage 6)')
    args = parser.parse_args()

    record = json.loads((ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/'
                         'IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))
    compile_command = runpy.run_path(str(ROOT / 'scripts/build-arm-platform.py'))['compile_command']
    OUT.mkdir(parents=True, exist_ok=True)

    includes = [
        DRIVER,
        DRIVER / 'MiroMhi',
        DRIVER / 'MiroMhi/include',
        DEV / 'drivers/Adreno830/platform/sm8750',
        ROOT / 'drivers/Adreno830/platform/sm8750',
        ROOT / 'drivers/QcomGeniSpi',
        ROOT / 'kits/Sm8750Platform',
        ROOT / 'kits' / os.environ.get('UNIXNU_BOARD_KIT', 'miro'),
        ROOT / '.cache/xnu-work/osfmk',
    ]
    # The bring-up code includes nw_abi.h for the stack's request layouts even when the stack itself
    # is not being compiled, so the stack's include tree is always on the path.
    # The SoC feed and the storage feed carry two headers this driver needs: SmmuTakeover (the
    # stream planner NativeUfs also uses) and, through the sm8750 kit, the platform layer.
    feeds = ROOT.parents[3] / 'feeds'
    for feed in sorted(feeds.glob('UniXNU-sm8750-common-*')):
        if (feed / 'kits/Sm8750Platform').is_dir():
            includes.append(feed / 'kits/Sm8750Platform')
            break
    for feed in sorted(feeds.glob('ShengUfs-*')):
        includes.append(feed)
        break
    stack = DRIVER / 'Ath12kWifi'
    includes += [stack / 'include', stack / 'shim', stack / 'src']
    if args.with_stack:
        pass

    sources = list(BASE_SOURCES)
    if args.with_stack:
        sources += [str(p.relative_to(DRIVER)) for p in sorted((DRIVER / 'Ath12kWifi/src').glob('*.c'))]

    objects = []
    for name in sources:
        source = DRIVER / name
        obj = OUT / (Path(name).stem + '.o')
        command = []
        arguments = iter(compile_command(record, source, obj))
        for value in arguments:
            if value == '-Xclang':
                option = next(arguments)
                if not option.startswith('-W'):
                    command += [value, option]
            elif not value.startswith('-W'):
                command.append(value)
        if source.suffix == '.c':
            command = c_flags(command)
        command += ['-mgeneral-regs-only', '-Wall', '-Wextra', '-Wno-c++11-narrowing',
                    '-Wno-missing-field-initializers', '-Wno-unnecessary-virtual-specifier',
                    '-Wno-unused-parameter', '-Wno-c99-designator', '-Wno-reorder-init-list',
                    '-Wno-deprecated-enum-enum-conversion']
        for path in includes:
            command += ['-I', str(path)]
        print(f'pagani-wifi: {name}')
        subprocess.run(command, cwd=record['directory'], check=True)
        if source.suffix == '.cpp':
            # Static initialisers must not run during early boot (there is no log yet and the net
            # classes are registered late by pagani_wifi_net_start), and the constructor symbol has to
            # stay global or the initialiser list's relocation cannot resolve.
            objcopy = Path('/usr/bin/llvm-objcopy')
            if objcopy.is_file():
                subprocess.run([str(objcopy), '--remove-section=__DATA,__mod_init_func',
                                f'--globalize-symbol=__GLOBAL__sub_I_{source.name}', str(obj)],
                               check=True, capture_output=True)
        objects.append(obj)

    archive = OUT / 'libPaganiWifi.a'
    archive.unlink(missing_ok=True)
    subprocess.run(['llvm-ar-21', 'rcs', str(archive)] + [str(o) for o in objects], check=True)
    print(f'pagani-wifi: {len(objects)} objects -> {archive.relative_to(ROOT)}')


if __name__ == '__main__':
    sys.exit(main())
