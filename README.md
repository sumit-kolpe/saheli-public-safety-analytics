# Saheli – Public Safety Data Analytics

[Explore Saheli ↗](https://sumit-kolpe.github.io/saheli-website/) · [Study design](STUDY.md) · [Weekly results](evidence/backtest.csv) · [Benchmark](evidence/benchmark.json)

I started Saheli with a question about women’s safety. When reaching a phone is difficult, how could someone ask for help? That led me to a second question for teams planning support. **How accurately can I forecast weekly reporting volume, and can I trust the counts behind the forecast?**

My published Indian patent application **202621056643** describes Saheli’s core distress detection and emergency response concept. I keep that implementation private. Here I share my analytics work, its tests and the evidence behind my conclusions. The two studies use historical public records and a separate synthetic workload. Neither contains Saheli user data.

![The pooled Poisson model had lower mean absolute error than the 13-week average in 21 of 26 weeks](evidence/chart.svg)

## What I found

| Question | My result | How to verify |
| --- | --- | --- |
| Can I beat a rolling average? | **5.15% lower MAE** on 2,002 held-out area-weeks. The seasonal Poisson model scored 2.629 reports per area-week against 2.772 for the best validation baseline. | [Seven candidates and three temporal folds](evidence/metrics.json) |
| Where did my model struggle? | The 90% intervals covered **88.51%** of observations and only **85.34%** in high-volume areas. I would evaluate it alongside the existing baseline before using it for planning. | [Volume slices and limitations](STUDY.md#where-i-would-stop) |
| Can I account for every event? | I reconciled **11,051,000 synthetic rows** into 11 million valid checkpoints, 50,000 duplicates and 1,000 invalid records. | [Batch processing and checks](saheli/workload.py) |
| Was precomputation worthwhile? | Median query time fell from **795.9 ms to 17.9 ms** for the same 132 grouped results on my local benchmark. Building the summary costs extra time and storage. | [All 14 measured queries](evidence/benchmark.json) |

I measured errors in counts of reports flagged domestic in a Chicago extract. I cannot infer a person’s risk, gender, or the effect of Saheli on safety from these numbers.

## Reproduce my analysis

I used Python 3.12. From the repository root, activate a clean virtual environment and run the following commands. The historical replay uses the included weekly aggregates. No API keys or cloud services are needed.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m saheli replay
python -m saheli benchmark --jobs 10000
```

For the full engineering benchmark, run `python -m saheli benchmark`. For an end-to-end ingestion check with synthetic CSV input, run `python -m saheli fixture`. To analyze a compatible local Chicago export, run `python -m saheli ingest path/to/export.csv`. I keep all local outputs under `work/`, outside version control. The command-specific directories separate fixtures, replays and new data.

## How I would review this project

- **Data engineering** — Follow [input validation](saheli/public.py), [calendar completion](sql/public_mart.sql) and [partition recovery](saheli/workload.py). Try corrupting a local batch, then rerun the benchmark.
- **Data science** — Inspect [feature cutoffs, selection and calibration](saheli/forecast.py). I saved the selection before scoring the final 26 weeks and tested the effect of changing future labels.
- **Analytics** — Start with [the interactive chart](https://sumit-kolpe.github.io/saheli-website/#study). Compare the week of December 16 with February 24 to see when my choice helped and when it hurt.
- **Project decisions** — Read [the study notes](STUDY.md) for my scope, acceptance checks, trade-offs and next experiment.

**Source** · [City of Chicago, Crimes – 2001 to Present](https://data.cityofchicago.org/Public-Safety/Crimes-2001-to-Present/ijzp-q8t2). I derived the weekly data from a filtered historical extract. Reports are subject to revision. I share no incident-level records, address fields, coordinates or area lookup table.

[Sumit Kolpe](https://www.linkedin.com/in/sumitkolpe1008/) · [Saheli website](https://sumit-kolpe.github.io/saheli-website/)
