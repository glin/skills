# Checks for chart_style.R. Run after editing it: Rscript test_chart_style.R
# Exits with an error on the first failed check.
args <- commandArgs(FALSE)
here <- dirname(normalizePath(sub("^--file=", "", grep("^--file=", args, value = TRUE))))
source(file.path(here, "chart_style.R"))

day <- function(s) as.Date(s)

# A series that ends before the others still gets a label.
d <- data.frame(x = day(c("2026-01-01", "2026-01-02", "2026-01-01")), y = c(1, 2, 5), series = c("A", "A", "B"))
e <- end_labels(d)
stopifnot(setequal(e$series, c("A", "B")), !anyNA(e$label_y))

# An earlier missing value does not blank the labels.
d <- data.frame(x = day(c("2026-01-01", "2026-01-02", "2026-01-02")), y = c(NA, 2, 3), series = c("A", "A", "B"))
e <- end_labels(d)
stopifnot(nrow(e) == 2, !anyNA(e$label_y))

# Labels spread per facet, and close end values are pushed apart.
d <- data.frame(x = day("2026-01-01"), y = c(10, 10.1, 50, 50), series = c("A", "B", "A", "B"), facet = c("P", "P", "Q", "Q"))
e <- end_labels(d)
stopifnot(nrow(e) == 4)
p <- e[e$facet == "P", ]
stopifnot(diff(sort(p$label_y)) > 0.05)

# On a log scale, zero values are dropped and labels stay positive.
d <- data.frame(x = day(c("2026-01-01", "2026-01-01", "2026-01-01")), y = c(0, 100, 110), series = c("A", "B", "C"))
e <- end_labels(d, log_scale = TRUE)
stopifnot(setequal(e$series, c("B", "C")), all(e$label_y > 0))

# Month ticks stay inside the data range.
b <- month_breaks(day(c("2026-01-02", "2026-04-20")))
stopifnot(min(b) >= day("2026-01-02"), max(b) <= day("2026-04-20"))
stopifnot(length(month_breaks(day(c("2026-01-05", "2026-01-20")))) == 2)

cat("chart_style.R: all checks passed\n")
