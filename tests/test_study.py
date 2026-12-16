import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from saheli.__main__ import replay
from saheli.core import ROOT, read
from saheli.fixture import generate
from saheli.forecast import block_delta, features, panel
from saheli.public import ingest
from saheli.workload import benchmark


class Study(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_embargo(self):
        dates, arrays = panel(replay(self.root) / "weeks.parquet")
        before = features(arrays, dates, 100)
        for values in arrays.values():
            values[97:] += 10_000
        self.assertTrue(before.equals(features(arrays, dates, 100)))
        self.assertEqual(before.shape, (77, 33))

    def test_circular_bootstrap(self):
        errors = np.ones(26 * 77)
        self.assertEqual(block_delta(errors, errors + 2), [-2, -2])

    def test_snapshot(self):
        dates, arrays = panel(replay(self.root) / "weeks.parquet")
        self.assertEqual(len(dates), 170)
        self.assertEqual(arrays["target"].sum(), 150131)
        self.assertEqual(arrays["reports"].sum(), 817304)

    def test_evidence(self):
        path = ROOT / "evidence"
        metrics = read(path / "metrics.json")
        with (path / "backtest.csv").open(newline="") as f:
            data = list(csv.DictReader(f))
        self.assertEqual(len(data), 26)
        for col, key in [("mae", "winner"), ("ref_mae", "reference")]:
            avg = np.mean([float(r[col]) for r in data])
            self.assertAlmostEqual(avg, metrics["test"][metrics[key]]["mae"])
        self.assertEqual(sum(float(r["mae"]) < float(r["ref_mae"]) for r in data), 21)

    def test_reject_malformed_schema(self):
        source = self.root / "bad.csv"
        source.write_text("Date,Date,ID")
        with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
            ingest(source, self.root)

    def test_missing_day(self):
        source = self.root / "fixture.csv"
        generate(source)
        lines = source.read_text().splitlines()
        source.write_text("\n".join(r for r in lines if "05/15/2022" not in r))
        with self.assertRaisesRegex(ValueError, "Calendar gap"):
            ingest(source, self.root)

    def test_dedup_and_rebuild(self):
        source = self.root / "fixture.csv"
        generate(source)
        with source.open("a", newline="") as f:
            f.write('0,01/01/2022 12:00:00 AM,01/01/2023 12:00:00 PM,1,true\n')
        result, folder = ingest(source, self.root)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["accepted"], 121801)
        (folder / "weeks.parquet").write_bytes(b"corruption")
        rebuilt, _ = ingest(source, self.root)
        self.assertEqual(rebuilt["flags"], result["flags"])
        self.assertGreater((folder / "weeks.parquet").stat().st_size, 100)

    def test_synthetic_replay(self):
        result = benchmark(self.root, 1001)
        self.assertEqual(result["counts"], dict(raw=11062, accepted=11011, duplicates=50, invalid=1))
        part = self.root / "1001" / "part-000000001" / "events.parquet"
        stamp = part.stat().st_mtime_ns
        self.assertEqual(benchmark(self.root, 1001)["late"], result["late"])
        self.assertEqual(part.stat().st_mtime_ns, stamp)


if __name__ == "__main__":
    unittest.main()
