import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sweep


class SweepTests(unittest.TestCase):
    def test_prepare_selected_benchmark_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            binaries = output / "binaries"

            def compile_benchmark(args, log, cwd=None):
                (binaries / "thrash_new.riscv").touch()

            with patch.object(sweep, "BIN", binaries), \
                    patch.object(sweep, "command", side_effect=compile_benchmark) as command:
                benchmarks = sweep.prepare(output, ("thrash_new",))
            self.assertEqual(benchmarks, {"thrash_new": binaries / "thrash_new.riscv"})
            self.assertEqual(command.call_count, 1)
            self.assertIn(sweep.PROJECT / "benchmarks/thrash_new.c", command.call_args.args[0])

    def test_prepare_passes_thrash_new_iteration_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            binaries = output / "binaries"

            def compile_benchmark(args, log, cwd=None):
                (binaries / "thrash_new.riscv").touch()

            with patch.object(sweep, "BIN", binaries), \
                    patch.object(sweep, "command", side_effect=compile_benchmark) as command:
                sweep.prepare(output, ("thrash_new",), 10)
            self.assertIn("-DTHRASH_NEW_NUM_ITERATIONS=10", command.call_args.args[0])

    def test_benchmark_selection_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            configs = sweep.configurations()
            sample = (sweep.PROJECT / "results/cache_suite_EceProjectDIPConfig.log").read_text()

            def create_record(cfg):
                run = output / "runs" / cfg["name"]
                run.mkdir(parents=True)
                log = run / "thrash_new.log"
                log.write_text(sample, encoding="utf-8")
                (run / "thrash_new.json").write_text(json.dumps({
                    "status": "ok", "log_sha256": sweep.sha256(log),
                    "measurements": sweep.parse_result("thrash_new", sample)}))

            for cfg in configs:
                create_record(cfg)
            args = ["sweep.py", "--output", str(output), "--benchmark", "thrash_new"]
            with patch("sys.argv", args), \
                    patch.object(sweep, "prepare", return_value={"thrash_new": Path("thrash_new")}) as prepare, \
                    patch.object(sweep, "identity", return_value={"benchmarks": {"thrash_new": "hash"}}), \
                    patch.object(sweep, "command") as command:
                self.assertEqual(sweep.main(), 0)
                self.assertEqual(sweep.main(), 0)
            prepare.assert_called_with(output, ("thrash_new",), None)
            command.assert_not_called()
            status = json.loads((output / "status.json").read_text())
            self.assertEqual(status["expected_runs"], 13)
            self.assertEqual(status["completed_runs"], 13)
            with (output / "summary.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 39)
            self.assertEqual({row["benchmark"] for row in rows}, {"thrash_new"})

    def test_matrix_has_matching_scala_configs(self):
        configs = sweep.configurations()
        self.assertEqual(len(configs), 13)
        scala = (sweep.PROJECT / "L2SweepConfigs.scala").read_text()
        for config in configs:
            throttle = config["throttle"] or 32
            leaders = config["leaders"] or 32
            declaration = (f'class {config["name"]} extends L2SweepConfig('
                           f'{config["size_kib"]}, "{config["policy"]}", {throttle}, {leaders})')
            self.assertIn(declaration, scala)
        self.assertEqual(sum(c["policy"] == "dip" for c in configs), 9)
        self.assertEqual(sum(c["policy"] == "bip" for c in configs), 3)
        self.assertEqual(sum(c["policy"] == "lru" for c in configs), 1)
        self.assertEqual(len(configs) * 9, 117)

    def test_leader_set_formula(self):
        for sets in (1024, 8192):
            for leaders in sweep.LEADERS:
                interval = sets // leaders
                lru, bip = [], []
                for index in range(sets):
                    slot = index & (interval - 1)
                    offset = (index >> (interval.bit_length() - 1)) & (interval - 1)
                    if slot == offset:
                        lru.append(index)
                    if slot == (offset ^ (interval - 1)):
                        bip.append(index)
                self.assertEqual(len(lru), leaders)
                self.assertEqual(len(bip), leaders)
                self.assertFalse(set(lru) & set(bip))
                if sets == 1024 and leaders == 32:
                    self.assertEqual(lru, [i * 32 + i for i in range(32)])
                    self.assertEqual(bip, [i * 32 + 31 - i for i in range(32)])

    def test_throttle_cadence(self):
        for throttle in sweep.THROTTLES:
            counter = 0
            promoted = []
            for index in range(throttle * 3):
                if counter == throttle - 1:
                    promoted.append(index + 1)
                counter = (counter + 1) & (throttle - 1)
            self.assertEqual(promoted, [throttle, 2 * throttle, 3 * throttle])

    def test_validate_geometry(self):
        config = sweep.configurations()[0]
        dts = ("cache-controller@2010000 { cache-block-size = <64>; cache-level = <2>; "
               "cache-sets = <1024>; cache-size = <262144>; };")
        sweep.validate_geometry(config, dts)
        with self.assertRaises(ValueError):
            sweep.validate_geometry(config, dts.replace("<1024>", "<8192>"))

    def test_parse_existing_logs(self):
        results = sweep.PROJECT / "results"
        for name in sweep.STANDARD:
            text = (results / f"{name}.riscv_EceProjectDIPConfig.log").read_text()
            self.assertEqual(len(sweep.parse_result(name, text)), 1)
        text = (results / "thrash_EceProjectDIPConfig.log").read_text()
        self.assertEqual(sweep.parse_result("thrash", text)[0]["cycles"], 295993)
        text = (results / "cache_suite_EceProjectDIPConfig.log").read_text()
        rows = sweep.parse_result("cache_suite", text)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["workload"], "cache_suite:THRASH_5WAY")
        self.assertEqual(rows[0]["checksum"], "1563854704640")
        self.assertIsNone(rows[0]["l2_hits"])
        self.assertIsNone(rows[0]["l2_misses"])
        new_rows = sweep.parse_result("thrash_new", text)
        self.assertTrue(new_rows[0]["workload"].startswith("thrash_new:"))

    def test_reject_incomplete_or_duplicate_results(self):
        text = (sweep.PROJECT / "results/cache_suite_EceProjectDIPConfig.log").read_text()
        with self.assertRaises(ValueError):
            sweep.parse_result("cache_suite", text.replace("BENCHMARK COMPLETE", ""))
        with self.assertRaises(ValueError):
            sweep.parse_result("cache_suite", text.replace("Verilog $finish", ""))
        with self.assertRaises(ValueError):
            sweep.parse_result("cache_suite", text.replace("FIT_4WAY", "THRASH_5WAY"))

    def test_parse_isp(self):
        text = "\n".join(f"{name} 100 50 0 0" for name in sweep.PHASES)
        rows = sweep.parse_result("isp_bench", text + "\nCHECKSUM,42\nVerilog $finish\n")
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r["checksum"] == "42" for r in rows))

    def test_parse_cache_metrics_with_l2_counters(self):
        text = """
Benchmark: THRASH_5WAY
====================================
Cycles:              100
Instructions:        50
Checksum:            1
L2 hits:             7
L2 misses:           3
Benchmark: FIT_4WAY
====================================
Cycles:              200
Instructions:        100
Checksum:            2
L2 hits:             8
L2 misses:           4
Benchmark: STREAM_512KB
====================================
Cycles:              300
Instructions:        150
Checksum:            3
L2 hits:             9
L2 misses:           5
FINAL CHECKSUM: 0
BENCHMARK COMPLETE
Verilog $finish
"""
        rows = sweep.parse_result("thrash_new", text)
        self.assertEqual([r["l2_hits"] for r in rows], [7, 8, 9])
        self.assertEqual([r["l2_misses"] for r in rows], [3, 4, 5])

    def test_summary_does_not_accept_modified_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            cfg = sweep.configurations()[0]
            run = output / "runs" / cfg["name"]
            run.mkdir(parents=True)
            log = run / "mm.log"
            log.write_text("changed")
            (run / "mm.json").write_text('{"status":"ok","log_sha256":"wrong"}')
            missing, warnings = sweep.write_summary(output, [cfg], {"mm": Path("mm")})
            self.assertEqual(missing, [cfg["name"] + "/mm"])
            self.assertFalse(warnings)

    def test_summary_computes_same_size_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            configs = [c for c in sweep.configurations()
                       if c["name"] in ("L2SweepLRU256", "L2SweepBIP256T32", "L2SweepDIP256T32S32")]
            sample = (sweep.PROJECT / "results/mm.riscv_EceProjectDIPConfig.log").read_text()
            for cfg in configs:
                run = output / "runs" / cfg["name"]
                run.mkdir(parents=True)
                log = run / "mm.log"
                log.write_text(sample)
                (run / "mm.json").write_text(json.dumps({
                    "status": "ok", "log_sha256": sweep.sha256(log),
                    "measurements": sweep.parse_result("mm", sample)}))
            missing, warnings = sweep.write_summary(output, configs, {"mm": Path("mm")})
            self.assertFalse(missing)
            self.assertFalse(warnings)
            with (output / "summary.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            dip = next(r for r in rows if r["policy"] == "dip")
            self.assertEqual(dip["speedup_vs_lru"], "1.0")
            self.assertEqual(dip["speedup_vs_bip"], "1.0")


if __name__ == "__main__":
    unittest.main()
