#!/usr/bin/env python3
"""Compile the Ath12kWifi stack (ath12k + MHI host + QMI + shims) for the kernel's ABI.

Same layout rules as build-pagani-wifi.py: ROOT is the build tree (MIRO_TREE or the script's parent),
the driver sources live in ROOT/drivers/PaganiWifi when present, else under UNIXNU_DEVICE (the
device repository).  The stack keeps Linux's sources nearly untouched on top of the Ath12kWifi
shims, so it is built with its own freestanding flag set (the one its host build uses, retargeted at
arm64-apple-ios17) rather than the XNU header environment.

usage: build-pagani-stack.py [--out DIR] [--verbose]
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('MIRO_TREE') or Path(__file__).resolve().parents[1])
DEV = Path(os.environ.get('UNIXNU_DEVICE') or (Path.home() / 'miroboard-main'))
DRIVER = ROOT / 'drivers/PaganiWifi'
if not DRIVER.is_dir():
    DRIVER = DEV / 'drivers/PaganiWifi'
STACK = DRIVER / 'Ath12kWifi'
OUT = ROOT / 'build/pagani-wifi-stack'

PREFIX = 'ath12k:'
MHI_PREFIX = 'mhi:'


def resolve(entry: str) -> Path:
    if entry.startswith(MHI_PREFIX):
        return STACK / 'out/mhi-src' / entry[len(MHI_PREFIX):]
    return STACK / entry


def sources():
    out = []
    for line in (STACK / 'tools/sources.txt').read_text().splitlines():
        entry = line.strip()
        if not entry or entry.startswith('#'):
            continue
        entry = entry.split()[0]
        if entry.startswith(PREFIX):
            name = entry[len(PREFIX):]
            path = STACK / 'out/ath12k-src' / name
        else:
            path = resolve(entry)
        if not path.is_file():
            raise SystemExit(f'missing stack source: {path}')
        out.append(path)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', default=str(OUT))
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    clang = shutil.which('clang') or 'clang'
    resource = subprocess.check_output([clang, '-print-resource-dir'], text=True).strip()
    shim = STACK / 'shim'
    flags = [
        '-target', 'arm64-apple-ios17.0', '-mkernel', '-mgeneral-regs-only',
        '-fno-builtin', '-fno-common', '-ffreestanding', '-fno-strict-aliasing',
        '-funsigned-char', '-nostdinc', '-std=gnu11', '-O2', '-g', '-w',
        '-ferror-limit=0', '-DCONFIG_ATH12K_DEBUG',
        '-isystem', str(shim / 'libc'), '-isystem', str(Path(resource) / 'include'),
        '-I', str(shim / 'include'), '-I', str(STACK / 'include'), '-I', str(STACK / 'src'),
        '-I', str(STACK / 'out/pinned'), '-I', str(STACK / 'out/ath12k-src'),
        '-I', str(STACK / 'out/mhi-src'), '-I', str(STACK / 'out'),
        '-include', 'lx_pci.h',
    ]
    def object_name(source: Path) -> str:
        parts = source.relative_to(STACK).parts
        if parts[:2] == ('out', 'ath12k-src'):
            return ('w7_' if len(parts) > 3 and parts[2] == 'wifi7' else 'w_') + source.stem + '.o'
        if parts[:2] == ('out', 'mhi-src'):
            return 'mhi_' + source.stem + '.o'
        if parts[:2] == ('shim', 'src'):
            return 'shim_' + source.stem + '.o'
        if parts[:2] == ('deps', 'linux'):
            return 'dep_' + source.stem + '.o'
        return 'nw_' + source.stem + '.o'

    objects = []
    failures = []
    for source in sources():
        obj = out / object_name(source)
        command = [clang] + flags + ['-c', str(source), '-o', str(obj)]
        if args.verbose:
            print(' '.join(command))
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        if result.returncode:
            failures.append((source, result.stderr))
            print(f'FAIL {source.relative_to(STACK)}')
            continue
        objects.append(obj)
    if failures:
        for source, error in failures[:6]:
            print(f'--- {source.relative_to(STACK)}')
            print('\n'.join(error.splitlines()[:12]))
        raise SystemExit(f'{len(failures)} source(s) failed')
    archive = out / 'libPaganiWifiStack.a'
    archive.unlink(missing_ok=True)
    subprocess.run(['llvm-ar-21', 'rcs', str(archive)] + [str(o) for o in objects], check=True)
    print(f'pagani-stack: {len(objects)} objects -> {archive.relative_to(ROOT)}')


if __name__ == '__main__':
    sys.exit(main())
