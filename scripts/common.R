project_root <- function() {
  file_arg <- grep("^--file=", commandArgs(), value = TRUE)
  here <- if (length(file_arg)) {
    dirname(normalizePath(sub("^--file=", "", file_arg[1]), winslash = "/", mustWork = TRUE))
  } else normalizePath(getwd(), winslash = "/", mustWork = TRUE)
  for (i in seq_len(8)) {
    if (file.exists(file.path(here, "CITATION.cff")) &&
        dir.exists(file.path(here, "data_analysis"))) return(here)
    parent <- dirname(here)
    if (identical(parent, here)) break
    here <- parent
  }
  stop("Could not locate the Defensive Performance Index repository.")
}

use_project_library <- function(root) {
  local_library <- file.path(root, ".r-library")
  if (dir.exists(local_library)) .libPaths(c(local_library, .libPaths()))
}

read_r_chunks <- function(path) {
  lines <- readLines(path, warn = FALSE, encoding = "UTF-8")
  chunks <- list()
  active <- FALSE
  name <- NULL
  code <- character()
  for (line in lines) {
    if (!active && grepl("^```\\{r(?:[ ,}]|$)", line, perl = TRUE)) {
      name <- sub("^```\\{r[ ]*([^,} ]*).*$", "\\1", line)
      if (!nzchar(name)) name <- paste0("unnamed_", length(chunks) + 1L)
      active <- TRUE
      code <- character()
    } else if (active && grepl("^```[ ]*$", line)) {
      chunks[[name]] <- code
      active <- FALSE
    } else if (active) code <- c(code, line)
  }
  if (active) stop("Unclosed R code chunk in ", path)
  chunks
}
