#!/usr/bin/env python3
"""Build and run the L2 policy matrix inside the course container."""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CHIPYARD_ROOT", "/workspace/chipyard"))
SIM = ROOT / "sims" / "verilator"
BIN = ROOT / "l2-sweep-binaries"
RISCV_BENCH = ROOT / ".conda-env/riscv-tools/riscv64-unknown-elf/share/riscv-tests/benchmarks"
SIZES = (256,)
THROTTLES = (16, 32, 64)
LEADERS = (16, 32, 64)
STANDARD = ("mm", "qsort", "vvadd", "spmv", "dhrystone")
BENCHMARKS = STANDARD + ("thrash", "cache_suite", "thrash_new", "isp_bench")
WORKLOADS = ("THRASH_5WAY", "FIT_4WAY", "STREAM_512KB")
PHASES = ("gain", "vfilter", "downscale", "bgmodel", "detect")


def configurations():
    result = []
    for size in SIZES:
        result.append(dict(name=f"L2SweepLRU{size}", size_kib=size,
                           policy="lru", throttle=None, leaders=None))
        for throttle in THROTTLES:
            result.append(dict(name=f"L2SweepBIP{size}T{throttle}", size_kib=size,
                               policy="bip", throttle=throttle, leaders=None))
            for leaders in LEADERS:
                result.append(dict(name=f"L2SweepDIP{size}T{throttle}S{leaders}",
                                   size_kib=size, policy="dip", throttle=throttle,
                                   leaders=leaders))
    return result


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command(args, log, cwd=None):
    print("+", " ".join(map(str, args)), flush=True)
    with log.open("w", encoding="utf-8") as output:
        result = subprocess.run([str(x) for x in args], cwd=cwd,
                                stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"Command exited {result.returncode}; see {log}")


def prepare(output, selected=BENCHMARKS, thrash_new_iterations=None):
    BIN.mkdir(parents=True, exist_ok=True)
    build_logs = output / "build"
    build_logs.mkdir(parents=True, exist_ok=True)
    common = ROOT / "toolchains/riscv-tools/riscv-tests/benchmarks/common"
    env = ROOT / "toolchains/riscv-tools/riscv-tests/env"
    compiler = "riscv64-unknown-elf-gcc"
    if "thrash" in selected:
        command([compiler, "-DPREALLOCATE=1", "-mcmodel=medany", "-static", "-std=gnu99",
                 "-O2", "-ffast-math", "-fno-common", "-fno-builtin-printf",
                 "-fno-tree-loop-distribute-patterns", "-march=rv64gc", "-mabi=lp64d",
                 f"-I{env}", f"-I{common}", "-nostdlib", "-nostartfiles",
                 "-T", common / "test.ld", "-o", BIN / "thrash.riscv",
                 PROJECT / "benchmarks/thrash.c", common / "syscalls.c",
                 common / "crt.S", "-lgcc"], build_logs / "benchmark-thrash.log")
    for name in ("cache_suite", "thrash_new"):
        if name in selected:
            args = [compiler, "-O2", "-static", "-mcmodel=medany", "-specs=htif_nano.specs",
                    "-T", "htif.ld", "-o", BIN / f"{name}.riscv",
                    PROJECT / "benchmarks" / f"{name}.c"]
            if name == "thrash_new" and thrash_new_iterations is not None:
                args.insert(1, f"-DTHRASH_NEW_NUM_ITERATIONS={thrash_new_iterations}")
            command(args, build_logs / f"benchmark-{name}.log")
    if "isp_bench" in selected:
        command(["make", "-C", "/workspace/course/benchmarks", f"OUTDIR={BIN}",
                 BIN / "isp_bench.riscv"], build_logs / "benchmark-isp.log")
    benchmarks = {name: (RISCV_BENCH if name in STANDARD else BIN) / f"{name}.riscv"
                  for name in selected}
    for name, path in benchmarks.items():
        if not path.is_file():
            raise RuntimeError(f"Missing benchmark {name}: {path}")
    return benchmarks


