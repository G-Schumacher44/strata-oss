# Changelog

All notable changes to `strata-lookml` are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) (pre-1.0: minor versions may break).

## [Unreleased]

### Changed

- The README is shorter and opens with a demo. Its detail moved to `docs/`: getting started, how it works, CI,
  workbench, MCP tools and skills, and charts.

### Fixed

- Documentation, help text and bundled skills match what the released version does, including the list of files
  Strata writes and how each command finds the repo. The PR comment says to run `strata check`, not `make ci`.

## [0.3.1] - 2026-12-28

Strata is stricter about what it reads from and writes to a project, and a cut-off Looker result is no longer taken as
complete. No commands or options change.

### Changed

- Git commands that Strata runs on a project ignore some of that project's Git settings. Filters from your global
  config, such as Git LFS, still apply. A project that sets its own filters needs Git 2.31 or later.
- `strata workbench --out`, `strata query navigate --out` and `strata generate-schema --out` do not write through
  symlinks.
- Symlinks to files that are not LookML are skipped.
- `strata validate` warns when it cannot compare the handoff commit with HEAD.
- Uncommitted edits inside a Git submodule no longer mark a report as made from a changed checkout. A submodule on
  another commit still does.
- Names are always shown as plain text in the StrataBot comment.
- A live Looker query that reaches the 5,000-row limit is now an error, so a cut-off result cannot make a used
  explore look unused.

### Fixed

- A folder named `*.lkml`, a broken or looping symlink, or a very deeply nested file no longer stops the analysis.

## [0.3.0] - 2026-12-25

This release fixes how Strata reads LookML, so its "unused" lists can be trusted on more projects. Read "Changed" before
you upgrade: a gate can fail on problems it used to miss, and some baselines need writing again.

### Changed

- `strata outputs` writes `null`, not `[]`, to an artifact whose check did not run.
- `strata check --fail-on all` and `strata diff --fail-on-new` now also see the two categories below, so a gate
  that passed can fail on views and names that were always wrong. Write the baseline again, or name the
  categories.
- `strata diff --json` has `not_checked` and `notes`.
- `--fail-on` with a category that could not be checked is a usage error (exit 2) also when the facts file is
  there but lacks the section it needs.
- `strata clean` no longer deletes `./output/` wholesale. It removes the directories `strata outputs` wrote
  (each now holds a `.strata-output` marker), then `./output/` if that leaves it empty. Other files there
  are left alone. `strata outputs` refuses to write its marker or an artifact through a symlink in the output
  directory.
- Requires Python 3.11.4 or later (`tarfile` extraction filters, used by `strata diff`, arrived in 3.11.4).

### Added

- Finding category `orphan-view`: views nothing uses, found without any facts. With usage facts they are in
  `dead-code` as before, under the same ids, so baselines and acknowledgements carry over.
- Finding category `unresolved`: a joined, base or refined view or explore that no file declares.
- `strata outputs` writes `not_loaded.json`, the full list of undeclared names with file and line.
- `strata check --json` has `notes`: what a check that ran could still not cover.
- The PDT ledger reports build facts whose view is not a PDT in the analysed project as `unmatched`
  (they were dropped before). Looker's `pdt_event_log` covers the whole instance, so a build that ran only
  on connections no model in the project declares is treated as another project's PDT and left out. The
  rest may be a PDT deleted from the project or another project's PDT on a shared connection, so they are
  labelled `unmatched` and kept out of the project's PDT totals (workbench overview, MCP
  `strata_usage_summary.pdt_count`, Slack payload). Build facts now carry the connections they ran on.

### Fixed

- The LookML parser reads several properties on one line. An unquoted value ran to the end of its line, so
  `dimension: sku { type: yesno hidden: yes }` had the type `yesno hidden: yes`, and the same line with a
  `sql:` stopped every command with a traceback. A trailing `# comment` is no longer part of the value.
- Comments inside a list (`extends: [a, # why`) are skipped. They were read as items, which failed the gate
  with a missing `extends` target, and an apostrophe in one stopped the run.
- `expression_custom_filter` is read to its `;;`, and a value or an opening brace may stand on the line after its
  name.
- A file with a brace that does not pair up, or a value with no closing `;;` before the end of the file, is
  reported as unreadable. What followed was dropped without a word, and the gate passed.
- One file that cannot be parsed no longer stops the analysis. `strata check` still fails, now with an
  integrity finding that names the file, line and reason, and the rest of the repo is analysed. Until that
  file is fixed, each unused-view reason says how many files could not be read, and `strata check
  --write-baseline` writes nothing.
