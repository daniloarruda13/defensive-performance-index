source("analysis/common.R")
root <- project_root()
scripts <- list.files(file.path(root, "analysis"), pattern = "\\.R$", full.names = TRUE)
for (path in scripts) parse(path)
reports <- list.files(file.path(root, "analysis"),
                      pattern = "\\.Rmd$", full.names = TRUE)
for (path in reports) {
  chunks <- read_r_chunks(path)
  for (name in names(chunks)) {
    tryCatch(parse(text = chunks[[name]]), error = function(e) {
      stop(basename(path), " [", name, "]: ", conditionMessage(e))
    })
  }
  message(basename(path), ": ", length(chunks), " R chunks parsed")
}
