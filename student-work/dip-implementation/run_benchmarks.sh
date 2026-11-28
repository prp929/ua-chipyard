#!/bin/bash
set -euo pipefail

SIM_DIR="/workspace/chipyard/sims/verilator"
BENCH="/workspace/chipyard/student-work/dip-implementation/benchmarks/cache_suite.riscv"
RESULTS_DIR="/workspace/chipyard/student-work/dip-implementation/results"
STUDENT_DIR="/workspace/chipyard/student-work/dip-implementation"

mkdir -p "$RESULTS_DIR"

if [ ! -f "$BENCH" ]; then
    echo "ERROR: Benchmark binary $BENCH not found!"
    exit 1
fi

CONFIGS=("EceProjectLRUConfig" "EceProjectBIPConfig" "EceProjectDIPConfig")

cd "$SIM_DIR"

for cfg in "${CONFIGS[@]}"; do
    SIM_BIN="./simulator-chipyard.harness-${cfg}"
    if [ ! -f "$SIM_BIN" ] && [ "$cfg" = "EceProjectDIPConfig" ]; then
        if [ -f "./simulator-chipyard.harness-EceProjectBaselineConfig" ]; then
            SIM_BIN="./simulator-chipyard.harness-EceProjectBaselineConfig"
        fi
    fi

    echo "=========================================================="
    echo "[$(date +%T)] Starting $cfg with cache_suite.riscv"
    echo "=========================================================="

    "$SIM_BIN" "$BENCH" 2>&1 | tee "${RESULTS_DIR}/cache_suite_${cfg}.log"

    echo "[$(date +%T)] Completed $cfg"
done

echo "=========================================================="
echo "All configurations completed. Generating summary table..."
echo "=========================================================="
python3 "${STUDENT_DIR}/parse_results.py"
