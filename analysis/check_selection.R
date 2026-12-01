source("analysis/common.R")
root <- project_root()
use_project_library(root)
if (!requireNamespace("knitr", quietly = TRUE)) stop("Install R dependencies before running the selection check.")
report <- file.path(root, "analysis", "dpi_analysis.Rmd")
chunks <- read_r_chunks(report)
validation_dir <- tempfile("dpi-selection-")
dir.create(validation_dir)
Sys.setenv(DPI_EXTENDED23_OUTPUT_DIR = file.path(validation_dir, "tables"),
           DPI_EXTENDED23_REPORT_FIGURE_DIR = file.path(validation_dir, "figures"))
env <- new.env(parent = globalenv())
for (name in c("settings", "variables", "helpers", "load-and-aggregate", "sample-descriptives", "indicator-screening")) {
  if (name == "load-and-aggregate") env$display_table <- function(...) invisible(NULL)
  eval(parse(text = chunks[[name]]), envir = env)
}
reference <- read.csv(file.path(root, "results",
                                "pls_sem_indicator_map.csv"))
stopifnot(nrow(env$raw) == 3253L, nrow(env$analysis_matches) == 544L,
          length(env$dpi_inputs) == 23L, length(env$selected_for_pls) == 14L,
          setequal(env$selected_for_pls, reference$original_variable))
expected <- read.csv(file.path(root, "results",
                               "pls_sem_pca_eigenvalues.csv"))
stopifnot(isTRUE(all.equal(env$initial_pca$eigenvalues, expected$eigenvalue, tolerance = 1e-10)))
message("Reproduced 3,253 player rows, 544 team-matches, 23 candidates, and the saved 14-indicator PCA selection.")
