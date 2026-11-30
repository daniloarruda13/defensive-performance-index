# Defensive Performance Index

Data and code for developing and evaluating a multidimensional Defensive
Performance Index (DPI) in elite football. The study covers 272 matches and
544 team-match observations from the FIFA U-17 World Cup 2025 and the FIFA
World Cups of 2022 and 2026.

The primary analysis starts with **23 candidates** and retains **14 indicators
across six components**. It uses correlation screening, PCA with varimax
rotation, a two-stage formative PLS model, and mixed-effects validation.

## Repository contents

| Folder | Contents |
|---|---|
| `data_extraction/` | FIFA report downloaders, PDF parsers, extracted tables, and cached match/player exposure data |
| `data_analysis/data/input/` | Prepared player-level analysis input |
| `data_analysis/analyses/index_exploratory/` | R Markdown analysis and completed HTML report |
| `data_analysis/outputs/index_exploratory/` | Saved scores, estimates, bootstrap inference, and diagnostic tables |
| `scripts/` | Setup, pipeline, analysis, and validation commands |
| `docs/` | Methods, variable definitions, and data sources |
| `environment/` | Recorded R and Python environments |
| `tests/` | Data and repository integrity checks |

## Setup

Use Python 3.14, R 4.3.1, and Pandoc. Pandoc is also included with RStudio.
The completed primary analysis records its R environment in
`environment/sessionInfo.txt`; `renv.lock` records those package versions.
Outside RStudio, Pandoc must be available on `PATH`. Restoring archived compiled
R packages may require Rtools on Windows or system compilers on macOS/Linux.

From the repository root:

```sh
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows or
`source .venv/bin/activate` on macOS/Linux, then run:

```sh
python -m pip install -r requirements.txt
Rscript scripts/install_r_dependencies.R
```

R packages are restored into the repository's `.r-library/` folder.

## Reproduce the primary analysis

The prepared data are included, so downloading reports is optional.

```sh
Rscript scripts/run_analysis.R
```

This runs the complete analysis, including **5,000 successful match-cluster
bootstrap resamples**. It writes the HTML report to
`data_analysis/analyses/index_exploratory/Index_Exploratory_Analysis_three_sources_pls_sem_extended_23.html`
and tables to
`data_analysis/outputs/index_exploratory/defensive_performance_index_three_sources_pls_sem_extended_23/`.
Rerunning an analysis replaces its generated results.

For a point-estimate preview without bootstrap inference:

```sh
Rscript scripts/run_analysis.R --no-bootstrap
```

Preview files are saved separately under `preview/` and do not replace the
completed bootstrap results.

## Rebuild the prepared data

To combine the included extraction tables and apply player eligibility rules:

```sh
python scripts/run_pipeline.py --build
```

To download the source PDFs, use the cached FIFA roster/exposure tables,
extract all reports, and rebuild the analysis input:

```sh
python scripts/run_pipeline.py --download-reports --extract
```

Add `--refresh-api` to retrieve match and player exposure data again, or
`--analyze` to run the primary R analysis after rebuilding. Download and API
steps require internet access. FIFA may revise its reports or endpoints;
the included data retain the snapshot used in the completed analysis.

## Validate the repository

```sh
python -m unittest discover -s tests -v
python scripts/verify_files.py
Rscript scripts/check_analysis_syntax.R
Rscript scripts/check_selection.R
```

The selection check recomputes eligibility, aggregation, redundancy screening,
and PCA from the prepared input and compares the retained indicators with the
saved primary results. It does not run PLS bootstrapping.

See [methods](docs/methods.md), [variable definitions](docs/variables.csv), and
[data sources](docs/data_sources.md) for the analysis conventions and provenance.
Citation information is provided in `CITATION.cff`.
