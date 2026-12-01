#!/usr/bin/env python3
# 幂等地把 Adreno830 的 force_load 段插入引擎的内核链接脚本。
# build-xnu-4k-baseline.sh 位于装配出来的树里，重新装配会覆盖它；
# 因此由 build-miro-private.sh（[kernel] archives 条目，先于链接执行）每次构建时补齐。
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else '.')
script = root / 'scripts' / 'build-xnu-4k-baseline.sh'
if not script.is_file():
    sys.exit(f'{script} missing')

text = script.read_text()
if 'XNU_NATIVE_ADRENO830' in text:
    print('adreno830-link: already present')
    sys.exit(0)

block = (
    '  if [ "${XNU_NATIVE_ADRENO830:-0}" = 1 ]; then\n'
    '    # miro: the Gen8 GPU driver (drivers/Adreno830) and its kits, built by build-adreno830.py.\n'
    '    A830_ARCHIVE=$ROOT/build/adreno830/libAdreno830.a\n'
    '    test -f "$A830_ARCHIVE"\n'
    '    KERNEL_EXTRA_ARCHIVES="$KERNEL_EXTRA_ARCHIVES -Wl,-force_load,$A830_ARCHIVE"\n'
    '    KERNEL_ARCHIVE_DEPENDENCIES="$KERNEL_ARCHIVE_DEPENDENCIES $A830_ARCHIVE"\n'
    '  fi\n'
)
anchor = '  if [ "$NATIVE_MOBILE_DISPLAY" = 1 ]; then\n'
if anchor not in text:
    sys.exit('adreno830-link: anchor not found in build-xnu-4k-baseline.sh')
script.write_text(text.replace(anchor, block + anchor, 1))
print('adreno830-link: inserted force_load block')
