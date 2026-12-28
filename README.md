# Strata — Agentic BI Toolkit for Looker and BigQuery

[![PyPI](https://img.shields.io/pypi/v/strata-lookml)](https://pypi.org/project/strata-lookml/)
[![CI](https://github.com/G-Schumacher44/strata-oss/actions/workflows/strata-ci.yml/badge.svg?branch=main)](https://github.com/G-Schumacher44/strata-oss/actions/workflows/strata-ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/G-Schumacher44/strata-oss/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.11.4%2B-blue.svg)](https://www.python.org/)

Strata reads your LookML repo and shows what is safe to clean up and what a change would break. It
finds explores nobody queries, derived tables that rebuild for no one, and fields that point at
warehouse columns that are gone. Every finding comes with its file and the evidence behind it.

It runs on your own machine as a command line tool, a CI check, a local web page and an MCP server
for AI clients. You can start without a Looker login. Strata never edits your LookML and never calls
a model.

![Strata checking a demo LookML repo in the terminal, then showing the same findings in the browser](https://raw.githubusercontent.com/G-Schumacher44/strata-oss/main/docs/assets/strata-demo.gif)

The demo repo, its usage and its dollar figures are made up.

## Try it

You need [uv](https://docs.astral.sh/uv/) and git. This runs the demo above:

```bash
git clone https://github.com/G-Schumacher44/strata-oss.git && cd strata-oss
export STRATA_REPO_PATH=tests/lookml/enterprise_mono
export STRATA_USAGE_FIXTURE=tests/fixtures/enterprise_usage_facts.json
export STRATA_SCHEMA_FIXTURE=tests/fixtures/enterprise_schema_facts.json

uvx --from strata-lookml strata check       # the summary, and the CI gate
uvx --from strata-lookml strata findings    # every finding, with file and line
uvx --from strata-lookml strata workbench   # the same findings in your browser
```

Then point it at your own LookML. This needs only the files, and lists the views no explore uses:

```bash
uvx --from strata-lookml strata query orphans --repo /path/to/your/lookml
```

To keep it installed, run `pipx install strata-lookml`. The package is `strata-lookml` because
`strata` on PyPI is an unrelated project. The command is `strata`.

## What it answers

| Question | Command | Needs |
|---|---|---|
| Which explores and views does nobody use? | `strata findings --category dead-code` | Usage facts |
| Which derived tables (PDTs) rebuild for no one, and at what cost? | `strata findings --category zombie-pdt` | Usage facts |
| Which fields point at a column that is gone? | `strata findings --category drift` | Schema facts |
| What breaks if this table changes? | `strata query impact TABLE` | LookML only |
| What does my branch add or fix? | `strata diff main` | LookML, plus facts for the rows above |

On the demo repo that is 6 dead explores, 5 views only those explores read, 2 PDTs with an estimated
$63,750 of rebuilds in 30 days, and 14 fields on missing columns.

**Usage facts** are query counts and PDT builds, from a JSON export or live from Looker. **Schema
facts** are your warehouse's column list; `strata generate-schema` pulls it from BigQuery. Both
formats are in the [runbook](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/runbook.md#usage-facts-format).
A check with no facts says "not checked", never "clean".

## Use it with an AI client

Strata gives any MCP client 19 tools (18 read-only, one that writes chart files) and 15 domain skills,
which are step-by-step procedures for jobs like tracing a ticket to the right view.

```bash
claude mcp add strata -e STRATA_REPO_PATH=/path/to/your/lookml -- uvx --from strata-lookml strata-mcp
```

For Cursor, VS Code, Claude Desktop and others, see
[Getting started](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/getting-started.md#installation).

## Use it in CI

```bash
strata check --repo . --schema-fixture schema_facts.json --fail-on drift
```

By default the check fails only when the LookML is missing or broken. `--fail-on` adds the findings you
choose. On an older repo, record today's findings as a baseline and fail only on new ones. See
[Strata in CI](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/ci.md).

## Before you rely on it

- **Your files:** Strata never changes `.lkml` files. The local files it does write are
  [all listed](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/security-hardening.md#what-strata-reads-and-writes).
- **Network:** it goes online only when you ask for live Looker data or a BigQuery schema.
- **Live Looker login:** built from Looker's guide but not yet tested against a live instance. Until it
  is, give Strata a usage file.
- **Costs:** estimates at a fixed $5 per TB scanned. Check them against your own BigQuery price.
- **Dead code:** only as complete as the usage facts you give it, so confirm with the owners before you delete.

## Docs

| | |
|---|---|
| [Getting started](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/getting-started.md) | Install, connect an AI client, set up your repo, add live Looker data |
| [How it works](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/how-it-works.md) | What each analysis finds, the pipeline, how it fits with other tools |
| [Workbench](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/workbench.md) | Work through findings in the browser or the terminal |
| [Strata in CI](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/ci.md) | The gate, baselines, branch diffs |
| [MCP tools and skills](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/mcp-and-skills.md) | All 19 tools, all 15 skills, token costs |
| [CLI guide](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/cli-guide.md) | Commands, settings, output files, exit codes |
| [Security](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/security-hardening.md) | What Strata reads and writes, tokens, network use |
| [All docs](https://github.com/G-Schumacher44/strata-oss/blob/main/docs/README.md) | Runbook, charts, testing, enterprise deployment |

Contributions are welcome: start with [CONTRIBUTING.md](https://github.com/G-Schumacher44/strata-oss/blob/main/CONTRIBUTING.md).

## License

[Apache 2.0](https://github.com/G-Schumacher44/strata-oss/blob/main/LICENSE) — © 2026 Garrett Schumacher

Third-party JavaScript libraries vendored for offline report rendering are listed, with their licenses, in [`THIRD_PARTY_NOTICES`](https://github.com/G-Schumacher44/strata-oss/blob/main/THIRD_PARTY_NOTICES).

Strata is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Google, Looker, Anthropic, Cursor, Microsoft, or the Model Context Protocol project. Looker, LookML, BigQuery, Claude, Cursor, VS Code and other names are trademarks of their respective owners and are used here only to describe compatibility.

Portions of this codebase were developed with AI coding assistants under the author's direction and review.

<!-- mcp-name: io.github.G-Schumacher44/strata-oss -->
