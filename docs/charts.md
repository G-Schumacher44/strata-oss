# Charts

Strata can turn a JSON or CSV file into a self-contained HTML chart that opens offline.

```bash
strata chart bar data.json --title "Revenue by Region" --open
strata chart line trend.json --open
strata chart scatter correlation.csv --open
strata chart heatmap activity.json --open
```

Each template expects default column names (`strata chart line --help` lists them, read from the
template). If your data uses other names, map them with `--x`, `--y` and `--color` instead of
renaming columns:

```bash
strata chart line sales.json --x month --y revenue --color region
```

A chart whose encoding names a column that is not in the data fails with the missing and the
available columns, instead of rendering a blank chart. The same check applies to
`strata_render_chart` and `strata query navigate --chart`. The check covers single-view charts; layered, composite and transform specs are
passed to Vega unchecked.

<table>
<tr>
<td align="center"><img src="./assets/chart-bar.png" width="420" alt="Bar chart: Revenue by Region"/><br/><sub><b>bar</b> — categorical comparison</sub></td>
<td align="center"><img src="./assets/chart-line.png" width="420" alt="Line chart: Revenue Trend"/><br/><sub><b>line</b> — trend over time</sub></td>
</tr>
<tr>
<td align="center"><img src="./assets/chart-scatter.png" width="420" alt="Scatter: Query Count vs PDT Build Time"/><br/><sub><b>scatter</b> — correlation</sub></td>
<td align="center"><img src="./assets/chart-heatmap.png" width="420" alt="Heatmap: Explore Query Activity by Day"/><br/><sub><b>heatmap</b> — two-dimensional breakdown</sub></td>
</tr>
</table>

4 chart types. JS bundled locally — charts are self-contained HTML files that render offline.
Built on [Vega-Lite](https://vega.github.io/vega-lite/) by the [UW Interactive Data Lab](https://idl.cs.washington.edu/) ([@uwdata](https://github.com/vega)).

---

[← Strata README](../README.md) · [Docs index](./README.md)
