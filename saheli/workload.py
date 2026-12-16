"""Bounded batch processing and a paired query benchmark on synthetic records."""
import platform
import statistics
import time

from .core import check, db, digest, duckdb, export, query, quote, read, row, write, SQL

BATCH = 50_000


def build_shard(c, path, lo, hi):
    path.mkdir(parents=True, exist_ok=True)
    marker = path / "manifest.json"
    fact = path / "events.parquet"
    mart = path / "daily.parquet"
    version = [lo, hi, duckdb.__version__, digest(__file__), digest(SQL / "workload.sql"),
               digest(SQL / "daily.sql")]
    if marker.exists() and fact.exists() and mart.exists():
        saved = read(marker)
        if saved["version"] == version and saved["checksums"] == [digest(fact), digest(mart)]:
            return saved["counts"]

    c.execute("DROP TABLE IF EXISTS staged")
    c.execute(query("workload", lo=lo, hi=hi))
    counts = row(c, """SELECT count(*) AS raw,
        countif(disposition = 'invalid') AS invalid,
        countif(disposition = 'duplicate') AS duplicates,
        countif(disposition = 'valid') AS accepted FROM staged""")
    check(counts["raw"] == counts["accepted"] + counts["invalid"] + counts["duplicates"],
          "Input reconciliation failed")
    check(counts["accepted"] == (hi - lo) * 11, "Unexpected checkpoint count")
    export(c, "SELECT * EXCLUDE(disposition) FROM staged WHERE disposition='valid'", fact)
    export(c, query("daily", source=f"read_parquet({quote(fact)})"), mart)
    write(marker, dict(version=version, checksums=[digest(fact), digest(mart)], counts=counts))
    return counts


def benchmark(work, jobs):
    check(jobs > 0, "jobs must be positive")
    work = work / str(jobs)
    totals = dict(raw=0, invalid=0, duplicates=0, accepted=0)
    with db() as c:
        for lo in range(1, jobs + 1, BATCH):
            counts = build_shard(c, work / f"part-{lo:09}", lo, min(lo + BATCH, jobs + 1))
            for key in totals:
                totals[key] += counts[key]
        events = quote(work / "part-*" / "events.parquet")
        daily = quote(work / "part-*" / "daily.parquet")
        queries = {
            "scan": query("daily", source=f"read_parquet({events})") + " ORDER BY 1, 2",
            "mart": f"""SELECT day, checkpoint, sum(events), sum(late)
                        FROM read_parquet({daily}) GROUP BY 1, 2 ORDER BY 1, 2""",
        }
        expected = c.execute(queries["scan"]).fetchall()
        check(sum(r[2] for r in expected) == totals["accepted"], "Row count drift")
        check(expected == c.execute(queries["mart"]).fetchall(), "Daily counts differ")
        timings = {k: [] for k in queries}
        for trial in range(7):
            for key in (list(queries) if trial % 2 == 0 else list(reversed(queries))):
                start = time.perf_counter()
                rows = c.execute(queries[key]).fetchall()
                elapsed = time.perf_counter() - start
                check(rows == expected, "Results changed during benchmark")
                timings[key].append(round(elapsed * 1000, 4))
    medians = {k: statistics.median(v) for k, v in timings.items()}
    result = dict(jobs=jobs, counts=totals, groups=len(expected), late=sum(r[3] for r in expected),
                  timings_ms=timings, medians_ms=medians, ratio=medians["scan"] / medians["mart"],
                  duckdb=duckdb.__version__, platform=platform.system(), threads=3)
    write(work / "benchmark.json", result)
    return result
