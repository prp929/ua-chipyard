================================================================================
ECE 462/562 PROJECT: ADAPTIVE L2 CACHE INSERTION POLICIES (LRU vs. BIP vs. DIP)
================================================================================

1. OVERVIEW
--------------------------------------------------------------------------------
Implements and evaluates Bimodal Insertion Policy (BIP) and Dynamic Insertion
Policy (DIP) with Set Dueling in Chipyard's TileLink Inclusive L2 Cache
(256 KiB, 4-way set-associative, 1,024 sets, 64 B lines, 1 bank):

  - 1 x TrueLRU: L2SweepLRU256
  - 3 x BIP (throttles 1/16, 1/32, 1/64):
      L2SweepBIP256T16, L2SweepBIP256T32, L2SweepBIP256T64
  - 9 x DIP (throttles 1/16, 1/32, 1/64 x leader sets 16, 32, 64):
      L2SweepDIP256T16S16, L2SweepDIP256T16S32, L2SweepDIP256T16S64,
      L2SweepDIP256T32S16, L2SweepDIP256T32S32, L2SweepDIP256T32S64,
      L2SweepDIP256T64S16, L2SweepDIP256T64S32, L2SweepDIP256T64S64

Hardware L2 hit/miss counters (0x2010040 / 0x2010048) are included via
patches/inclusive-cache-counters.patch so every run reports exact:
  Cycles, Instructions, IPC, CPI, L2 Hits, L2 Misses, and L2 MPKI.


2. BENCHMARK WORKLOADS (benchmarks/cache_suite.c)
--------------------------------------------------------------------------------
  1. THRASH_5WAY   (320 KiB, 5 lines/set)  -> capacity thrashing (mcf/art proxy)
  2. FIT_4WAY      (256 KiB, 4 lines/set)  -> LRU-friendly control (swim proxy)
  3. STREAM_512KB  (512 KiB, 64B strided)  -> sequential streaming scan

Selectable iteration counts at runtime via ./run_256kb_sweep.sh [1 | 10 | 20].


3. HOW TO RUN (PURE BASH, LIVE STREAMING LOGS)
--------------------------------------------------------------------------------
From Windows PowerShell on the host:
  docker exec -it chipyard-dev bash

Inside the container:
  cd /workspace/chipyard/student-work/dip-implementation

  # Run all 13 configs at 20 iterations (default):
  ./run_256kb_sweep.sh 20

  # Or run at 10 iterations (faster) or 1 iteration (smoke test):
  ./run_256kb_sweep.sh 10
  ./run_256kb_sweep.sh 1

Or in one command from PowerShell:
  docker exec -it chipyard-dev bash -c "cd /workspace/chipyard/student-work/dip-implementation && ./run_256kb_sweep.sh 20"

Output locations (persisted on host under student-work/dip-implementation/):
  - results/sweep-256kb-it<N>/summary.csv       (full CSV with MPKI & CPI)
  - results/sweep-256kb-it<N>/summary.txt       (aligned summary table)
  - results/sweep-256kb-it<N>/runs/<CONFIG>.log (per-config simulation log)
  - results/sweep-256kb-it<N>/build/<CONFIG>.log


4. DIRECTORY LAYOUT
--------------------------------------------------------------------------------
  student-work/dip-implementation/
  ├── L2SweepConfigs.scala                  (13 x 256 KiB LRU/BIP/DIP configs)
  ├── setup_sweep.sh                        (applies RTL patches & symlinks)
  ├── run_256kb_sweep.sh                    (pure Bash builder, runner & parser)
  ├── benchmarks/
  │   └── cache_suite.c                     (THRASH_5WAY, FIT_4WAY, STREAM_512KB)
  ├── patches/
  │   ├── inclusive-cache-combined.patch    (TrueLRU + BIP + DIP RTL logic)
  │   └── inclusive-cache-counters.patch    (L2 hit/miss MMIO counters)
  └── results/                              (logs, summary.csv, summary.txt)
================================================================================
