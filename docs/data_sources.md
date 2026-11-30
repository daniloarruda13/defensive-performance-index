# Data sources

The original performance measurements and match records are provided by FIFA.
This repository contains extracted research tables, cached exposure records,
the prepared analysis dataset, and derived analysis results. Source PDF reports
are downloaded directly from FIFA and are not bundled in the repository.

| Competition | Matches | Official report hubs |
|---|---:|---|
| FIFA U-17 World Cup 2025 | 104 | [Group stage](https://www.fifatrainingcentre.com/en/game/tournaments/fu17wc/2025/match-report-hub.php), [knockout stage](https://www.fifatrainingcentre.com/en/game/tournaments/fu17wc/2025/match-report-hub-part2.php) |
| FIFA World Cup Qatar 2022 | 64 | [Post-match reports](https://www.fifatrainingcentre.com/en/fwc2022/post-match-summaries/post-match-summary-reports.php) |
| FIFA World Cup 2026 | 104 | [Group stage](https://www.fifatrainingcentre.com/en/fifa-world-cup-2026/match-report-hub.php), [knockout stage](https://www.fifatrainingcentre.com/en/fifa-world-cup-2026/match-report-hub-knockout-stage.php) |

`data_extraction/downloader.py` defines the report directories and checks
tournament inventories. `fifa_match_minutes.py` retrieves the public FIFA
calendar and live-match endpoints, preserving source URLs in the cached tables.
These records identify teams, starters, playing positions, substitutions, and
nominal playing exposure. The PDF parser supplies performance metrics from
page 3 onward; `extract_dimensions.py` supplies team pressure and spatial data.

`data_extraction/fifa_minutes/` stores the match and player exposure snapshot.
Tournament extraction CSVs are combined by
`data_analysis/analyses/index_exploratory/build_three_source_index_dataset.py`.
The prepared input contains 3,253 eligible player-match rows. The R analysis
aggregates those observations into 544 team-match profiles.

Candidate and outcome definitions are listed in [variables.csv](variables.csv).
`data_manifest.csv` records SHA-256 checksums for the distributed data and
reference results. Regenerating a file may change its byte representation;
compare its contents as well as the checksums when auditing a rerun.

The MIT license covers the repository's original code. It does not relicense
FIFA source reports or imply ownership of FIFA-provided measurements.
