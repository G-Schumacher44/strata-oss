# Contributing

Strata changes should preserve the deterministic core:

- L0 and L1 must remain free of LLM/model calls.
- Ordinary CI must pass without live Looker, BigQuery, Slack, or Jira access.
- New verdicts or reports need evidence-backed tests.
- Do not commit secrets, generated outputs, local token files, or organization
  specific fixtures.

Run before opening a PR (`gcs_analytics` is a submodule, so fetch it first with
`git submodule update --init --recursive`):

```bash
python -m pytest   # includes tests/test_scenarios.py, the playground scenario assertions

strata check \
  --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json

strata check \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json
```

Licensing of contributions (Apache-2.0 inbound = outbound, DCO sign-off via `git commit -s`) is described in the root [CONTRIBUTING.md](../CONTRIBUTING.md#licensing-of-contributions).

---

[← Strata README](../README.md) · [Docs index](./README.md)
