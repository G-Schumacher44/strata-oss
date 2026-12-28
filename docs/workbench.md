# The workbench

A local web page for working through findings: filter them, open the evidence behind each one, and
acknowledge the ones you know about.

![The Findings page of the workbench, showing the made-up enterprise_mono demo repo](./assets/workbench-findings.png)

`strata workbench` (alias: `strata dashboard`) serves a local triage workbench at
`127.0.0.1:8765`: a page per finding and per explore, view, PDT, table and field, at stable URLs,
read from the same IR cache as the MCP server. It opens on **Findings**, the triage list: status
tabs (New, Acknowledged, Baselined, Fixed, Not checked, All) with counts, category chips, a text
filter and 200 rows per page, all plain links and query strings, so it works without JavaScript.
With JavaScript the list is keyboard-driven (`j`/`k` move, `Enter` open, `x` select, `/` filter,
`f` category, `1`–`6` tabs, `c` copy a PR comment, `y` copy `file:line`, `?` the full map).
`a`/`u` (or the Acknowledge buttons, here and on detail pages) acknowledge or withdraw, with an
optional note; without JavaScript the pages are read-only and `strata ack` / `strata unack` are
the write path. Both write the same `~/.strata/triage/` store. **Graph** (`/graph?focus=<node-id>`)
draws one object's neighbourhood: what it reads and what reads it, one hop by default, two hops per
direction and siblings on request, capped at 40 nodes; click a node to open its page. **⌘K /
Ctrl-K** on any page jumps to any explore, view, PDT, table, field or finding by fuzzy name (on the
graph it refocuses the graph); `/search?q=` is the same match without JavaScript.

`strata workbench --out DIR` (or `strata dashboard --out DIR`) writes the same workbench as one
read-only, self-contained file, `DIR/dashboard.html`, for a CI artifact or a demo site: every
Findings tab and category, the Overview, every explore, view, PDT, table and finding page, the
graph and ⌘K, rendered by the same code as the server and switched by `#/<route>` links
(`dashboard.html#/explore/sales.orders`). It opens over `file://`, fetches nothing, and has no
acknowledge controls: statuses come from `--baseline` alone. Links to the old single-page
dashboard (`dashboard.html#<finding id>`) still land on that finding. No JavaScript framework, no
CDN — all JS is bundled locally so it works in air-gapped or corp-network environments.

```bash
strata workbench \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json \
  --baseline strata-baseline.json \
  --out output/enterprise_mono
```

Size and speed, measured on synthetic copies of `enterprise_mono` (M4 Mac mini): the fixture
itself exports 1.6 MB in 0.1 s; 20 copies (400 views, 3,920 fields, 540 findings, about the p95
public LookML repo) 14.8 MB in 2.8 s; 50 copies (1,000 views, 9,800 fields, 1,350 findings)
35.7 MB in 16 s. `tests/test_workbench_export.py` caps both.

## Triage from the terminal

`strata findings` lists what `strata check` would report, with a triage status (`new` by default;
`--status acknowledged|baselined|fixed|not_checked|all`, `--category`, `--baseline FILE`).
`--format lines` prints one finding per line, `file:line: [category] label — message (id)`;
a finding with no file prints `-:0:`. With a workbench base (`--workbench-url`, `STRATA_WORKBENCH_URL` or config) each row also gets its finding URL (` <url>` after the id in `lines`, a `url` key in `json`). Paths are relative to the repo root, so run these from it.
Acknowledgements live in `~/.strata/triage/`, never in the repo, and never change `strata check`.

```bash
# fzf: pick findings, acknowledge them (the id is the trailing "(...)")
strata findings --format lines | fzf -m | sed -E 's/.* \((.*)\)( <[^>]*>)?$/\1/' | strata ack - --note "known"

# vim quickfix: the lines match vim's default errorformat (%f:%l:%m)
vim -q <(strata findings --format lines)

strata ack <id>...      # `-` reads ids from stdin, one per line
strata unack <id>...
```

---

[← Strata README](../README.md) · [Docs index](./README.md)
