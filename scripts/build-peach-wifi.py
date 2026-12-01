#!/usr/bin/env python3
"""Compile the ported Peach (WCN7860/7880) Wi-Fi driver with the kernel's own ABI.

Mirrors scripts/build-pagani-wifi.py: the Peach sources are a directory of translation
units (bsd/dev/pandora_wifi.c, bsd/dev/pandora_files.c, bsd/dev/qcom/Peach*.c) plus the
IOKit bridge (iokit/Kernel/arm/PeachWLAN.cpp).  PANDORA/KERNEL are defined here because
the sources are gated on them.
"""
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('MIRO_TREE') or Path(__file__).resolve().parents[1])
OUT = ROOT / 'build/peach-wifi'
DEV = Path(os.environ.get('UNIXNU_DEVICE', ROOT))
DRIVER = ROOT / 'drivers/PeachWifi'
if not DRIVER.is_dir():
    DRIVER = DEV / 'drivers/PeachWifi'

C_SOURCES = (['bsd/dev/pandora_wifi.c', 'miro_peach_platform.c'] +
             sorted(str(p.relative_to(DRIVER)) for p in (DRIVER / 'bsd/dev/qcom').glob('Peach*.c')))
CPP_SOURCES = []  # MIRO_SKIP_WLAN_CPP: the IOKit bridge needs kext-class bindings; the C stack links first

WARNINGS = ['-Wall', '-Wextra', '-Wno-c++11-narrowing', '-Wno-missing-field-initializers',
            '-Wno-unnecessary-virtual-specifier', '-Wno-unused-parameter', '-Wno-c99-designator',
            '-Wno-reorder-init-list', '-Wno-deprecated-enum-enum-conversion',
            '-Wno-unknown-warning-option', '-Wno-missing-include-dirs']


def c_flags(command):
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


def build_command(record, source, obj, includes):
    compile_command = runpy.run_path(str(ROOT / 'scripts/build-arm-platform.py'))['compile_command']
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
    command += ['-mgeneral-regs-only'] + WARNINGS + ['-DPANDORA=1', '-DKERNEL=1',
                '-fno-sanitize=undefined', '-fno-sanitize-recover=all',
                '-fno-stack-protector', '-fno-builtin-bzero',
                '-DMIRO_PEACH=1', '-UVM_TAG_SIZECLASSES', '-DVM_TAG_SIZECLASSES=0']
    command += ['-Dprintf=peach_logf', '-include', str(DRIVER / 'peach_log.h')]
    for path in includes:
        command += ['-I', str(path)]
    return command


def main():
    record = json.loads((ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/'
                         'IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))
    OUT.mkdir(parents=True, exist_ok=True)
    includes = [
        DRIVER, DRIVER / 'bsd/dev', DRIVER / 'bsd/dev/qcom',
        DRIVER / 'iokit/Kernel/arm', DRIVER / 'bsd/dev/adreno',
        ROOT / 'kits/ArmSmmu4K', DEV / 'kits/ArmSmmu4K',
        ROOT / '.cache/xnu-work/osfmk',
    ]
    exclude = {p.strip() for p in os.environ.get('PEACH_EXCLUDE', '').split(',') if p.strip()}
    objects = []
    failed = 0
    for rel in C_SOURCES + CPP_SOURCES:
        if os.path.basename(rel) in exclude or rel in exclude:
            print(f'skip {rel} (PEACH_EXCLUDE)')
            continue
        source = DRIVER / rel
        if not source.is_file():
            continue
        obj = OUT / (rel.replace('/', '__') + '.o')
        command = build_command(record, source, obj, includes)
        r = subprocess.run(command, cwd=record['directory'], capture_output=True, text=True)
        if r.returncode:
            failed += 1
            print(f'FAIL {rel}')
            print((r.stderr or r.stdout)[-4000:])
        else:
            objects.append(obj)
            print(f'ok   {rel}')
    print(f'compiled {len(objects)} objects, {failed} failed')
    if objects:
        archive = OUT / 'libPeachWifi.a'
        archive.unlink(missing_ok=True)
        ar = 'llvm-ar-21'
        if subprocess.run(['sh', '-c', 'command -v llvm-ar-21'], capture_output=True).returncode:
            ar = 'llvm-ar'
        subprocess.run([ar, 'rcs', str(archive)] + [str(o) for o in objects], check=True)
        print('archive', archive)


if __name__ == '__main__':
    main()
