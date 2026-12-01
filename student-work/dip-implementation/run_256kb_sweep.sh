#!/usr/bin/env bash
set -euo pipefail

ITERATIONS="${1:-20}"
if ! [[ "$ITERATIONS" =~ ^[1-9][0-9]*$ ]]; then
  echo "Usage: $0 [iterations: 1 | 10 | 20]  (default: 20)" >&2
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHIPYARD_ROOT="${CHIPYARD_ROOT:-/workspace/chipyard}"
SIM_DIR="$CHIPYARD_ROOT/sims/verilator"
BENCH_SRC="$PROJECT_DIR/benchmarks/cache_suite.c"
BENCH_BIN="$PROJECT_DIR/benchmarks/cache_suite.riscv"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/results/sweep-256kb-it${ITERATIONS}}"
BUILD_DIR="$OUT_DIR/build"
RUN_DIR="$OUT_DIR/runs"
JOBS="${JOBS:-$(nproc)}"

CONFIGS=(
  L2SweepLRU256
  L2SweepBIP256T16
  L2SweepBIP256T32
  L2SweepBIP256T64
  L2SweepDIP256T16S16
  L2SweepDIP256T16S32
  L2SweepDIP256T16S64
  L2SweepDIP256T32S16
  L2SweepDIP256T32S32
  L2SweepDIP256T32S64
  L2SweepDIP256T64S16
  L2SweepDIP256T64S32
  L2SweepDIP256T64S64
)

mkdir -p "$BUILD_DIR" "$RUN_DIR"

set +u
source "$CHIPYARD_ROOT/env.sh"
set -u

echo "=========================================================="
echo "[$(date +%T)] Setting up L2 patches & L2SweepConfigs.scala"
echo "=========================================================="
"$PROJECT_DIR/setup_sweep.sh"

echo "=========================================================="
echo "[$(date +%T)] Compiling cache_suite.c (NUM_ITERATIONS=$ITERATIONS)"
echo "=========================================================="
riscv64-unknown-elf-gcc -O2 -static -mcmodel=medany \
  -DNUM_ITERATIONS="$ITERATIONS" \
  -specs=htif_nano.specs -T htif.ld \
  -o "$BENCH_BIN" "$BENCH_SRC" 2>&1 | tee "$BUILD_DIR/benchmark.log"

total=${#CONFIGS[@]}
idx=0
for cfg in "${CONFIGS[@]}"; do
  idx=$((idx + 1))
  sim_bin="$SIM_DIR/simulator-chipyard.harness-${cfg}"
  build_log="$BUILD_DIR/${cfg}.log"
  run_log="$RUN_DIR/${cfg}.log"

  if [ -f "$run_log" ] && grep -q "BENCHMARK COMPLETE" "$run_log" 2>/dev/null; then
    echo "[$(date +%T)] [$idx/$total] Skipping completed $cfg (found $run_log)"
    continue
  fi

  echo ""
  echo "=========================================================="
  if [ -x "$sim_bin" ] && [ "${REBUILD:-0}" != "1" ]; then
    echo "[$(date +%T)] [$idx/$total] Using existing simulator $sim_bin"
  else
    echo "[$(date +%T)] [$idx/$total] Building $cfg (log: $build_log)..."
    make -C "$SIM_DIR" "CONFIG=$cfg" -j"$JOBS" >"$build_log" 2>&1
    echo "[$(date +%T)] [$idx/$total] Build finished for $cfg"
  fi
  echo "=========================================================="

  if [ ! -x "$sim_bin" ]; then
    echo "ERROR: Simulator binary missing: $sim_bin" >&2
    exit 1
  fi

  echo "[$(date +%T)] [$idx/$total] Running cache_suite ($ITERATIONS iters) on $cfg"
  "$sim_bin" "$BENCH_BIN" 2>&1 | tee "$run_log"
done

SUMMARY_CSV="$OUT_DIR/summary.csv"
SUMMARY_TXT="$OUT_DIR/summary.txt"

echo "config,workload,cycles,instructions,ipc,cpi,l2_hits,l2_misses,l2_mpki,checksum" > "$SUMMARY_CSV"
for cfg in "${CONFIGS[@]}"; do
  run_log="$RUN_DIR/${cfg}.log"
  awk -v cfg="$cfg" '
    /^Benchmark:/ { wl=$2 }
    /^Cycles:/ { cyc=$2 }
    /^Instructions:/ { ins=$2 }
    /^Checksum:/ { chk=$2 }
    /^L2 hits:/ { hits=$3 }
    /^L2 misses:/ {
      misses=$3
      ipc = (cyc > 0) ? sprintf("%.4f", ins / cyc) : "0"
      cpi = (ins > 0) ? sprintf("%.4f", cyc / ins) : "0"
      mpki = (ins > 0) ? sprintf("%.4f", (misses * 1000.0) / ins) : "0"
      printf "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n", cfg, wl, cyc, ins, ipc, cpi, hits, misses, mpki, chk
    }
  ' "$run_log" >> "$SUMMARY_CSV"
done

{
  echo "================================================================================================================"
  echo "ECE 462/562: 256 KB 4-WAY L2 SWEEP SUMMARY (NUM_ITERATIONS=$ITERATIONS)"
  echo "================================================================================================================"
  printf "%-22s %-14s %10s %12s %8s %8s %10s %10s %10s\n" \
    "Config" "Workload" "Cycles" "Instructions" "IPC" "CPI" "L2_Hits" "L2_Misses" "L2_MPKI"
  echo "----------------------------------------------------------------------------------------------------------------"
  tail -n +2 "$SUMMARY_CSV" | awk -F',' '{
    printf "%-22s %-14s %10s %12s %8s %8s %10s %10s %10s\n", $1, $2, $3, $4, $5, $6, $7, $8, $9
  }'
  echo "================================================================================================================"
} | tee "$SUMMARY_TXT"

echo "Saved CSV: $SUMMARY_CSV"
echo "Saved Summary: $SUMMARY_TXT"
