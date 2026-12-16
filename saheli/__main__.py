"""Run a historical replay, ingest a local export or stress-test a synthetic pipeline."""
import argparse
from pathlib import Path

from .core import ROOT, Run, check, db, digest, export, quote, read
from .public import ingest


def replay(work):
    source = ROOT / "evidence" / "weekly.csv.gz"
    check(digest(source) == read(source.parent / "snapshot.json")["weekly_sha256"],
          "The weekly snapshot has changed")
    with db() as conn:
        export(conn, f"SELECT * FROM read_csv({quote(source)}, header=true)", work / "weeks.parquet")
    return work


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ["replay", "fixture"]:
        commands.add_parser(name)
    commands.add_parser("ingest").add_argument("csv", type=Path)
    commands.add_parser("benchmark").add_argument("--jobs", type=int, default=1_000_000)
    args = parser.parse_args()
    run = Run(ROOT / "work" / args.command)
    if args.command == "benchmark":
        from .workload import benchmark
        with run.step("synthetic stream"):
            print(benchmark(run.path, args.jobs))
        return

    with run.step("validate weekly panel"):
        if args.command == "replay":
            folder = replay(run.path)
        else:
            if args.command == "fixture":
                from .fixture import generate
                args.csv = run.path / "synthetic.csv"
                generate(args.csv)
            info, folder = ingest(args.csv, run.path)
            print(info["accepted"], "rows accepted")
    from .forecast import run as evaluate, rescore
    with run.step("walk-forward evaluation"):
        result = evaluate(folder, run.path)
    with run.step("reload and verify"):
        rescore(folder, run.path)
        if args.command == "replay":
            ref = read(ROOT / "evidence" / "metrics.json")
            check(result["winner"] == ref["winner"], "Validation selection drift")
            for key in (result["winner"], result["reference"]):
                check(abs(result["test"][key]["mae"] - ref["test"][key]["mae"]) < 1e-5,
                      "MAE drift for " + key)
    print(args.command, result["winner"], result["test"][result["winner"]])


if __name__ == "__main__":
    main()
