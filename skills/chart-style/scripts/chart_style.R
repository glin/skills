# House chart style for ggplot2 3.4+ and scales 1.2+. Source this file, then use the helpers:
#   theme_chart(), scale_colour_chart(), scale_linetype_chart(), chart_short, end_labels(), month_breaks(), save_chart().
suppressPackageStartupMessages(library(ggplot2))

# Categorical colors in fixed order, checked for color-vision deficiency on a white surface. Never cycle them.
chart_colours <- c("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
# A second encoding for every series, so no series depends on color alone.
chart_linetypes <- c("solid", "42", "11", "4212", "1343", "73", "2262", "12223242")
chart_ink <- "#0b0b0b"
chart_ink_muted <- "#52514e"
# Short number labels for axes: 10K, 1M.
chart_short <- scales::label_number(scale_cut = scales::cut_short_scale())

theme_chart <- function(base_size = 13) {
  theme_minimal(base_size = base_size) +
    theme(
      plot.background = element_rect(fill = "white", colour = NA),
      plot.title.position = "plot",
      plot.title = element_text(face = "bold", size = base_size + 3, colour = chart_ink),
      plot.subtitle = element_text(colour = chart_ink_muted, margin = margin(b = 10)),
      plot.caption = element_text(colour = chart_ink_muted, hjust = 0, size = base_size - 3),
      plot.caption.position = "plot",
      panel.grid.minor = element_blank(),
      panel.grid.major.x = element_blank(),
      panel.grid.major.y = element_line(colour = "#ebebeb", linewidth = 0.4),
      panel.spacing = unit(1.6, "lines"),
      axis.title = element_blank(),
      axis.text = element_text(colour = chart_ink_muted),
      strip.text = element_text(face = "bold", hjust = 0, size = base_size, colour = chart_ink),
      legend.position = "top",
      legend.justification = "left",
      legend.title = element_blank(),
      legend.text = element_text(colour = chart_ink),
      legend.key.width = unit(2.4, "lines")
    )
}

# Map series to colors and line types by name, in the order given, so a series keeps its look in every chart.
scale_colour_chart <- function(levels) {
  stopifnot(length(levels) <= length(chart_colours))
  scale_colour_manual(values = setNames(chart_colours[seq_along(levels)], levels), breaks = levels, drop = FALSE)
}
scale_linetype_chart <- function(levels) {
  scale_linetype_manual(values = setNames(chart_linetypes[seq_along(levels)], levels), breaks = levels, drop = FALSE)
}

# One label per series at its last point, spread apart within each facet so close lines do not collide.
# `d` needs columns x, y and series, and optionally facet. Set log_scale when the y axis is log10.
end_labels <- function(d, log_scale = FALSE, min_gap = 0.09) {
  tr <- if (log_scale) log10 else identity
  inv <- if (log_scale) function(v) 10^v else identity
  if (!"facet" %in% names(d)) d$facet <- "all"
  # A missing or unplottable point must not hide another series' label.
  d <- d[!is.na(d$x) & !is.na(d$y) & (!log_scale | d$y > 0), , drop = FALSE]
  out <- lapply(split(d, d$facet, drop = TRUE), function(p) {
    # Each series' own last point, so a series that ends early keeps its label.
    e <- do.call(rbind, lapply(split(p, p$series, drop = TRUE), function(s) s[which.max(s$x), , drop = FALSE]))
    e <- e[order(e$y), , drop = FALSE]
    gap <- max(diff(range(tr(p$y))), 1e-9) * min_gap
    y <- tr(e$y)
    for (i in seq_along(y)[-1]) y[i] <- max(y[i], y[i - 1] + gap)
    e$label_y <- inv(y)
    e
  })
  do.call(rbind, out)
}

# Month ticks that stay inside the data range, so the label space on the right shows no empty months.
month_breaks <- function(dates) {
  first <- as.Date(format(min(dates), "%Y-%m-01"))
  if (first < min(dates)) first <- seq(first, by = "month", length.out = 2)[2]
  if (first > max(dates)) return(range(dates))
  seq(first, max(dates), by = "month")
}

save_chart <- function(plot, file, width = 11, height = 7.5, dpi = 150) {
  ggsave(file, plot, width = width, height = height, dpi = dpi, bg = "white")
  invisible(file)
}
