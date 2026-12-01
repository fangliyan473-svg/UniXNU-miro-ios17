"""The Mach-O target the kernel build actually uses.

The kernel build exports UNIXNU_XNU_ARCH / UNIXNU_IOS_VERSION from the selected OS profile
(arm64 + 17.0 for iPadOS 17, arm64e + 26.0 for 23F84). The board scripts compile and audit
their own objects, so they must take the architecture and deployment from the same place
instead of hardcoding "ordinary ARM64 / iOS 17".
"""
import os
import struct

ARCH = os.environ.get('UNIXNU_XNU_ARCH', 'arm64')
IOS_VERSION = os.environ.get('UNIXNU_IOS_VERSION', '17.0')
TRIPLE = f'{ARCH}-apple-ios{IOS_VERSION}'
_SUBTYPES = {'arm64': 0, 'arm64e': 2}
if ARCH not in _SUBTYPES:
    raise SystemExit(f'Unsupported kernel architecture {ARCH}')
SUBTYPE = _SUBTYPES[ARCH]
_major, _minor = (IOS_VERSION.split('.') + ['0'])[:2]
DEPLOYMENT = (2, (int(_major) << 16) | (int(_minor) << 8))

MH_MAGIC_64 = 0xfeedfacf
CPU_TYPE_ARM64 = 0x0100000c
MH_OBJECT = 1


def check_header(header, what):
    """Refuse a relocatable object whose architecture is not the kernel target's."""
    magic, cpu, subtype, kind = struct.unpack_from('<4I', header)
    if (magic, cpu, kind) != (MH_MAGIC_64, CPU_TYPE_ARM64, MH_OBJECT) or subtype & 0xff != SUBTYPE:
        raise SystemExit(f'{what}: not an {ARCH} Mach-O object '
                         f'(magic={magic:#x} cpu={cpu:#x} subtype={subtype} kind={kind})')


def deployment_of(data):
    """The (platform, version) pair of the object's LC_BUILD_VERSION, or None."""
    count = struct.unpack_from('<I', data, 16)[0]
    offset, found = 32, None
    for _ in range(count):
        command, size = struct.unpack_from('<II', data, offset)
        if command == 0x32:
            found = struct.unpack_from('<II', data, offset + 8)
        offset += size
    return found


def require_deployment(data, what):
    """Refuse an object built for a different iOS version than the profile's."""
    got = deployment_of(data)
    if got != DEPLOYMENT:
        raise SystemExit(f'{what}: deployment {got}, expected {DEPLOYMENT} ({ARCH} iOS {IOS_VERSION})')
