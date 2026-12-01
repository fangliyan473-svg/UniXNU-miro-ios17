#!/usr/bin/env python3
"""Compile the 13T early screen console with the actual XNU C ABI."""
import json
import os
from pathlib import Path
import runpy
import re
import macho_target
import struct
import shutil
import subprocess


def main():
    if any(os.environ.get(name) != '1' for name in
           ('XNU_EARLY_BOOT_PROGRESS', 'XNU_ARM_DT_PLATFORM', 'XNU_ARMCPU')):
        raise SystemExit('13T boot progress requires early progress, ArmDTPlatform and ArmCpu')
    root = Path(__file__).resolve().parents[1]
    compile_command = runpy.run_path(str(root / 'scripts/build-arm-platform.py'))['compile_command']
    recipe = root / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/startup.o.json'
    record = json.loads(recipe.read_text().strip().rstrip(','))
    output = root / 'build/boot-progress'
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(['python3', root / 'scripts/prepare-boot-logo.py',
                    root / '../../../../ipsw/21H461/applelogo@2732~ipad.im4p', output / 'BootLogo.h'], check=True)
    source = root / 'drivers/BootProgress'
    obj = output / 'BootProgress.o'
    command = compile_command(record, source / 'BootProgress.c', obj)
    # Bootstrap records disable the hooks; this object supplies their enabled implementation.
    args = iter(command)
    command = []
    for value in args:
        if value == '-D':
            define = next(args)
            if not define.startswith(('XNU_BOOT_PROGRESS=', 'XNU_EARLY_BOOT_PROGRESS=')):
                command += [value, define]
        elif not value.startswith(('-DXNU_BOOT_PROGRESS=', '-DXNU_EARLY_BOOT_PROGRESS=')):
            command.append(value)
    command += ['-DXNU_BOOT_PROGRESS=1', '-DXNU_EARLY_BOOT_PROGRESS=1',
                '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-mgeneral-regs-only', '-fno-jump-tables',
                '-I' + str(root / 'drivers/PaganiDarwinBoot/DarwinBootPkg/Driver'), '-I' + str(output)]
    # -ftrivial-auto-var-init=zero turns every automatic array past the inline threshold into a
    # bzero call, which is exactly what the freestanding check below rejects: the early console
    # runs before the kernel runtime exists. The arrays that need zeroing do it at their use
    # sites, so drop the flag rather than teach the object to link against libkern.
    command = [value for value in command if not value.startswith('-ftrivial-auto-var-init')]
    subprocess.run(command, cwd=record['directory'], check=True)
    entry = output / 'Entry.o'
    subprocess.run(['xcrun', 'clang', '-target', macho_target.TRIPLE, '-c', source / 'Entry.S', '-o', entry], check=True)
    for path in (obj, entry):
        macho_target.check_header(path.read_bytes()[:16], path)
    undefined = subprocess.check_output(['xcrun', 'nm', '-u', obj], text=True)
    if any(name in undefined for name in ('_memset', '_memcpy', '_bzero', 'stack_chk', 'chkstk')):
        raise SystemExit('Early console unexpectedly depends on a compiler runtime helper: ' + undefined)
    assembly = subprocess.check_output(['llvm-objdump', '-d', '--no-show-raw-insn', '--no-leading-addr', obj], text=True)
    if re.search(r'\b(?:[qds][0-9]+|v[0-9]+\.[0-9a-z]+)\b', assembly):
        raise SystemExit('Early/IRQ console unexpectedly uses FP/SIMD registers')
    extra_objs = []
    for name in ('RamoopsLog', 'GunyahWdog', 'UfsLog'):
        csrc = source / (name + '.c')
        if not csrc.is_file():
            continue
        eobj = output / (name + '.o')
        ecmd = list(command)
        for i, value in enumerate(ecmd[:-1]):
            if value == '-o':
                ecmd[i + 1] = str(eobj)
                break
        else:
            ecmd = ecmd[:-1] + ['-o', str(eobj), str(csrc)]
            ecmd[ecmd.index(str(obj)) if str(obj) in ecmd else 0:0] = []
        # the last argument is the source file
        if ecmd[-1] != str(csrc):
            ecmd[-1] = str(csrc)
        ecmd = [c for c in ecmd if c != '-mgeneral-regs-only']
        subprocess.run(ecmd, cwd=record['directory'], check=True)
        extra_objs.append(eobj)
    extra_objs = []
    for name in ('RamoopsLog', 'GunyahWdog', 'UfsLog'):
        csrc = source / (name + '.c')
        if not csrc.is_file():
            continue
        eobj = output / (name + '.o')
        ecmd = list(command)
        for i, value in enumerate(ecmd[:-1]):
            if value == '-o':
                ecmd[i + 1] = str(eobj)
                break
        ecmd[-1] = str(csrc)
        ecmd = [c for c in ecmd if c != '-mgeneral-regs-only']
        subprocess.run(ecmd, cwd=record['directory'], check=True)
        extra_objs.append(eobj)


    archive.unlink(missing_ok=True)
    subprocess.run(['xcrun', 'ar', 'rcs', archive, obj, entry] + [str(o) for o in extra_objs], check=True)
    print(archive)


if __name__ == '__main__':
    main()
