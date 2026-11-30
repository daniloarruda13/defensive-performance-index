# Run from the repository root: Rscript scripts/run_analysis.R
source("scripts/common.R")
root <- project_root()
use_project_library(root)
args <- commandArgs(trailingOnly = TRUE)
preview <- "--no-bootstrap" %in% args
args <- setdiff(args, "--no-bootstrap")
if (length(args)) {
  stop("Usage: Rscript scripts/run_analysis.R [--no-bootstrap]")
}
prefix <- "DPI_EXTENDED23"
packages <- c("rmarkdown", "knitr", "plspm", "lme4", "lmerTest")
missing <- packages[!vapply(packages, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing)) stop("Missing R packages: ", paste(missing, collapse = ", "),
                          ". Run Rscript scripts/install_r_dependencies.R.")
if (!rmarkdown::pandoc_available()) stop("Pandoc was not found. Install Pandoc or run from RStudio.")
report <- file.path(root, "data_analysis", "analyses", "index_exploratory",
                    "Index_Exploratory_Analysis_three_sources_pls_sem_extended_23.Rmd")
if (preview) {
  preview_dir <- file.path(root, "preview")
  dir.create(preview_dir, recursive = TRUE, showWarnings = FALSE)
  controls <- setNames(c("false", file.path(preview_dir, "tables"),
                         file.path(preview_dir, "figures")),
                       paste0(prefix, c("_RUN_BOOTSTRAP", "_OUTPUT_DIR", "_REPORT_FIGURE_DIR")))
  do.call(Sys.setenv, as.list(controls))
  report_output <- preview_dir
} else {
  # The publication run always uses the recorded bootstrap size.
  do.call(Sys.setenv, setNames(list("true", "5000"),
                             paste0(prefix, c("_RUN_BOOTSTRAP", "_BOOTSTRAP_RESAMPLES"))))
  report_output <- dirname(report)
}
message("Running the 23-candidate analysis", if (preview) " without bootstrap inference" else " with 5,000 bootstrap resamples")
rmarkdown::render(report, output_dir = report_output, knit_root_dir = dirname(report),
                  envir = new.env(parent = globalenv()))