- A view is no longer reported as unused, nor its stored table as an unused or zombie PDT, when it is used in
  one of these ways: as an explore's `view_name`; through `${view.SQL_TABLE_NAME}` in the SQL of a view that is
  itself used; through `extends` inside a refinement (which also merges the parent's fields now); as the
  explore a native derived table is built from (`explore_source`); or by a refinement of an explore or view
  that an imported project declares. An explore that feeds a derived table somebody queries is no longer dead.
- `strata query impact` and `strata query scope` list the explores that read a table or view through
  `${view.SQL_TABLE_NAME}` or `explore_source`, not only those that name the view.
- `sql_table_name: ${view.SQL_TABLE_NAME} ;;` no longer adds a warehouse table of that name to the graph, where
  drift reported it as missing.
- The workbench graph draws the two new links: "SQL reads the view's table" and "built from an explore".
- Explores declared outside a model file belong to the models that include that file. Strata now follows
  `include` (relative and `/` paths, `*` and `**`, a missing `.lkml`, includes inside included files), so an
  explore in `stock.explore.lkml` or a view file becomes `model.stock` for each including model, with that
  model's usage. Before, it had no model, so its usage was never found: it was always dead, and its views and
  stored tables with it. It now has a workbench page too. A refinement in an included file reaches only the
  models that include the file.
- Finding ids of such explores now carry the model (`dead:explore:stock.stock`, was `dead:explore:.stock`). A
  `strata check` baseline that lists the old ids needs writing again.
- An explore in a file no model includes is not called dead. `strata check` names it in a note, as not checked.
- `strata check` no longer stops with "explore name is ambiguous" when a file no model includes declares an
  explore that a model also has.
- A check that did not run is no longer shown as one that found nothing. `strata findings`, `strata diff`
  and the workbench's Findings page name the categories that were not checked and why. Without content
  references, a dead explore or zombie PDT that is no longer listed counts as not checked, not as fixed.
- Usage facts are validated like schema facts: a misspelled or missing section, a wrong type or a missing
  field is an error that says what to fix. A misspelled `explore_usage` used to make every explore dead.
  Leaving out `content_references` or `pdt_builds` reports the checks that need them as not checked. A facts
  file that is missing or not JSON gives an error, not a traceback.
- In a model that includes files from another project (`include: "//project/..."`), a name the repo does not
  declare is reported as not loaded. A missing `extends` target there used to fail the gate, and refinements
  and joins of imported views vanished without a word. In a model without such an include, and in a file no model
  includes, nothing is excused.
- The Slack report says "not checked", not `$0.00`, when the usage facts have no `pdt_builds`; MCP
  `strata_pdt_costs` and `strata_usage_summary` have `builds_checked`.
- A derived table's upstream tables are read from its own SQL. A table on the line after `FROM` was lost, a
  `WITH` name whose bracket starts on the next line became a table, and so did names in `sql_trigger_value` and
  the column in `EXTRACT(DAY FROM created_at)`.
- `strata query scope` reaches the explores over every view that extends the changed one. A changed file counts
  for each view and explore it declares or refines, whatever the file is called, and `explore:` and `model:`
  names and model files are accepted. They were `unmatched`. The `strata-pr` comment uses the same rules.
- `dimension_group` is a field: in search, field counts, table impact, the workbench and schema drift (with
  `sql_start` and `sql_end`). `orders.created_date` finds the group `orders.created`, which lists the fields it
  makes. `--kind dimension_group` searches only them. Drift can now report columns it never looked at: write a
  `--fail-on drift` baseline again.

### Security

- `strata bootstrap` and `strata conductor init` refuse to run when any destination in the target repo
  resolves outside it (a planted or dangling symlink such as `CLAUDE.md`, `AGENTS.md`, `.mcp.json`,
  `.cursor/mcp.json`, `.gitignore` or `conductor/`, or a symlink loop). The check covers the whole plan
  before anything is written, `--dry-run` included. Before, a write followed the link wherever it pointed.
  `~/.strata/config.json` is Strata's own file and may still be a symlink.
- Chart HTML files are owner-only (0600, was 0644; an existing file at `--out` is tightened too) and carry a Content-Security-Policy that allows
  no network requests. The chart still renders: Vega's inline scripts and expression compiler are allowed.
- Every git command Strata runs for run provenance and `strata diff` sets `core.fsmonitor=false`, so an
  analysed repo's `.git/config` cannot make `git status` run a program.
- The `strata-pr` workflow no longer places changed file names into a shell script through `${{ }}`. The
  names travel through a NUL-delimited file into a bash array, and the PR number and base SHA travel through
  `env:`. The weekly workflow drops an unused `id-token: write` permission.

## [0.2.0] - 2026-12-18

0.1.9 was prepared on 2026-11-03 but never published to PyPI, so its changes (including the `strata` to `strata_lookml` import rename) ship first in 0.2.0.

### Security

- `strata conductor status` / MCP `strata_conductor_status` only read `conductor/index.md`,
  `conductor/handoff-log.md` and the `Active slice:` file when each resolves inside the analysed repo's
  `conductor/` directory, and both refuse a `conductor/` that is itself a symlink out of the repo. An absolute path, `..` or a symlink could previously make them return text from a file elsewhere on disk
  (the slice's title and `Status:` line, or up to 20 lines of a handoff).
- `strata validate` only reads `conductor/index.md`, `conductor/handoff-log.md` and the `Active slice:` file when
  each resolves inside the project, and reports "points outside the project" otherwise; a symlink loop no longer
  crashes it. It could previously print
  checklist lines, a `Commit:` hash or a handoff's age from a file outside the project.
- The release workflow runs with read-only repository permissions by default (write only for the GitHub Release
  job), checks out without persisted credentials, pins every action to a commit SHA, and pins `hatchling` and
  `@anthropic-ai/mcpb`.
- The workbench server checks `Host` against the loopback allow-list before routing every request, answers only
  GET and HEAD (405 otherwise), serves static files from a fixed allow-list map (never a filesystem path or
  directory), and sends `Content-Security-Policy` (`default-src 'self'; script-src 'self'; style-src 'self'
  'unsafe-inline'; frame-ancestors 'none'`), `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`
  on every response, errors included. Each process generates a random page token for the later triage POST; a
  refused Host gets a plain-text 403 that never carries it.
- `strata chart` / `strata-chart` no longer default to the fixed, world-guessable
  `/tmp/strata_chart.html`: the default is a fresh per-invocation `mkstemp` file
  (`strata_chart_*.html`), and the path written is printed. Chart output (CLI, MCP
  `strata_render_chart`, `strata query navigate`) is opened with `O_NOFOLLOW` and refuses a
  symlink at the final path component, so another local user can no longer redirect the write.
- `strata dashboard` now validates the HTTP `Host` header and returns 403 unless it is
  `127.0.0.1:<port>`, `localhost:<port>`, or `[::1]:<port>` for the bound port, closing a
  DNS-rebinding path to the artifact JSON.

### Added

- Workbench **Graph** and **⌘K** (workbench S8). `/graph?focus=<node-id>&hops=1|2` draws one object's
  neighbourhood with the bundled Cytoscape + dagre: what it reads and what reads it, one hop each way by
  default, `up=2` / `down=2` to extend one direction, `siblings=1` for the other children of its parents,
  capped at 40 nodes with a "showing N of M" note. Nodes open their page; the legend comes from the one node
  and edge palette. The page fetches its data from the read-only `/api/graph` and lists the neighbourhood as
  links without JavaScript. Detail pages link "Open in graph". ⌘K / Ctrl-K on every page jumps to any
  explore, view, PDT, table, field or finding by fuzzy name (letters in order match: `lgcy ord` finds
  `legacy_order_detail`), from a lazily fetched `/api/index.json` (`{id, kind, label, path}` per item); on the
  graph it refocuses the graph. `/search?q=` is the same match without JavaScript.
- Acknowledge from the web (workbench S9): `a`/`u` and the Acknowledge buttons on Findings (with an optional
  note) and on detail and finding pages call `POST /api/triage`, the workbench's only write, a thin adapter over
  the triage store, and repaint the status from its answer; errors show a toast with the hint. The request is
  refused, with the store never called, unless `Origin` is the page's own, `Sec-Fetch-Site` (when sent) is
  `same-origin`, `Content-Type` is exactly `application/json`, `X-Strata-Token` matches the per-process page
  token (constant-time), and `Content-Length` is present and at most 64 KB; OPTIONS and every other method get
  405 with no CORS headers. Responses are JSON only. Without JavaScript the pages stay read-only and `strata ack`
  / `strata unack` remain the write path. See `docs/security-hardening.md`.
- Workbench **Findings** page (workbench S5), the landing page at `/findings?status=&category=&q=&page=`:
  rows come from the triage core (statuses are never derived in the browser), with status tabs and counts
  (New, Acknowledged, Baselined, Fixed, Not checked, All), category chips, a filter over label, id and file,
  200 rows per page, cost where present, and a coverage strip (usage window, schema, content, baseline, analysed
  commit and branch). A PDT reported both as dead code and as a zombie/unused PDT is one row with both
  category chips; the ids are unchanged. Works without JavaScript; `workbench.js` (served from the static
  allow-list, DOM built with `textContent` only) adds the keyboard map (`j`/`k`, `Enter`/`o`, `x`, `/`, `f`,
  `1`–`6`, `?`, `g f`/`g o`/`g g`, `Esc`) and client-side copy of a PR comment (`c`, links only with a
  workbench base URL) and `file:line` (`y`). Acknowledge/unacknowledge show in the UI but point to
  `strata ack` until the triage POST lands. Dark by default, with a light theme.
- `/overview` in the workbench (workbench S7) is a written report: fixed sentence templates filled from `strata_ir_status`, `strata_usage_summary`, `strata_pdt_costs`, schema drift and the cleanup roadmap, with server-built inline SVG bars (`workbench/charts.py`, numeric attributes only; no Chart.js). A section whose check did not run says "not run — load <X> facts" instead of a number, and the PDT cost window is labelled by the usage period's real length (never "/mo" unless the facts say 30 days). `outputs.artifacts.cleanup_roadmap` is now public. `strata_usage_summary` gains `top_explores` (busiest explores with their share of all queries; null when usage was not checked).
- Workbench detail pages (workbench S6): `/explore/<model>.<explore>`, `/view/<v>`, `/pdt/<v>`, `/table/<t>`,
  `/field/<view>.<field>` and `/finding/<id>` share one frame: kind, name, `file:line` with a copy button, a verdict
  line (an explore's is `deterministic_verdict` with its rationale; any other object shows its cleanup-roadmap
  action), evidence chips, upstream and downstream grouped by relation as links (dead and zombie markers from the
  findings), findings on the object (status pills from `triage_rows`, acknowledged with its note; the Acknowledge button is disabled until the triage adapter lands) and, for
  explores, content usage ("viewed in 30d", or "not loaded", never a zero that was not measured). A duplicated
  finding id renders every record and links its subject. "Copy PR comment" embeds `workbench.pr_text.pr_comment`,
  a pure function that links to the workbench only when a base URL is configured. `outputs.artifacts.cleanup_roadmap`
  is now public (behaviour unchanged). The copy buttons use `/static/detail.js`, an external script the CSP allows.
- `strata workbench` (workbench S4): a local server on `127.0.0.1` with stable URLs for every finding and
  object (`/findings`, `/overview`, `/explore/<model>.<explore>`, `/view/<v>`, `/pdt/<v>`, `/table/<t>`,
  `/field/<view>.<field>`, `/finding/<id>`, `/graph`, `/search`, `/api/index.json`); `/` redirects to
  `/findings`. Pages are placeholders until their own slices land. It loads the IR once from the cache the MCP
  server uses (a second start on unchanged inputs does not rebuild), re-fingerprints the inputs at most every 10 s
  and shows a "restart to reload" banner when they change. Unknown objects are a 404 page with the error's message
  and hint; ambiguous explore or table names a 300 page linking each candidate. New options: `--baseline FILE`
  (read only) and `--workbench-url` / `STRATA_WORKBENCH_URL` (warned about when it names another port than the
  one bound).

- `strata findings`, `strata ack` and `strata unack`: triage from the terminal (workbench S4c). `findings`
  lists the triage rows (`--status`, `--category`, `--baseline`, `--format table|lines|json`); `lines` is
  `file:line: [category] label — message (id)` for fzf and vim quickfix (`-:0:` when a row has no file).
  `findings --workbench-url` adds finding links. `ack`/`unack` take ids (or `-` for stdin) and write only the out-of-repo triage store.
- Workbench links out: `--workbench-url` / `STRATA_WORKBENCH_URL` / config `workbench_url` (one resolver, never guessed). With a base, `strata check` failures carry a `url` (JSON) / `<url>` (text), PR comment explore bullets link to their pages, and MCP `strata_object` returns `workbench_url`. With no base nothing changes.
- Triage core (`strata_lookml.triage`, workbench S4b): `TriageStore` keeps acknowledged finding ids in
  `~/.strata/triage/<repo_key>.json` (0600, atomic replace, writers serialized by an OS advisory lock plus a `rev` check, ids allowlisted against the
  current findings), append-only (unacknowledge sets `unacked_at`; an entry is pruned only 90 days after its id was
  last seen absent from a checked category). `triage_rows` derives each id's status once: new, acknowledged, baselined
  (wins over an acknowledgement), fixed, or not checked (never fixed when the category did not run). `strata check`
  ignores acknowledgements.
- `strata_lookml.links`: the one id-to-URL builder for the workbench (`object_path`, `finding_path`, `link`); no base
  URL means no link. An import-graph test keeps the core (triage, links, gate, MCP tools) free of HTTP, Jinja and TUI
  code.
- `strata diff <base-ref> [<head-ref>]` (workbench S13): analyses both refs (head defaults to the working
  tree) with the same usage/schema fixtures and classifies every finding id as new, fixed or unchanged.
  `--json` prints `{base, head, new, fixed, unchanged_count}`; `--fail-on-new` exits 1 when the head introduces
  a finding. Refs are exported read-only with `git archive` into a temp directory, so nothing is created in
  your repo (no worktree, ref or file); submodule contents are not included. An unknown ref is `invalid_input`.
- Run provenance: when the repo is a git checkout, `strata check --json`, `strata build` and the graph
  metadata record `source: {commit, branch, dirty}` (branch is `"detached"` on a detached HEAD). Read-only
  git calls; omitted outside git.
- `gate.finding_records(graph)`: every finding, integrity failures included, as one record with its subject node, source
  file and line, evidence ids, a short display label and (PDTs) cost. `strata check` output and the
  baseline file are unchanged: both are projections of it. PDT nodes now carry their view's
  `source_line`.
- Workbench rendering foundation (`strata_lookml.workbench`): one Jinja2 environment (autoescape on for every
  template extension, `StrictUndefined`, no extensions) over packaged `workbench/templates/`, a `render()` helper,
  and `safe_svg()` as the only place `markupsafe.Markup` may be built. Guard tests ban `|safe`,
  `{% autoescape false %}` and stray `Markup(`. **New runtime dependency: `jinja2>=3.1.3,<4`** (the range
  dbt-core uses; brings MarkupSafe). The existing dashboard is unchanged and jinja2 stays out of the L0 import graph.
- `strata_object` MCP tool and `strata query object KIND NAME`: one read for an explore, view, PDT, table or field — source line, upstream/downstream by relation, the ids of findings on it, usage coverage, and for explores the dashboards/looks viewed in the usage window (null, never 0, when usage was not checked).

- `strata chart bar|line|scatter|heatmap` take `--x`, `--y` and `--color` to map the template's
  channels onto your own columns, and each subcommand's help lists the template's required
  columns, read from its YAML.
- Shared identifier resolution (`strata_lookml/identifiers.py`) for the CLI and MCP tools. Tables
  resolve by exact name or unique suffix (`orders` -> `analytics.orders`; `strata_impact` echoes
  the resolved name, an ambiguous suffix lists candidates). `model` is optional for explores
  (`strata_explore_deps`, `strata query explore`), and `model.explore` / `view.field` work as one
  argument. `validation_scope` accepts `kind:name`, `{kind, name}`, `.lkml` paths and bare view
  names; `strata query scope` uses the same parser. An unknown model is `not_found`. Old
  positional forms still work.
- `strata check --write-baseline FILE` records the current finding ids (sorted JSON, one list
  per category) and `--baseline FILE` subtracts them before `--fail-on` applies, so a legacy
  repo can gate on new findings only. Stale baseline ids warn (text and `stale_baseline_ids`
  in `--json`); `--json` adds `baselined`; integrity failures are never baselined; an
  unreadable baseline is a usage error (exit 2).

### Changed

- The old single-page dashboard is replaced by the workbench's static export (workbench S10).
  `strata workbench --out DIR` (alias `strata dashboard --out DIR`) writes one read-only, self-contained
  `DIR/dashboard.html` rendered by the same code as the live server: each page (every Findings status tab and
  category chip, the Overview, every explore, view, PDT, table and finding page, the graph, search) is the
  server's page for that route, held in an inert `<template>` and switched by `#/<route>` hash links; ⌘K, the
  graph's neighbourhoods and the `c` PR-comment copy work offline from data embedded once. It has no acknowledge
  controls and never opens the triage store: statuses come from `--baseline` (now accepted with `--out`, as is
  `--workbench-url`). The file carries a hash-based Content-Security-Policy with no network access. View pages
  now list their fields (name, kind, type). Measured on synthetic copies of `enterprise_mono`: 14.8 MB / 2.8 s at
  20 copies, 35.7 MB / 16 s at 50 (see the README). Chart.js is no longer vendored.
  **0.2.0 compatibility:** `--out` no longer writes the eight JSON artifacts (use `strata outputs --out DIR`) and
  no longer serves DIR over HTTP (open the file directly); `--port` with `--out` is a usage error. The page's
  anchors change from `dashboard.html#<id>` to `dashboard.html#/<route>` (for example `#/finding/<id>`,
  `#/explore/<model>.<explore>`); old `#<finding id>`, `#<object id>`, `#roadmap:<id>` and section anchors
  (`#drift`, `#dead-code`, `#graph`, ...) are still resolved to the matching page. There are no field pages in
  the export: a `#/field/<view>.<field>` link opens the view's page at that field.
- `strata_object` takes an optional `findings_by_node` (the workbench passes the index it builds once), so a
  detail page no longer rebuilds every finding record per request (rendering every page of five copies of
  `enterprise_mono` went from 31 s to 1.3 s under the profiler).
- `strata dashboard` is now an alias of `strata workbench`; without `--out` nothing is written to `./output/`
  any more.
- `gate.findings_by_node` is the one rule for which findings sit on a node (`strata_object` and the workbench both
  read it); `identifiers.explore_matches` / `table_matches` expose the candidates an ambiguous name resolves to;
  the IR cache max age (`pipeline.CACHE_MAX_AGE_SECONDS`, 300 s) is shared by the MCP server and the workbench.

- `strata mcp validate` is honest about readiness: it builds the IR graph and reports node counts;
  a missing cache, missing Looker token or unset fixtures are `~` advisories (exit 0, no `✗`),
  while a missing repo, no `.lkml` files, a configured-but-missing or unparseable usage/schema
  fixture, or a graph build error is `✗` and exits 1. New `--json` emits
  `{ready, checks: [{name, status, message, hint}], counts}`. The cache check follows
  `STRATA_CACHE_PATH`. Schema facts with malformed `columns` are rejected on load
  (`InvalidInput`) instead of crashing enrichment.
- The IR cache moves out of the LookML repo: the default is
  `~/.strata/cache/<repo-name>-<sha256(abs repo path)[:12]>.db` (directory 0700, file 0600 on
  POSIX); `--cache` and `STRATA_CACHE_PATH` still win, and `strata build`, the MCP server and
  `strata mcp validate|config` now resolve it in one place (`mcp validate` and `strata build`
  previously ignored `STRATA_CACHE_PATH`). The cache records the repo path, a fingerprint of
  its `.lkml` files (count, newest mtime, total size, paths) and the fixture paths + mtimes it
  was built from, and the MCP server reuses it only when they match and it is younger
  than the max age: `strata build` without fixtures followed by a server start with
  `STRATA_USAGE_FIXTURE` no longer serves a graph with no usage data. `strata clean` removes
  the repo's cache entry, and `--repo` now reads `STRATA_REPO_PATH`. A `--cache` / `STRATA_CACHE_PATH` that is a
  symlink, a `.lkml`/`.lookml` file, a directory or an existing file that is not a Strata IR cache (an unrelated SQLite database included) is refused
  before anything is written (the same guard as `--write-baseline`). Compat: an existing
  `<repo>/strata_ir.db` is ignored (the first run rebuilds into `~/.strata/cache/`); `strata
  clean` deletes it.
- `strata dashboard` falls back to the next free port (8766-8785) when the default 8765 is busy and `--port` was not passed, and prints the URL it bound; the Host allow-list uses the bound port. An explicit `--port` that is busy exits 1 with a clear error.
- `strata lint` is hidden from `--help` and the docs (contributor-only; still invocable).
- `strata validate` resolves the user's project (`CONDUCTOR_PROJECT_ROOT` → configured repo → cwd), never Strata's own tree, and prints real relative paths.
- `strata generate-schema --repo` reads `STRATA_REPO_PATH`.

- `strata bootstrap` is non-interactive-capable and all-or-nothing. Every input is gathered
  before the first write; the writes are a planned list applied with temp file + `os.replace`
  and rolled back (created files removed, overwritten files restored) if any fails. New flags:
  `--yes/-y`, `--bq-project`, `--cost-threshold-gb`, `--set-default-repo/--no-set-default-repo`
  (with `--yes`, default sets `repo_path` only when no `~/.strata/config.json` exists),
  `--usage-fixture`, `--schema-fixture` (written into `.mcp.json` and `.cursor/mcp.json`),
  `--dry-run`. With no terminal and no `--yes` it exits 2 before writing anything, naming
  `--yes`; previously it wrote files and then died on the first prompt.
- `strata mcp config --client claude|cursor [--repo --usage-fixture --schema-fixture]` prints
  the exact client config bootstrap writes (one shared renderer). `strata conductor init`
  uses the same plan/apply path (`plan_conductor_init`).
- **Breaking, MCP output shape** (release will be 0.2.0). The six list tools
  (`strata_list_orphans`, `strata_dead_code_register`, `strata_pdt_costs`,
  `strata_schema_drift`, `strata_list_skills`, `strata_chart_templates`) now return one JSON
  object `{"items": [...], "count": N}` instead of a bare list, which the SDK split into one
  content block per element (concatenated objects like `}{`). The three L1 tools also return
  `usage_checked` (dead code, PDT costs) or `schema_checked` (schema drift) and, when that check
  did not run, a `hint` naming `STRATA_USAGE_FIXTURE` / `STRATA_SCHEMA_FIXTURE`: an empty list
  now says "not checked" instead of looking like a clean result. `strata_usage_summary` gains
  `usage_checked`, `schema_checked` and `hint` (from `analysis_coverage`); `has_l1` is
  deprecated (true on a schema-only build, where `dead_code_count: 0` is not a clean usage
  result) and kept for compatibility. CLI output is unchanged.
- MCP agent-facing descriptions: the server sends `instructions`, every tool parameter has a
  description (and examples where useful), tool descriptions state input format, failure modes
  and prerequisites, and `strata_find_field` takes `limit` (default 50, max 200) and requires a
  `query` of at least 2 characters.
- `strata check` is now a real CI gate. It used to fail any repo without dead code, PDT
  ledger rows and schema drift (a check on Strata's own playgrounds), so a clean repo failed
  and a dirty one passed. It now always fails (exit 1) on integrity: a missing repo or no
  `.lkml` files, an unresolved `extends` (missing target or cycle), or a verdict that breaks
  the evidence contract. Findings are counted and fail the gate only when named in the new
  `--fail-on dead-code,unused-pdt,zombie-pdt,drift|all|none` (default `none`); a category
  without its fixture is a usage error (exit 2). `--json` prints
  `{passed, failures: [{category, id, message}], counts}`. Compat: clean repos now pass, and
  repos with findings still pass by default; to keep failing on findings, add `--fail-on`.
  The playground scenario assertions moved to `tests/test_scenarios.py`; the weekly canary now
  checks out the playground submodules and runs the gate plus those assertions on every
  playground.
- CLI exits non-zero on not-found/invalid input; MCP tool errors now reach the client. Every
  anticipated failure raises one error type (`strata_lookml.errors`: `NotFound`, `InvalidInput`,
  each with a `code`, `message` and `hint`). The CLI prints `Error:` / `Hint:` on stderr and
  exits 1 (`strata query field v nope` and `strata query status --repo /nonexistent` used to
  exit 0); JSON commands also print `{"error", "code", "hint"}` on stdout, where `error` is
  still the message string. Over MCP these come back as `isError: true` with the message: under
  mcp 2.3 a bad `strata_validation_scope` input or `strata_render_chart` path used to reach the
  client only as "Error executing tool …", and an unknown field, explore, table or skill came
  back as a successful result carrying an `error` key or string. `strata_view_sources` now
  rejects an unknown `model` instead of returning no views, an empty repo (no `.lkml` files)
  is an error, and `strata auth status` without a token points at `strata auth login`. Requires
  `mcp>=2.3`.
- `strata dashboard`: the dependency graph is laid out left to right in layers (explores, views,
  PDTs and tables) with column headers. Labels show the short object name, hide when zoomed too far
  out to read, and always show for the hovered or selected node's neighbors. Node kinds have their
  own shapes, problem nodes get a halo, and the graph adds search, per-kind toggles, a "Needs
  attention" filter, zoom-to-selection and clickable upstream and downstream lists. A plain mouse
  wheel scrolls the page; pinch or Cmd/Ctrl+wheel zooms.
- Dashboard layout: section nav, a headline naming the costliest finding, KPI cards ordered by
  severity, sortable tables with sticky headers, one status-color palette shared by nodes, legend
  and chart, and a layout that works down to 390px wide.
- When usage or schema facts were not loaded, the dashboard headline, KPI cards and section empty
  states now say which checks did not run, instead of reporting a clean repo or a 0.
- `strata_usage_summary` (MCP) and the `usage_summary` artifact add `ir_explore_count` (every
  resolved explore), `dead_explore_count`, `dead_view_count` and `active_explore_count`
  (`null` when the usage checks did not run). `explore_count` is unchanged and counts explores
  with a usage row. The dashboard's active-explores KPI now uses `active_explore_count`; it
  previously subtracted dead explores from the usage-row count and could go negative.
- Dashboard graph: changing the search or the "Needs attention" filter clears a pinned
  selection, so the filter's results are what the graph highlights.
- `strata dashboard` serves `dashboard.html` at `/` instead of a directory listing. Artifact JSON
  stays at its own paths, and the `Host` check still applies.

### Fixed

- Workbench: the detail pages and the Overview follow the light/dark theme toggle. They carried their own
  colour palettes (switched by the OS setting only); they now read the shared theme tokens.
- A field on a view whose name contains a dot (`view: "sales.orders"`) resolves as one argument
  (`sales.orders.id`) in `strata_query_field`, `strata_object` and its workbench `/field/` page: the name splits
  after the longest known view name instead of at the first dot.
- L1 coverage now records `content` (true only when content-reference facts were supplied, even
  as an empty list) beside `usage`/`schema`. A usage fixture or provider with no content
  section used to store `[]`, so `strata_object` reported 0 dashboards/Looks for an explore;
  it now returns `content: null` with `coverage.content_checked: false`, and
  `strata_usage_summary` carries `content_checked`. Dead-explore verdicts are unchanged
  (the existing "content not provided, skip" path now also covers an absent section).

- Explores with the same name in different models are now separate explores. The resolver
  collected explores by name across models, so a second model's `orders` became a refinement of
  the first: one IR node with the second model's base view and joins, the first model's view
  reported as an orphan, and dead code, usage, impact and the dashboard merged across the two.
  Each model now resolves its own explores, extends and refinements (explores in included
  non-model files and cross-model `extends` bases still resolve), and `strata_explore_deps` /
  `strata query explore` with a bare shared name return the ambiguity error listing
  `model.explore` candidates. Compat note for 0.2.0: explore ids keep their format
  (`explore:<model>:<name>`, evidence `dead:explore:<model>.<name>`), so artifacts and dashboard
  anchors for repos without shared names are unchanged; where a name is shared, the second
  explore now appears with its own id, and its dashboard label is `model.explore`. IR caches
  written before this release are rebuilt on first use (the cache inputs now record the IR
  format).

- The dashboard's dependency graph no longer colours every explore green when no usage facts are
  loaded: explores render in a neutral "unknown" state (palette entry, legend swatch, note and
  UNKNOWN badge). With usage loaded, active/dead colouring is unchanged.
- `strata conductor status` and MCP `strata_conductor_status` share one parser; `active_slice` is null when absent instead of capturing prose.
- `strata validate --check-replay` no longer silently reads Strata's own fixture; without a replay file it fails with "pass --replay".

- A chart whose encoding names a column missing from the data (for example `strata chart line`
  on `month`/`revenue` data) used to render a blank chart and exit 0. `render_chart` now raises
  `InvalidInput` listing the missing and the available columns, so the CLI exits 1 and
  `strata_render_chart` returns `isError`. The column check covers single-view charts;
  layered, composite and transform specs are passed to Vega unchecked. Row-count channels
  (`aggregate: count`, field `*`) are skipped, and Vega field paths (`a.b`, `a[0]`, `a\.b`) are
  understood.

- `strata_list_orphans` / `strata query orphans` no longer accept `kind=explore|field`, which always
  returned an empty list (only orphan views are detected); `kind` is now `all|view` and other
  values are rejected with a clear error (#49).
- `strata validate`: the "Active slice file" check takes the first path token of the `Active slice:`
  line in `conductor/index.md`, so an annotated line (`path.md (review — PR open; ...)`) no longer
  fails as a missing file (#47).
- Test-only: the dashboard innerHTML escaping guardrail now scopes a `forEach`/`map` callback's index
  variable to that callback's body instead of the whole enclosing block, so an outer data-derived
  binding with the same name is no longer wrongly treated as safe (#31).

### Documentation

- `docs/reference.md` is now generated by `scripts/gen_reference.py [--check]` from the real CLI
  click tree and the MCP server's `list_tools()`; `tests/test_docs_consistency.py` fails when it
  is stale or when README tool counts disagree with introspection. The hand-kept command table in
  `docs/cli-guide.md` and the signature list in `src/strata_lookml/mcp/AGENTS.md` now link to it.

- Docs now match the code on four claims: `strata mcp` help and GOVERNANCE.md say 17 read-only
  tools plus `strata_render_chart` (writes HTML under `~/.strata/output/` or `/tmp/`), not "18
  read-only"; the Slack/Jira GitHub-secret rows are gone (delivery is not implemented, no workflow
  uses them); Conductor handoffs are described as a process convention, not an audit log; and
  `generate-schema` names the real prerequisite, `gcloud auth login` (the `bq` CLI uses gcloud's
  own credentials, not ADC). No behavior change.

## 0.1.9 - 2026-11-03 (prepared, never published; shipped in 0.2.0)

### Security

- `strata generate-schema` (and `scripts/generate_schema_facts.py`, which now shares its code)
  validates every project, dataset, and table identifier taken from LookML against an allowlist
  and skips + reports any that fail (e.g. names containing quotes, backticks, semicolons, or
  whitespace). Table names are now sent as a BigQuery query parameter (`IN UNNEST(@names)`),
  and each query runs with `--maximum_bytes_billed` and `--max_rows` (the `bq` default of 100
  rows had been truncating wide datasets).
- Looker OAuth (`strata auth login`): PKCE (S256) and a verified `state`; the redirect is
  captured by a one-shot `127.0.0.1` listener instead of a `--code` argument (removed —
  codes no longer land in shell history or the process list); `--no-browser` reads the pasted
  redirect URL from stdin. The flow now follows Looker's documented endpoints and parameters
  (`client_id` on `/auth`; JSON POST to `/api/token` on the API host, new `--api-url`).
  **BREAKING:** the default redirect URI is now `http://127.0.0.1:48765/oauth/callback` (it no
  longer shares the dashboard's port 8765) — update the OAuth client app's registered redirect
  URIs, or pass `--redirect-uri`. Not yet validated against a live Looker instance.
- Looker token handling: the token is bound to the origin that issued it and refused for any
  other `--looker-url`; HTTP redirects are not followed (so the `Authorization` header cannot be
  forwarded); expiry is checked before each request; the refresh token is no longer stored
  (Looker documents no refresh request). A token file without `looker_url` is refused; run
  `strata auth login` again.
- Token storage: written via an exclusive-create 0600 temp file and atomic rename; a missing
  token directory is created 0700 and `~/.strata` is kept 0700, while a custom `--token-path`
  in a directory shared with group/others is refused before the login starts. A
  group/world-accessible token file is now refused on read (POSIX) instead of warned about. `auth status` shows at most the last four characters;
  API errors no longer echo the response body. `auth logout` states that it is local-only.
- `strata mcp validate` checks the real token path (`~/.strata/tokens.json`), not
  `looker_token.json`.
- MCP server: an IR cache whose `built_at` is in the future (or unparseable) is rebuilt instead
  of being treated as fresh; `strata_render_chart` writes its path to stderr (stdout is the
  JSON-RPC channel) and requires an `.html` output path.
- `strata dashboard` binds `127.0.0.1` explicitly. `strata outputs` / `strata dashboard`
  report token and Looker API refusals as CLI errors instead of tracebacks.
- The LookML parser skips symlinks that resolve outside the repo root.
- Security docs (README, SECURITY.md, `docs/security-hardening.md`,
  `docs/enterprise-deployment.md`) now state exactly what Strata writes and where, which local
  ports it listens on, how the Looker OAuth client is registered and restricted (there is no
  read-only OAuth client mode in Looker), and how LookML/skill text is handled (returned to the
  model as data; never executed).

### Changed

- **BREAKING (Python importers only):** the import package is now `strata_lookml`; through 0.1.8
  it was `strata`. The unrelated PyPI projects `strata` and `strata-mcp` also ship a top-level
  `strata` package, so installing either beside `strata-lookml` overwrote files. Replace
  `import strata` / `from strata.x import y` with `strata_lookml`. The `strata`, `strata-mcp`
  and `strata-chart` commands, the MCP server name, and `~/.strata/` config are unchanged.
  No `strata` compatibility package ships, because it would recreate the collision.
  **Upgrading in an environment that also has `strata` or `strata-mcp`:** uninstalling 0.1.8
  removes the `strata/` files it shared with that package, so reinstall it afterwards
  (`pip install --force-reinstall --no-deps strata`).
  ([#45](https://github.com/G-Schumacher44/strata-oss/pull/45))
- Package metadata: SPDX `license = "Apache-2.0"` with `license-files` (PEP 639), keywords,
  more classifiers, and Documentation / Changelog project URLs.
- README: absolute links so it renders correctly on PyPI, Quick Start leads with
  `pipx install strata-lookml`, and a no-credentials path for your own LookML repo.
  ([#52](https://github.com/G-Schumacher44/strata-oss/pull/52))

### Added

- MCP Registry readiness: a `server.json` (registry name `io.github.G-Schumacher44/strata-oss`,
  PyPI package `strata-lookml`, stdio via `uvx`), the matching `mcp-name` token in the README,
  and a `strata-lookml` console script (same server as `strata-mcp`) so
  `uvx strata-lookml` resolves. ([#44](https://github.com/G-Schumacher44/strata-oss/pull/44))
- Every MCP tool now has a `title` and explicit `ToolAnnotations`: 17 are read-only;
  `strata_render_chart` is annotated as a destructive, idempotent writer (it writes, and may
  overwrite, one HTML file under `~/.strata/output` or `/tmp`). ([#44](https://github.com/G-Schumacher44/strata-oss/pull/44))
- Descriptions for the 8 MCP tools that reported an empty description in `tools/list`.
  ([#52](https://github.com/G-Schumacher44/strata-oss/pull/52))
- `strata-mcp --help` / `-h` prints usage and exits instead of starting the stdio server.
  ([#52](https://github.com/G-Schumacher44/strata-oss/pull/52))
- Release workflow publishes `server.json` to the official MCP Registry on the tag push via GitHub OIDC (after PyPI is live); no manual `mcp-publisher` step.

### Fixed

Ten correctness fixes, grouped by area ([#50](https://github.com/G-Schumacher44/strata-oss/pull/50)):

- PDT upstream SQL: backtick-quoted BigQuery tables are detected, including per-part quoting;
  `${view}` refs and backtick-quoted CTEs are no longer read as tables, and a per-part-quoted
  `sql_table_name` and the same PDT upstream resolve to one table node.
- Charts: `<` is escaped in chart HTML so data cannot close the script block.
- `strata query navigate`: the chart spec is built as data rather than a YAML template, the chart
  is written under the guarded output root (`~/.strata/output`), `dataset.table` anchors are
  classified as physical tables when the IR has them, and an exact `view.field` match wins over a
  same-named table (the brief flags `ambiguous_anchor`).
- `strata clean --repo` sweeps `__pycache__` under the repo, not the current directory.
- `load_ir` raises `FileNotFoundError` instead of creating an empty cache file, and opens the
  cache without ever creating it.
- ISO timestamps are compared as instants, with one shared, order-independent latest-timestamp
  rule.
- The source-line scan cache is cleared on every build.

Also:

- Dashboard: escape the remaining `innerHTML` sinks and harden the escaping guardrail
  ([#30](https://github.com/G-Schumacher44/strata-oss/pull/30)).
- Dashboard: evidence sentences, inlined L1 facts and deep links
  ([#28](https://github.com/G-Schumacher44/strata-oss/pull/28)); rich node detail, honest
  zombie vocabulary, live evidence links, graph layout and drift dedup
  ([#25](https://github.com/G-Schumacher44/strata-oss/pull/25)).
- An invalid `\]` escape in the dashboard HTML template (inside a JavaScript comment) raised a
  `SyntaxWarning` when the module was compiled, and a `SyntaxError` under `-W error`. The
  generated dashboard is byte-identical. ([#52](https://github.com/G-Schumacher44/strata-oss/pull/52))
- README naming note rewritten as bullets
  ([#24](https://github.com/G-Schumacher44/strata-oss/pull/24)).

## [0.1.8] - 2026-08-18

### Changed

- Migrated to the `mcp` 2.x SDK (`mcp.server.mcpserver.MCPServer`); dependency pinned to
  `mcp>=2,<3`. No tool behavior changed; all 18 tools register.
  ([#22](https://github.com/G-Schumacher44/strata-oss/pull/22))

## [0.1.7] - 2026-08-18

### Fixed

- PDT ledger status now reports a real `zombie` value (built PDTs whose every consumer is dead
  code); previously such PDTs showed as in use. Adds `zombie_pdt_count` to
  `strata_usage_summary`.
- MCP `initialize` reports Strata's own version in `serverInfo` instead of the SDK's.
- Docs corrected after a claim-by-claim docs-vs-code audit.
  ([#21](https://github.com/G-Schumacher44/strata-oss/pull/21))

## [0.1.6] - 2026-08-17

### Added

- Published to PyPI as `strata-lookml` with trusted publishing, plus a `.mcpb` bundle on each
  GitHub Release and install docs. ([#18](https://github.com/G-Schumacher44/strata-oss/pull/18))
- `strata_find_field` sets a `truncated` flag when results are capped
  ([#9](https://github.com/G-Schumacher44/strata-oss/pull/9), off-by-one fixed in
  [#13](https://github.com/G-Schumacher44/strata-oss/pull/13)).

### Fixed

- Path-traversal bypass in the `strata_render_chart` output allowlist
  ([#10](https://github.com/G-Schumacher44/strata-oss/pull/10)).
- README CI badge and Quick Start point at strata-oss
  ([#17](https://github.com/G-Schumacher44/strata-oss/pull/17)).

[Unreleased]: https://github.com/G-Schumacher44/strata-oss/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/G-Schumacher44/strata-oss/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/G-Schumacher44/strata-oss/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/G-Schumacher44/strata-oss/compare/v0.1.8...v0.2.0
[0.1.8]: https://github.com/G-Schumacher44/strata-oss/compare/v0.1.7...v0.1.8
[0.1.7]: https://github.com/G-Schumacher44/strata-oss/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/G-Schumacher44/strata-oss/releases/tag/v0.1.6
