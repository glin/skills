---
name: chart-style
description: "Make charts that meet hard accessibility rules and a fixed house style: never color alone, few series, a fixed checked palette, direct labels, linear and log views, a source caption, and sharp lossless WebP export. Ships a ggplot2 theme and helpers, and WebP export commands that run in any shell. Use when: make a chart, plot this, graph the data, visualize these numbers, redraw the chart, add a log scale, chart for a doc, plan, Slack or report, the chart is blurry, too many lines, colors are hard to tell apart. Its rules take precedence over generic chart guidance."
---

# Chart style

Every chart follows the hard rules. The preferences apply unless the user asks otherwise. `$SKILL_DIR` is the directory that holds this SKILL.md, which the harness reports when it loads the skill. It is not an environment variable, so write that path in its place in the commands below. On Windows, write it with forward slashes, because R reads a backslash as an escape.

## Hard rules

1. **Never encode with color alone.** Every series also differs by line type, marker shape or fill pattern, and carries a direct label at its line end or on its bar. Keep a legend when there are two or more series.
2. **Show few series.** Group the data to answer the question, for example three groups, and put fine detail in a separate chart. More than five series in one panel means regroup or facet.
3. **Use the fixed palette in order.** Take colors from `chart_colours` in `scripts/chart_style.R` in the order given, and never cycle them or generate new hues. Pass every chart of a set the same full list of series, so a series keeps its color even in a chart that leaves some out.
4. **Keep text readable.** Text stays at least 10 pt at the size `save_chart()` writes (11 by 7.5 inches at 150 dpi), uses the ink colors and never a series color, and never overlaps a line or another label.
5. **Use one y axis per panel.** Never draw a dual axis. Facet, index to a common base, or draw two charts instead.
6. **State what the reader cannot see.** The caption names the data source and period, and says when facets have their own y scale. A log-scale chart says so in its title.
7. **Start count axes at zero on a linear scale.** On a log scale, drop zero values and say so in the caption if any series loses points.
8. **Give the numbers too.** When the chart goes into a doc or message, put a table (Markdown or CSV) beside it and give one sentence of alt text that states the main finding.

## Preferences

- Use ggplot2 for R charts. For another library, apply the same rules with the same palette values.
- Use the clean theme: white background, light horizontal grid only, bold title aligned to the plot edge, a short subtitle that says what is counted, and the source in the caption.
- Draw both a linear and a log-scale version when values span more than two orders of magnitude, or when a small series disappears on the linear chart.
- Use short number labels, such as 10K and 1M, and month ticks only inside the data range.
- Store charts as full-size WebP with a 64-color palette and lossless encoding. Never downscale a chart or use lossy encoding, because both blur the text. A PSNR of 40 dB or more against the PNG means few pixels changed, but it is an average, so also look at the WebP for thin lines, markers and small text.

## Procedure

1. Name the question the chart answers, and choose the groups and the single metric for it.
2. Source the helpers and build the chart. The example expects a data frame `d` with a Date column `week`, a numeric `value`, a series column `group` and a facet column `panel`. `groups` is the full ordered list of series names from rule 3. Without facets, drop `facet = panel` and the `facet_wrap()` line:

   ```r
   source("$SKILL_DIR/scripts/chart_style.R")
   ends <- end_labels(transform(d, x = week, y = value, series = group, facet = panel))
   p <- ggplot(d, aes(week, value, colour = group, linetype = group)) +
     geom_line(linewidth = 1) +
     geom_text(data = ends, aes(x, label_y, label = series), inherit.aes = FALSE, hjust = 0, nudge_x = 4, size = 10.5 / .pt, colour = chart_ink) +
     facet_wrap(~panel, scales = "free_y") +
     scale_colour_chart(groups) + scale_linetype_chart(groups) +
     scale_y_continuous(labels = chart_short, limits = c(0, NA)) +
     scale_x_date(breaks = month_breaks(d$week), date_labels = "%b", expand = expansion(mult = c(0.01, 0.4))) +
     coord_cartesian(clip = "off") +
     labs(title = "...", subtitle = "...", caption = "Source: ...") +
     theme_chart()
   save_chart(p, "chart.png")
   ```

   For the log version, drop zero values, replace the `scale_y_continuous()` line with `scale_y_log10(labels = chart_short)`, and call `end_labels(..., log_scale = TRUE)`.

3. Open the rendered PNG and look at it. Fix label collisions, clipped labels, empty ticks, any end label pushed away from its own line, and any series that cannot be told apart.
4. Convert it for storage with ImageMagick 7, which runs the same in PowerShell, cmd and POSIX shells. The second command prints the PSNR to stderr as a dB value and then a normalized value in brackets. It exits with status 1 when the images differ, which is expected. The dB value must be 40 or more:

   ```
   magick chart.png -colors 64 -define webp:lossless=true -define webp:method=6 chart.webp
   magick compare -metric PSNR chart.png chart.webp null:
   ```
5. Write the table and the alt text beside the chart.

After editing `scripts/chart_style.R`, run `Rscript "$SKILL_DIR/scripts/test_chart_style.R"`. It must print that all checks passed.
