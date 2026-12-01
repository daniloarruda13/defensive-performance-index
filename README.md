# Defensive Performance Index

Data, code, and results for the manuscript's Defensive Performance Index (DPI).
The study includes 272 matches and 544 team-match observations from the FIFA
U-17 World Cup 2025 and the FIFA World Cups of 2022 and 2026. The analysis
evaluates 23 candidate variables and retains 14 indicators across six components.

## Contents

| Folder | Contents |
|---|---|
| [data](data) | Prepared analysis dataset (`players.csv`) and source extraction tables (`sources/`) |
| [extraction](extraction) | Downloaders, FIFA roster/exposure processing, PDF parsers, and dataset builder |
| [analysis](analysis) | R Markdown analysis, manuscript figure generator, setup, and reproducibility checks |
| [results](results) | [Completed analysis report](results/analysis_report.html), manuscript results, scoring constants, and [figures](results/figures) |
| [docs](docs) | [Methods](docs/methods.md), [variable definitions](docs/variables.csv), [data sources](docs/data_sources.md), and recorded software environment |

## Setup

Use Python 3.14, R 4.3.1, and Pandoc (also supplied with RStudio).
Run commands from the repository root:

```sh
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows or
`source .venv/bin/activate` on macOS/Linux, then install dependencies:

```sh
python -m pip install -r requirements.txt
Rscript analysis/install_r_dependencies.R
```

R package versions are recorded in `renv.lock` and restored to `.r-library/`.
The original R session is recorded in [docs/sessionInfo.txt](docs/sessionInfo.txt).
Restoring archived compiled packages may require Rtools on Windows or system
compilers on macOS/Linux.

## Reproduce the manuscript analysis

The prepared data are included; downloading FIFA reports is optional.

```sh
Rscript analysis/run_analysis.R
Rscript analysis/generate_figures.R
```

The analysis includes 5,000 successful match-cluster bootstrap resamples and
writes the completed report and manuscript results to `results/`. The second
command creates Figures 1–3 and Supplementary Figure S1 from the saved results,
without refitting models. Rerunning replaces the corresponding generated files.
Additional diagnostics are embedded in the self-contained HTML report.

For a preview without bootstrap inference, run
`Rscript analysis/run_analysis.R --no-bootstrap`; its outputs go to `preview/`.

## Rebuild the data

Combine the included source tables and apply player eligibility rules:

```sh
python extraction/run_pipeline.py --build
```

To download and extract all 272 FIFA reports before rebuilding:

```sh
python extraction/run_pipeline.py --download-reports --extract
```

The included FIFA roster/exposure snapshot is used by default. Add
`--refresh-api` to retrieve it again. FIFA may revise reports or endpoints;
the included tables preserve the snapshot used in this study. Source PDFs
are downloaded from FIFA and are not distributed here.

## Check reproducibility

```sh
python -m unittest discover -s analysis -v
Rscript analysis/check_analysis_syntax.R
Rscript analysis/check_selection.R
```

These checks verify the distributed files, sample, model settings, and
PCA-based selection without running the PLS bootstrap.

## Calculate DPI

Use the [scoring equations](results/pls_sem_dpi_reconstruction_equations.md),
[indicator standardization constants](results/pls_sem_indicator_scaling.csv),
[component standardization constants](results/pls_sem_component_score_scaling.csv),
and [0–10 scaling constants](results/pls_sem_dpi_score_scaling.csv).
Full-precision scoring weights are in
[pls_sem_dpi_formula_weights.csv](results/pls_sem_dpi_formula_weights.csv).
The path coefficients are structural estimates and are not the scoring weights.

Citation information is provided in [CITATION.cff](CITATION.cff).
