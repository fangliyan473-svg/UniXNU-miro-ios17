#!/bin/bash
# miro: expose the SoC kit the board drivers include, before any archive compiles them.
# Runs as a [kernel] archives entry with cwd = the assembled tree (same contract as
# build-miro-private.sh, which repeats this link for its own drivers).
set -euo pipefail
DEV=${UNIXNU_DEVICE:-$PWD}
ROOT=$PWD
mkdir -p kits
for candidate in "$DEV/kits/Sm8750Platform" \
                 "$ROOT"/../../../../feeds/UniXNU-sm8750-common-*/kits/Sm8750Platform; do
  if [ -d "$candidate" ]; then
    ln -sfn "$(readlink -f "$candidate")" kits/Sm8750Platform
    echo "miro-kits: Sm8750Platform <- $candidate"
    break
  fi
done
[ -e kits/Sm8750Platform ] || { echo "Sm8750Platform kit not found"; exit 1; }
