# Getting started

How to install Strata, connect it to an AI client, set it up in your own LookML repo and, if you want
to, add live Looker data. For a first look in about a minute, start with the
[README](../README.md#try-it).

## Installation

```bash
# Run without installing (recommended). The CLI command is `strata`, which differs
# from the package name, so pass --from:
uvx --from strata-lookml strata --help

# Or install the CLI + MCP server persistently
pipx install strata-lookml
strata --help
```

`uvx strata-lookml` on its own starts the MCP server (the `strata-lookml` script is the same
entry point as `strata-mcp`).

Wire it into an MCP client — the server entry point is `strata-mcp`, resolved from the
`strata-lookml` distribution via `uvx --from strata-lookml strata-mcp`:

```json
{
  "mcpServers": {
    "strata": {
      "command": "uvx",
      "args": ["--from", "strata-lookml", "strata-mcp"],
      "env": { "STRATA_REPO_PATH": "/path/to/your/lookml" }
    }
  }
}
```

<p>
  <a href="cursor://anysphere.cursor-deeplink/mcp/install?name=strata&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJzdHJhdGEtbG9va21sIiwic3RyYXRhLW1jcCJdLCJlbnYiOnsiU1RSQVRBX1JFUE9fUEFUSCI6Ii9wYXRoL3RvL3lvdXIvbG9va21sIn19">
    <img src="https://img.shields.io/badge/Cursor-Add_MCP_Server-000000?style=flat-square&logo=cursor&logoColor=white" alt="Add strata MCP server to Cursor"/>
  </a>
  <a href="vscode:mcp/install?%7B%22name%22%3A%22strata%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22strata-lookml%22%2C%22strata-mcp%22%5D%2C%22env%22%3A%7B%22STRATA_REPO_PATH%22%3A%22%2Fpath%2Fto%2Fyour%2Flookml%22%7D%7D">
    <img src="https://img.shields.io/badge/VS_Code-Install_Server-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white" alt="Install strata MCP server in VS Code"/>
  </a>
</p>

**Claude Code:**

```bash
claude mcp add strata -e STRATA_REPO_PATH=/path/to/your/lookml -- uvx --from strata-lookml strata-mcp
```

**Claude Desktop:** add the JSON block above to `claude_desktop_config.json`, or use the `.mcpb` bundle below.

Both badges embed the same `uvx --from strata-lookml strata-mcp` config above; edit
`STRATA_REPO_PATH` to your repo after installing. The badges are editor deep links that work
from GitHub; PyPI strips `cursor://` and `vscode:` links, so the JSON block above is the
portable path. A prebuilt `.mcpb` bundle for one-click
install in Claude Desktop is attached to each [GitHub Release](https://github.com/G-Schumacher44/strata-oss/releases).

## Package and command names

- The tool is **Strata**. The PyPI package is [`strata-lookml`](https://pypi.org/project/strata-lookml/) — the PyPI names `strata` and `strata-mcp` belong to unrelated projects.
- The commands you type are unchanged: `strata`, `strata-mcp`, `strata-chart`.
- The Python import package is `strata_lookml`. Through 0.1.8 it was `strata`, the same top-level name the unrelated `strata` and `strata-mcp` wheels ship, so installing either beside it overwrote files. Only code that does `import strata` needs updating; the commands are unaffected.
- **Upgrading from 0.1.8 in an environment that also has the unrelated `strata` or `strata-mcp` package:** uninstalling 0.1.8 removes the `strata/` files they shared, so reinstall that package afterwards (`pip install --force-reinstall --no-deps strata`, or `strata-mcp`).
- **`pipx` users:** the unrelated `strata-mcp` package also installs a command named `strata`. If it's on your machine, pipx will not link Strata's `strata` over it.
- The `uvx` form above sidesteps this entirely — it runs in an ephemeral environment, so nothing collides.

## Set up your repo

```bash
# Install the CLI + MCP server
pipx install strata-lookml

# Bootstrap your repo — creates conductor/, .mcp.json, and config.
# --yes runs without prompts (scripts, agents, CI); --dry-run prints the plan first.
# Writes are all-or-nothing: a failure leaves the repo as it was.
strata bootstrap --repo /path/to/your/lookml --yes \
  --bq-project my-project --usage-fixture usage_facts.json --schema-fixture schema_facts.json

# Cloned this repo to try the bundled playgrounds? Fetch their submodules first:
git submodule update --init --recursive
```

Without `--yes`, bootstrap prompts and needs a terminal (otherwise it exits 2 before writing
anything). `strata mcp config --client claude` prints the same `.mcp.json` bootstrap writes.

Install with pipx before you run `strata bootstrap`: `.mcp.json` records the path of the
environment that ran it, and `uvx` runs from a cached environment that can be cleaned up later. If
you only use `uvx`, use the JSON block under [Installation](#installation) instead. `.mcp.json`
holds local paths, so do not commit it.

Wire your AI client (Claude Code, Cursor, Gemini). `.mcp.json` is written by bootstrap, or add it manually:

```json
{
  "mcpServers": {
    "strata": {
      "command": "strata-mcp",
      "env": { "STRATA_REPO_PATH": "/path/to/your/lookml" }
    }
  }
}
```

Verify everything is wired before opening your AI client:

```bash
STRATA_REPO_PATH=/path/to/your/lookml strata mcp validate
```

Live Looker enrichment is opt-in — start with offline fixtures, add `strata auth login` when ready.
See [Looker OAuth and Token Management](#looker-oauth-and-token-management).

## Your own repo, no credentials

Structural analysis needs only the `.lkml` files:

```bash
uvx --from strata-lookml strata query status  --repo /path/to/your/lookml   # parse + node counts
uvx --from strata-lookml strata query orphans --repo /path/to/your/lookml   # views no explore uses
uvx --from strata-lookml strata outputs       --repo /path/to/your/lookml --out strata-out   # JSON artifacts
```

Usage-based findings (zero-query explores, PDT cost) need usage facts: pass a fixture with
`--usage-fixture usage.json`, or run `strata auth login` and then
`strata outputs --repo /path/to/your/lookml --looker-url https://your.looker.instance` for live
enrichment. Logging in alone does not change what the `query` commands return.

### Live Looker data

Live mode reads at most 5,000 System Activity rows per query and stops with an error at that
limit, because a cut-off result makes used explores look unused. On a busy instance, use a shorter
`--days` window or a complete exported usage file.

## Try the bundled playgrounds

Three LookML repos and matching fixture JSON ship in the repo (not in the PyPI package).
Clone it and install in editable mode — this is also the contributor setup — to run the full
analysis stack offline in under a minute. The demo usage and dollar figures are made up:

```bash
git clone --recurse-submodules https://github.com/G-Schumacher44/strata-oss.git
cd strata-oss
pip install -e ".[dev]"
```

```bash
export STRATA_REPO_PATH=tests/lookml/enterprise_mono
export STRATA_USAGE_FIXTURE=tests/fixtures/enterprise_usage_facts.json
export STRATA_SCHEMA_FIXTURE=tests/fixtures/enterprise_schema_facts.json
```

```bash
$ strata check
Strata check passed (integrity 0, unresolved 0, dead-code 11, unused-pdt 0, zombie-pdt 2, drift 14).

$ strata query status
{
  "repo_path": ".../tests/lookml/enterprise_mono",
  "built_at": "...",
  "node_counts": {
    "connection": 3, "explore": 34, "field": 196, "include": 49,
    "model": 19, "pdt": 5, "physical_table": 12, "view": 20
  },
  "edge_count": 390,
  "cache_path": ""
}

$ strata outputs --out /tmp/strata-demo
{
  "catalog": "/tmp/strata-demo/catalog.json",
  "dead_code_register": "/tmp/strata-demo/dead_code_register.json",
  "pdt_ledger": "/tmp/strata-demo/pdt_ledger.json",
  "schema_drift": "/tmp/strata-demo/schema_drift.json",
  "usage_summary": "/tmp/strata-demo/usage_summary.json",
  "cleanup_roadmap": "/tmp/strata-demo/cleanup_roadmap.json",
  "migration_impact": "/tmp/strata-demo/migration_impact.json",
  "not_loaded": "/tmp/strata-demo/not_loaded.json",
  "validation_scope": "/tmp/strata-demo/validation_scope.json"
}

$ strata mcp validate
  repo:       .../tests/lookml/enterprise_mono  (from STRATA_REPO_PATH env)
  ✓ repo path: exists
  ✓ LookML parse: 338 nodes (3 connections, 34 explores, 196 fields, 49 includes, 19 models, 5 pdts, 12 physical_tables, 20 views)
  ~ IR cache: not built yet
    The server builds it on start; `strata build` pre-warms it.
  ✓ skills: 15 found
  ✓ chart templates: 4 found
  ✓ usage facts: tests/fixtures/enterprise_usage_facts.json
  ✓ schema facts: tests/fixtures/enterprise_schema_facts.json
  ✓ fixture enrichment: configured facts enrich the graph
  ~ BQ project: not set (gcloud default will be used)
    set bq_project in ~/.strata/config.json for 2-part table names
  ~ Looker token: missing
    Only needed for --looker-url; `strata auth login` creates it.

MCP server is ready.
```

All three included playgrounds (`enterprise_mono`, `gcs_analytics`, `thelook`) have matching
usage and schema fixture JSON in `tests/fixtures/` — swap `--repo` and `--*-fixture` to run
against any of them. See [Fixture provenance](./testing.md#the-playgrounds) for where each playground comes from.

## Looker OAuth and token management

All 19 tools (18 read-only, 1 sandboxed chart renderer) work fully offline against the local
IR cache. Live Looker enrichment is opt-in:

```bash
strata auth login --looker-url https://your-instance.looker.com
strata auth status
```

`strata auth login` runs the OAuth authorization-code flow with PKCE (S256) and a verified
`state`, capturing the redirect on a one-shot `127.0.0.1` listener (default redirect URI
`http://127.0.0.1:48765/oauth/callback`, which a Looker admin registers on the OAuth client app;
`--no-browser` reads the pasted redirect URL from stdin instead). Implemented from Looker's
[OAuth guide](https://docs.cloud.google.com/looker/docs/api-cors); **not yet validated against a
live Looker instance.**

The access token is stored at `~/.strata/tokens.json`: file 0600, directory 0700 (POSIX; a custom
`--token-path` must already be in a private directory). It is
refused on read if group/world accessible, checked for expiry before each request, and sent only
to the Looker origin that issued it. Looker URLs must be `https://` (`http://` is accepted only
for `localhost`/`127.0.0.1`), and requests do not follow redirects. The MCP tools never read the
token. `strata auth logout` deletes the local copy only — revocation is done by a Looker admin.
Full model: [`security-hardening.md`](./security-hardening.md).

For enterprise: identity and access, OIDC for GitHub Actions, and Google Workspace IAM path in
[`enterprise-deployment.md`](./enterprise-deployment.md).

---

[← Strata README](../README.md) · [Docs index](./README.md)