def parse_result(benchmark, content):
    if "Verilog $finish" not in content or re.search(r"\*\*\* FAILED \*\*\*", content):
        raise ValueError("Missing simulator completion or reported benchmark failure")
    if benchmark in ("cache_suite", "thrash_new"):
        if "BENCHMARK COMPLETE" not in content:
            raise ValueError("Missing benchmark completion marker")
        parsed = []
        blocks = re.finditer(
            r"Benchmark:\s*(\S+)\s*=+\s*(.*?)(?=\n\s*Benchmark:|\n\s*FINAL CHECKSUM:|$)",
            content, re.S)
        for block in blocks:
            section = block.group(2)
            cycles = re.search(r"Cycles:\s*(\d+)", section)
            instructions = re.search(r"Instructions:\s*(\d+)", section)
            checksum = re.search(r"Checksum:\s*(\d+)", section)
            l2_hits = re.search(r"L2 hits:\s*(\d+)", section)
            l2_misses = re.search(r"L2 misses:\s*(\d+)", section)
            if not cycles or not instructions or not checksum:
                raise ValueError(f"Missing required metrics for benchmark block {block.group(1)}")
            parsed.append(dict(
                workload=f"{benchmark}:{block.group(1)}",
                cycles=int(cycles.group(1)),
                instructions=int(instructions.group(1)),
                checksum=checksum.group(1),
                l2_hits=int(l2_hits.group(1)) if l2_hits else None,
                l2_misses=int(l2_misses.group(1)) if l2_misses else None))
        if len(parsed) != 3 or {row["workload"].split(":", 1)[1] for row in parsed} != set(WORKLOADS):
            raise ValueError("Missing or duplicate cache workload measurements")
        return parsed
    if benchmark == "isp_bench":
        checksum = re.search(r"^CHECKSUM,(\d+)\s*$", content, re.M)
        rows = re.findall(r"^(gain|vfilter|downscale|bgmodel|detect)\s+(\d+)\s+(\d+)",
                          content, re.M)
        if not checksum or len(rows) != len(PHASES) or {r[0] for r in rows} != set(PHASES):
            raise ValueError("Missing ISP checksum or phase measurements")
        return [dict(workload=f"isp_bench:{name}", cycles=int(cycles),
                     instructions=int(inst), checksum=checksum.group(1))
                for name, cycles, inst in rows]
    cycles = (re.search(r"mcycle\s*=\s*(\d+)", content)
              or re.search(r"C0:\s*(\d+)\s+cycles", content))
    instructions = (re.search(r"minstret\s*=\s*(\d+)", content)
                    or re.search(r"C0:\s*(\d+)\s+instructions", content))
    if not cycles or not instructions:
        raise ValueError("Missing cycle or instruction count")
    return [dict(workload=benchmark, cycles=int(cycles.group(1)),
                 instructions=int(instructions.group(1)), checksum=None,
                 l2_hits=None, l2_misses=None)]


def validate_geometry(config, dts):
    controllers = re.findall(r"cache-controller@[^{]+\s*\{([^}]+)\};", dts)
    l2 = [node for node in controllers if re.search(r"cache-level\s*=\s*<2>;", node)]
    if len(l2) != 1:
        raise ValueError(f"{config['name']}: expected exactly one L2 controller")
    expected = {"cache-block-size": 64, "cache-sets": config["size_kib"] * 1024 // (4 * 64),
                "cache-size": config["size_kib"] * 1024}
    for field, value in expected.items():
        match = re.search(rf"\b{field}\s*=\s*<(\d+)>;", l2[0])
        if not match or int(match.group(1)) != value:
            raise ValueError(f"{config['name']}: expected {field}={value} in generated device tree")


def identity(benchmarks):
    files = [PROJECT / "patches/inclusive-cache-combined.patch",
             PROJECT / "L2SweepConfigs.scala", PROJECT / "sweep.py",
             ROOT / "generators/rocket-chip-inclusive-cache/design/craft/inclusivecache/src/Configs.scala",
             ROOT / "generators/rocket-chip-inclusive-cache/design/craft/inclusivecache/src/Directory.scala",
             ROOT / "generators/rocket-chip-inclusive-cache/design/craft/inclusivecache/src/Parameters.scala"]
    versions = {}
    for name, cwd in (("chipyard", ROOT), ("inclusive_cache", ROOT / "generators/rocket-chip-inclusive-cache")):
        versions[name] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=cwd, text=True).strip()
    versions["compiler"] = subprocess.check_output(
        ["riscv64-unknown-elf-gcc", "--version"], text=True).splitlines()[0]
    return dict(versions=versions, inputs={str(p): sha256(p) for p in files},
                benchmarks={name: sha256(path) for name, path in benchmarks.items()})


def valid_record(record, log, benchmark):
    if not record.is_file() or not log.is_file():
        return None
    try:
        data = json.loads(record.read_text())
        if data.get("status") != "ok" or data.get("log_sha256") != sha256(log):
            return None
        measurements = parse_result(benchmark, log.read_text(encoding="utf-8", errors="replace"))
        return data if measurements == data.get("measurements") else None
    except (ValueError, KeyError):
        return None


