#!/usr/bin/env bash
set -euo pipefail

project="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chipyard="${CHIPYARD_ROOT:-/workspace/chipyard}"
cache="$chipyard/generators/rocket-chip-inclusive-cache"
patch="$project/patches/inclusive-cache-combined.patch"
config="$chipyard/generators/chipyard/src/main/scala/config/L2SweepConfigs.scala"

if git -C "$cache" apply --check "$patch"; then
    git -C "$cache" apply "$patch"
elif git -C "$cache" apply --reverse --check "$patch"; then
    echo "L2 sweep patch is already applied."
else
    echo "ERROR: L2 sources differ from the expected clean or patched state." >&2
    exit 1
fi

if [ -e "$config" ] || [ -L "$config" ]; then
    if [ "$(readlink -f "$config")" != "$project/L2SweepConfigs.scala" ]; then
        echo "ERROR: refusing to replace $config." >&2
        exit 1
    fi
else
    ln -s "$project/L2SweepConfigs.scala" "$config"
fi
echo "L2 sweep configuration installed."
