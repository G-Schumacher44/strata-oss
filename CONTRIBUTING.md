# Contributing to Strata

Thanks for your interest. Strata is a deterministic LookML governance engine — preserving the deterministic core is the primary constraint on all contributions.

## Quick start

```bash
git clone --recurse-submodules https://github.com/G-Schumacher44/strata-oss.git
cd strata-oss
pip install -e ".[dev]"
pre-commit install
```

The `gcs_analytics` and `thelook` playgrounds are submodules. If you cloned without them, run
`git submodule update --init --recursive`.

## Core constraints

These are non-negotiable:

- **L0 and L1 must remain free of LLM/model calls.** The IR builder and enrichment pipeline are pure deterministic Python — no model calls, no external network calls.
- **CI must pass without live credentials.** Tests run against bundled fixture JSON. No live Looker, BigQuery, Slack, or Jira access required.
- **New verdicts or reports need evidence-backed tests.** If you add a new analysis result, add a test fixture that proves it fires correctly.
- **No secrets, generated outputs, or local token files in commits.** `~/.strata/tokens.json`, `output/`, `strata_ir.db`, and `.mcp.json` are all gitignored — keep it that way.

## Development workflow

### Linting and type checking

```bash
ruff check src/ tests/ scripts/
ruff format --check src/ tests/ scripts/
mypy src/strata_lookml --ignore-missing-imports
```

These are the commands CI runs. To fix what can be fixed automatically, run
`ruff check --fix src/ tests/ scripts/` and `ruff format src/ tests/ scripts/`.

### Running tests

```bash
pytest
```

### Running the full offline gate

Run both of these before opening a PR — both must exit 0:

```bash
strata check \
  --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json

strata check \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json
```

### Pre-commit hooks

`pre-commit install` wires ruff and mypy to run on every commit automatically.

### Claude Code

If you use Claude Code here, `.claude/` adds a check. It stops a commit, push or post that would
put a private detail in this public repository: a path on your computer, a key, a link to a Claude
session, or the name of one of your private repositories. It runs on your computer. To know those
names, it asks GitHub through your own `gh` sign-in and keeps them in `~/.cache` for a day.
Without `gh`, it looks up the repositories cloned beside this one and says that it may miss some.
There are two checks, and either one can stop a command.

It also stops text that it can't read before the command runs, like a PR body that another command
builds. Write the text to a file first, or run the two steps as separate commands.
When a command has loops, brackets, variables or a script in it, the whole command has to be free
of private details. Run the step that posts as a command of its own. The name and email on a commit
count too.
A reply to a review thread is a command of its own too, with its text in quotes or in a file. The hook shows the form.

To let through text that is fine here, add that exact text on its own line in `.public-text-allow`
at the root of the repo. The files in `.claude/` are copies. The maintainer keeps and tests the
originals, so please open an issue instead of editing them.

## PR process

1. Fork the repo and create a branch from `main`.
2. Make your changes, following the constraints above.
3. Run the lint and type checks, `pytest`, and both `strata check` invocations.
4. Open a PR and fill out the pull request template.
5. A maintainer will review. CI must be green before merge.

## Code style

- Ruff enforces formatting (line length 100) and a curated rule set — see `[tool.ruff]` in `pyproject.toml`.
- Mypy runs with `check_untyped_defs = true` — type new code.
- Write comments only when the *why* is non-obvious. No docstring walls.

## Testing with the bundled playgrounds

Three LookML repos with matching fixture JSON ship in `tests/`:

| Playground | Description |
|---|---|
| `enterprise_mono` | 19 models, 34 explores, cross-model extends, 3 legacy clusters |
| `gcs_analytics` | Gold/silver BQ layer, mixed active and legacy |
| `thelook` | Fork of Google's public, archived `looker-open-source/thelook` demo repo, extended with Strata playground files — structural baseline. Test fixture only (git submodule); not redistributed in the package, and no license to its upstream contents is claimed |

Fixture JSON in `tests/fixtures/` simulates Looker System Activity API responses so the full analysis stack runs offline. `enterprise_mono` and `gcs_analytics` are synthetic fixtures authored for Strata.

## Licensing of contributions

Contributions are submitted under the project's Apache-2.0 license (inbound = outbound, per
Apache-2.0 section 5). Sign off each commit with `git commit -s` to certify the
[Developer Certificate of Origin](https://developercertificate.org/).

Portions of this codebase were developed with AI coding assistants under the author's direction and review.

## Questions

Open a [Discussion](https://github.com/G-Schumacher44/strata-oss/discussions) for how-to questions or design ideas. Open an [Issue](https://github.com/G-Schumacher44/strata-oss/issues) for bugs or feature requests.

---

[← README](README.md) · [Docs index](docs/README.md) · [Original contributing notes](docs/CONTRIBUTING.md)
