# Why I chose a simpler forecast

## 1 · Define the decision

I wanted to know whether a team could anticipate changes in weekly reporting volume. I chose mean absolute error (MAE) because a difference of one means one report per area-week on average. Each area-week has equal weight. I kept historical forecasting separate from a synthetic workload test, so an engineering result could never be read as evidence of an emergency response outcome.

## 2 · Establish what I can count

I used the [Chicago public reports dataset](https://data.cityofchicago.org/Public-Safety/Crimes-2001-to-Present/ijzp-q8t2) through a fixed filtered extract. I recorded its [SHA-256 and counts](evidence/snapshot.json). I do not have a verified history of every upstream filtering decision. A current export can differ. For reproducibility I included the exact 170-week input to the models as [compressed CSV](evidence/weekly.csv.gz).

I read `ID`, `Date`, `Updated On`, `Community Area` and `Domestic`. The SQL expects timestamps like `01/31/2024 10:15:00 PM`, prioritizes the latest revision of each ID and accounts for rejections separately. I rejected three invalid area codes out of 834,978 rows. More than 0.5% rejected fails ingestion.

I skipped the initial partial week, allowed three weeks at the end for revisions and checked every retained date for citywide data. I filled missing area-week counts with zero only after that check. This still cannot rule out an outage within one area. From January 3, 2022 through April 6, 2025, I counted 817,304 reports including 150,131 flagged domestic.

| Weekly field | Definition |
| --- | --- |
| week_start, area | Monday in local time and a consistent permuted key for one of 77 areas in the replay |
| reports, target | All reports and the subset marked domestic |
| weekend, night | Target reports on Saturday or Sunday and those before 06:00 or from 20:00 onward. These groups can overlap. |

The permutation removes geographic labels from the replay. It is not a privacy guarantee. I use the aggregates only to evaluate reporting volume.

## 3 · Select before scoring

I compared four baselines, a pooled Poisson regression and two Poisson XGBoost models. For each forecast week t, the newest feature observation is t−4. I recalculated features as time advanced and held model parameters fixed within each evaluation block. The 26-week result represents rolling forecasts, not a single forecast made 26 weeks ahead.

I used three expanding-window validation folds of eight weeks each, separated training from scoring by three weeks and chose the lowest validation MAE. The [selection record](evidence/metrics.json) includes fold dates and all features. The pooled model adjusts a 60/40 blend of 26- and 52-week means using seasonal sine and cosine terms and recent relative volume. I regularized the coefficients and used the blend as an offset. I also checked that tree SHAP contributions summed to the raw prediction margin for the plain boosted model.

| Candidate | Validation MAE | Holdout MAE |
| --- | ---: | ---: |
| Same week last year | 3.673 | 3.658 |
| Four-week mean | 2.927 | 2.924 |
| Thirteen-week mean | 2.791 | 2.772 |
| Twenty-six-week mean | 2.812 | 2.858 |
| **Pooled Poisson** | **2.687** | **2.629** |
| XGBoost | 2.823 | 2.726 |
| XGBoost with offset | 2.729 | 2.660 |

I trained through the week of May 27, 2024, calibrated intervals on 924 observations over 12 weeks, then scored October 7, 2024 through the week of March 31, 2025. The improvement is 100 × (1 − 2.629308 / 2.772151). I resampled paired weekly error differences in circular four-week blocks 3,000 times, keeping areas together. My 95% bootstrap interval for model minus baseline MAE was **−0.208 to −0.067**. That interval describes variation within this short backtest. It excludes uncertainty from model selection and changes in the reporting process.

## 4 · Stress-test the counts

I built a separate [synthetic workload](sql/workload.sql) with eleven generic checkpoints per job. I deliberately injected duplicates and invalid checkpoint numbers. Grouping each job into one partition makes a local deduplication key sufficient here. A real feed with cross-partition replays would need a persistent key index or reconciliation window.

I materialized daily event counts and counts arriving over 120 seconds late. This arbitrary threshold tests aggregation. My [query](sql/daily.sql) sums counts before any percentage is calculated. I compared sorted output from raw valid events and summaries, warmed both paths, then alternated execution order for seven timed pairs on DuckDB with three threads and a 550 MB engine memory limit. I measured query execution and result retrieval. Ingestion, materialization and network time are outside the timings. A local speed ratio is hardware and workload dependent.

I store checksums and publish each partition manifest after both Parquet files are written. Repeating the same single-writer run reuses intact partitions. I tested corruption recovery, missing dates, duplicate IDs, future-data isolation, input reconciliation, replay integrity and model reload. When strict parsing exposed mixed newline conventions on Windows, I corrected the test writer and kept strict input checks enabled.

## Where I would stop

A 90% interval built from scaled absolute calibration residuals covered 88.51% overall. Coverage dropped from 92.87% in low-volume observations to 85.34% in high-volume ones. I defined tiers using the trailing 26-week mean, with boundaries of 5 and 15. The model overestimated by 0.38 reports per area-week on average. I would test tier-specific calibration on a fresh period and compare coverage and interval width together.

More than 634,000 source rows have revision dates over 21 days after occurrence. The revision field cannot establish when each report first became visible. Even with my three-week gap, this is a retrospective study. I would collect dated snapshots and run a prospective comparison before recommending operational use. Reporting patterns can reflect access and institutional practices, and an unreported incident is invisible here. I would never use this study to rank people, label a route safe or automate dispatch.
