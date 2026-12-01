#!/bin/bash
# Build the real verified-root probe bundle and the verified virtio transport.
# clang-24 promotes unsafe-buffer-usage and shadow-header diagnostics to errors;
# the in-tree kernel env only suppresses the designated-initializer one.
set -euo pipefail
export CCC_OVERRIDE_OPTIONS='# +-Wno-error +-Wno-missing-designated-field-initializers +-Wno-unknown-warning-option'
python3 scripts/build-verified-root-probe.py --component os --include-systemos
python3 scripts/build-arm-driver.py NativeVirtioBlock --verified-root --verified-root-bundle
