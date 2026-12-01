#!/usr/bin/env python3
"""Compile Stage 7 components with the kernel's own ABI and compiler flags."""
import os
import argparse
import json
import runpy
from pathlib import Path
import macho_target
import struct
import subprocess


def c_command(command):
    arguments=iter(command);result=[]
    for value in arguments:
        if value=='-x':
            next(arguments)
        elif value not in ('-fapple-kext','-fno-rtti','-fno-exceptions','-fno-threadsafe-statics',
                           '-fcxx-modules','-fvisibility-inlines-hidden','-fsized-deallocation',
                           '-fno-c++-static-destructors') and not value.startswith(('-x','-std=','-stdlib=','--driver-mode=')):
            result.append(value)
    result[1:1]=['--driver-mode=gcc','-x','c','-std=gnu11']
    return result


root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('component', choices=['NativeLegacyDisplay', 'NativeGOPPresenter', 'NativeKeyStoreEvents', 'Stage7Probe', 'PaganiInput', 'PaganiS3910', 'PaganiGeniSpi', 'PaganiPanel'])
component = parser.parse_args().component
directory = root / 'build' / ('native-keystore-events' if component == 'NativeKeyStoreEvents' else 'native-legacy-display')
if component.startswith('Pagani'):
    directory = root / 'build/pagani-peripherals'
directory.mkdir(parents=True, exist_ok=True)
source = (root / 'drivers/Stage7Probe/Stage7Probe.cpp' if component == 'Stage7Probe' else
          root / 'drivers' / ('NativeMobileDisplay' if component in ('NativeLegacyDisplay', 'NativeGOPPresenter') else component) / (component + '.cpp'))
if component in ('PaganiS3910','PaganiGeniSpi'):
    source = root / ('drivers/PaganiInput/S3910.c' if component=='PaganiS3910' else 'drivers/QcomGeniSpi/GeniSpi.c')
record = json.loads((root / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))
obj = directory / (component + '.o')
compile_command = runpy.run_path(str(root / 'scripts/build-arm-platform.py'))['compile_command']
arguments = iter(compile_command(record, source, obj))
command = []
# Keep XNU's ABI; use the reference driver's warning policy instead of -Weverything.
for value in arguments:
    if value == '-Xclang':
        option = next(arguments)
        if not option.startswith('-W'):
            command += [value, option]
    elif not value.startswith('-W'):
        command.append(value)
if source.suffix == '.c':
    command=c_command(command)
command += ['-mgeneral-regs-only', '-Wall', '-Wextra', '-Werror', '-Wno-c++11-narrowing', '-Wno-missing-field-initializers', '-Wno-unnecessary-virtual-specifier', '-Wno-unused-parameter',
            '-Wno-c99-designator', '-Wno-reorder-init-list', '-Wno-deprecated-enum-enum-conversion',
            '-I', str(directory), '-I', str(root / '.cache/xnu-work/osfmk')]
if component.startswith('Pagani'):
    command += ['-I', str(root / 'kits/Sm8750Platform'), '-I', str(root / 'kits' / os.environ.get('UNIXNU_BOARD_KIT', 'oneplus13t')),
                '-I', str(root / 'drivers/QcomGeniSpi')]
subprocess.run(command, cwd=record['directory'], check=True)
data = obj.read_bytes()
macho_target.check_header(data[:16], component)
macho_target.require_deployment(data, component)
print(component + ': compile and object ABI checks passed')