def write_summary(output, configs, benchmarks):
    rows = []
    missing = []
    for config in configs:
        for benchmark in benchmarks:
            record = output / "runs" / config["name"] / f"{benchmark}.json"
            log = record.with_suffix(".log")
            data = valid_record(record, log, benchmark)
            if data is None:
                missing.append(f"{config['name']}/{benchmark}")
                continue
            for measurement in data["measurements"]:
                rows.append({**config, "benchmark": benchmark, **measurement})
    references = {(row["size_kib"], row["policy"], row["throttle"], row["workload"]): row
                  for row in rows if row["policy"] != "dip"}
    columns = ["name", "size_kib", "policy", "throttle", "leaders", "benchmark",
               "workload", "cycles", "instructions", "checksum", "l2_hits", "l2_misses", "ipc",
               "lru_cycles", "bip_cycles", "speedup_vs_lru", "speedup_vs_bip"]
    for row in rows:
        row["ipc"] = row["instructions"] / row["cycles"] if row["cycles"] else ""
        lru = references.get((row["size_kib"], "lru", None, row["workload"]))
        bip = references.get((row["size_kib"], "bip", row["throttle"], row["workload"]))
        for label, ref in (("lru", lru), ("bip", bip)):
            row[f"{label}_cycles"] = ref["cycles"] if ref else ""
            row[f"speedup_vs_{label}"] = ref["cycles"] / row["cycles"] if ref and row["cycles"] else ""
    with (output / "summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    problems = []
    for workload in sorted({r["workload"] for r in rows}):
        group = [r for r in rows if r["workload"] == workload]
        checksums = {r["checksum"] for r in group if r["checksum"] is not None}
        instructions = {r["instructions"] for r in group}
        if len(checksums) > 1:
            problems.append(f"{workload}: inconsistent checksums {sorted(checksums)}")
        if len(instructions) > 1:
            problems.append(f"{workload}: inconsistent instruction counts {sorted(instructions)}")
    (output / "status.json").write_text(json.dumps(
        {"expected_runs": len(configs) * len(benchmarks), "completed_runs": len(configs) * len(benchmarks) - len(missing),
         "missing_or_failed": missing, "consistency_warnings": problems}, indent=2) + "\n")
    return missing, problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="Persistent output directory; reuse to resume an identical sweep")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--config", action="append", help="Run only the named configuration (repeatable)")
    parser.add_argument("--benchmark", action="append", choices=BENCHMARKS,
                        help="Run only the named benchmark (repeatable; default: all)")
    parser.add_argument("--thrash-new-iterations", type=int,
                        help="Override thrash_new iteration count at compile time (e.g. 10)")
    parser.add_argument("--prepare-only", action="store_true", help="Compile and verify benchmarks only")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.thrash_new_iterations is not None and args.thrash_new_iterations < 1:
        parser.error("--thrash-new-iterations must be positive")
    configs = configurations()
    known = {c["name"] for c in configs}
    if args.config:
        if set(args.config) - known:
            parser.error("Unknown configuration: " + ", ".join(sorted(set(args.config) - known)))
        configs = [c for c in configs if c["name"] in args.config]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output).free < 100 * 1024 * 1024:
        raise RuntimeError(f"Less than 100 MiB free in {output}")
    selected = tuple(name for name in BENCHMARKS if not args.benchmark or name in args.benchmark)
    benchmarks = prepare(output, selected, args.thrash_new_iterations)
    metadata = identity(benchmarks)
    manifest = output / "manifest.json"
    if manifest.exists():
        if json.loads(manifest.read_text()) != metadata:
            raise RuntimeError("Sweep inputs changed; use a new output directory")
    else:
        manifest.write_text(json.dumps(metadata, indent=2) + "\n")
    if args.prepare_only:
        print(f"Prepared {len(benchmarks)} benchmarks; manifest: {manifest}")
        return 0
    failed = False
    try:
        for cfg in configs:
            name = cfg["name"]
            run_dir = output / "runs" / name
            if all(valid_record(run_dir / f"{benchmark}.json", run_dir / f"{benchmark}.log", benchmark)
                   for benchmark in benchmarks):
                print(f"Skipping verified configuration {name}", flush=True)
                continue
            command(["make", f"CONFIG={name}", f"-j{args.jobs}"],
                    output / "build" / f"{name}.log", SIM)
            simulator = SIM / f"simulator-chipyard.harness-{name}"
            if not simulator.is_file():
                raise RuntimeError(f"Build succeeded but {simulator} is missing")
            generated_name = f"chipyard.harness.TestHarness.{name}"
            dts = SIM / "generated-src" / generated_name / f"{generated_name}.dts"
            try:
                validate_geometry(cfg, dts.read_text())
            except ValueError as error:
                raise RuntimeError(str(error)) from error
            run_dir.mkdir(parents=True, exist_ok=True)
            for benchmark, binary in benchmarks.items():
                log = run_dir / f"{benchmark}.log"
                record = run_dir / f"{benchmark}.json"
                if valid_record(record, log, benchmark):
                    print(f"Skipping verified {name}/{benchmark}", flush=True)
                    continue
                record.unlink(missing_ok=True)
                try:
                    command([simulator, binary], log, SIM)
                    measurements = parse_result(benchmark, log.read_text(encoding="utf-8", errors="replace"))
                    result = dict(status="ok", log_sha256=sha256(log), measurements=measurements)
                except (RuntimeError, ValueError) as error:
                    print(f"ERROR {name}/{benchmark}: {error}", file=sys.stderr, flush=True)
                    result = dict(status="failed", error=str(error))
                    failed = True
                record.write_text(json.dumps(result, indent=2) + "\n")
    finally:
        missing, problems = write_summary(output, configs, benchmarks)
        print(f"Summary: {len(configs) * len(benchmarks) - len(missing)}/"
              f"{len(configs) * len(benchmarks)} runs completed; {len(problems)} consistency warnings.",
              flush=True)
    return 1 if failed or missing or problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
