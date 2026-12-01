#!/usr/bin/env bash
set -euo pipefail

project="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chipyard="${CHIPYARD_ROOT:-/workspace/chipyard}"
cache="$chipyard/generators/rocket-chip-inclusive-cache"
patch="$project/patches/inclusive-cache-combined.patch"
counter_patch="$project/patches/inclusive-cache-counters.patch"
config="$chipyard/generators/chipyard/src/main/scala/config/L2SweepConfigs.scala"

if git -C "$cache" apply --ignore-space-change --recount --reverse --check "$counter_patch" 2>/dev/null; then
    echo "L2 sweep and counter patches are already applied."
else
    if git -C "$cache" apply --check "$patch" 2>/dev/null; then
        git -C "$cache" apply "$patch"
    elif git -C "$cache" apply --reverse --check "$patch" 2>/dev/null; then
        echo "L2 sweep patch is already applied."
    else
        echo "ERROR: L2 sources differ from the expected clean or patched state." >&2
        exit 1
    fi

    if git -C "$cache" apply --ignore-space-change --recount --check "$counter_patch" 2>/dev/null; then
        git -C "$cache" apply --ignore-space-change --recount "$counter_patch"
    else
        echo "ERROR: L2 counter sources differ from the expected clean or patched state." >&2
        exit 1
    fi
fi

if [ -e "$config" ] || [ -L "$config" ]; then
    if [ "$(readlink -f "$config")" != "$(readlink -f "$project/L2SweepConfigs.scala")" ]; then
        echo "ERROR: refusing to replace $config." >&2
        exit 1
    fi
else
    ln -s "$project/L2SweepConfigs.scala" "$config"
fi
echo "L2 sweep configuration installed."
