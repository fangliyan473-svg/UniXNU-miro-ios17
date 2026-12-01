#!/usr/bin/env python3
"""Build the source ArmDTPlatform and ArmCpu with XNU's recorded IOKit flags."""
import json
import macho_target
import struct
import subprocess
from pathlib import Path


def compile_command(record, source, output):
    args = iter(record['arguments'])
    command = []
    found_source = False
    for value in args:
        if value == record['file']:
            command.append(str(source))
            found_source = True
        elif value == '-o':
            next(args)
            command.extend(['-o', str(output)])
        elif value in ('-MF', '-MJ', '-MT', '-MQ'):
            next(args)
        elif value not in ('-MD', '-MMD', '-MP'):
            command.append(value)
    if not found_source or '-o' not in command:
        raise ValueError('IOKit compile record lacks its source or output argument')
    return command


def main():
    root = Path(__file__).resolve().parents[1]
    recipe = root / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    record = json.loads(recipe.read_text().strip().rstrip(','))
    for driver, folder, extra in [('ArmDTPlatform', 'armdt-platform', ()),
                                  ('ArmCpu', 'armcpu', ('CpuFreq',))]:
        output = root / 'build' / folder
        output.mkdir(parents=True, exist_ok=True)
        archive = output / f'lib{driver}.a'
        archive.unlink(missing_ok=True)
        for name in (driver,) + extra:
            obj = output / f'{name}.o'
            command = compile_command(record, root / 'drivers' / ('Pagani' + driver) / f'{name}.cpp', obj)
            subprocess.run(command, cwd=record['directory'], check=True)
            with obj.open('rb') as stream:
                header = stream.read(16)
            if len(header) != 16:
                raise SystemExit(f'{name}: truncated Mach-O header')
            macho_target.check_header(header, name)
            subprocess.run(['xcrun', 'ar', 'rcs', archive, obj], check=True)
        print(archive)


if __name__ == '__main__':
    main()
