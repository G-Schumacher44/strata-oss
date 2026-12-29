import importlib.util
import re
import tomllib
from pathlib import Path

from strata_lookml.cli.main import strata_cli

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
MCP_DOC = REPO_ROOT / "docs" / "mcp-and-skills.md"
CLI_GUIDE = REPO_ROOT / "docs" / "cli-guide.md"
SERVER = REPO_ROOT / "src" / "strata_lookml" / "mcp" / "server.py"
SKILLS_DIR = REPO_ROOT / "src" / "strata_lookml" / "skills"
REFERENCE = REPO_ROOT / "docs" / "reference.md"


def _load_gen_reference():
    spec = importlib.util.spec_from_file_location(
        "gen_reference", REPO_ROOT / "scripts" / "gen_reference.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tool_table_matches_registered_mcp_tools():
    server_text = SERVER.read_text(encoding="utf-8")
    registered = {
        match.group(1)
        for match in re.finditer(r"@server\.tool\([^\n]*\)\s+def\s+(strata_[a-z_]+)\(", server_text)
    }

    doc_text = MCP_DOC.read_text(encoding="utf-8")
    documented = {
        match.group(1)
        for match in re.finditer(r"^\| `(strata_[a-z_]+)` \|", doc_text, re.MULTILINE)
    }

    assert documented == registered


def test_mcp_doc_lists_all_bundled_skills():
    doc_text = MCP_DOC.read_text(encoding="utf-8")
    skill_names = {path.parent.name for path in SKILLS_DIR.rglob("SKILL.md")}

    missing = sorted(name for name in skill_names if name not in doc_text)

    assert len(skill_names) == 15
    assert missing == []


def test_domain_skills_count_matches_filesystem():
    readme_text = README.read_text(encoding="utf-8")
    doc_text = MCP_DOC.read_text(encoding="utf-8")
    skill_count = len({path.parent.name for path in SKILLS_DIR.rglob("SKILL.md")})

    mentions = re.findall(r"(\d+)\s+domain skills", readme_text + doc_text)
    assert mentions, "expected at least one 'N domain skills' phrase"
    stale = [n for n in mentions if int(n) != skill_count]
    assert stale == [], (
        f"README or docs/mcp-and-skills.md says {stale} domain skills but the filesystem has {skill_count} "
        f"(src/strata_lookml/skills/**/SKILL.md)"
    )


def test_cli_guide_table_matches_top_level_commands():
    guide_text = CLI_GUIDE.read_text(encoding="utf-8")
    cli_section = guide_text.split("## Command Summary", 1)[1].split("\n---", 1)[0]
    documented = {
        match.group(1)
        for match in re.finditer(r"^\| `strata ([a-z-]+)` \|", cli_section, re.MULTILINE)
    }

    # Hidden commands (e.g. internal helpers) are intentionally undocumented.
    visible = {name for name, cmd in strata_cli.commands.items() if not cmd.hidden}
    assert documented == visible


def test_reference_is_current():
    generated = _load_gen_reference().render()
    assert REFERENCE.read_text(encoding="utf-8") == generated, (
        "docs/reference.md is stale: run `python scripts/gen_reference.py` and commit the result"
    )


def test_readme_and_mcp_doc_counts_match_introspection():
    counts = _load_gen_reference().counts()
    readme_text = README.read_text(encoding="utf-8") + MCP_DOC.read_text(encoding="utf-8")

    tool_mentions = re.findall(r"(\d+) (?:(?:MCP|analysis) )?tools", readme_text)
    read_only_mentions = re.findall(r"(\d+) read-only", readme_text)
    assert tool_mentions, "expected at least one 'N tools' phrase in README"
    assert read_only_mentions, "expected at least one 'N read-only' phrase in README"
    assert [n for n in tool_mentions if int(n) != counts["tools"]] == []
    assert [n for n in read_only_mentions if int(n) != counts["read_only"]] == []


def test_agent_facing_docs_do_not_contain_stale_counts():
    checked = [
        README,
        MCP_DOC,
        REPO_ROOT / "docs" / "getting-started.md",
        REPO_ROOT / "tests" / "README.md",
        REPO_ROOT / "src" / "strata_lookml" / "skills" / "governance" / "strata_workflow.md",
    ]
    stale_phrases = [
        "skills: 13 found",
        "skills: 14 found",
        "All 13 skills",
        "All 14 skills",
        "All 15 MCP tools",
        "All 10 tools",
        "13 commands",
        "14 commands",
    ]

    hits = []
    for path in checked:
        text = path.read_text(encoding="utf-8")
        hits.extend(
            f"{path.relative_to(REPO_ROOT)}: {phrase}" for phrase in stale_phrases if phrase in text
        )

    assert hits == []


def test_security_policy_lists_the_current_minor_version():
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    minor = ".".join(project["version"].split(".")[:2])
    policy = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")

    assert f"| {minor}.x (latest) | Yes |" in policy
    assert f"| < {minor} | No" in policy


def test_tool_and_command_counts_elsewhere():
    counts = _load_gen_reference().counts()
    tools, read_only = counts["tools"], counts["read_only"]
    cli_help = " ".join((strata_cli.commands["mcp"].help or "").split())
    manifest = (REPO_ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8")
    visible = [cmd for cmd in strata_cli.commands.values() if not cmd.hidden]

    assert f"{tools} LookML tools over stdio: {read_only} read-only" in cli_help
    assert f"{tools} tools ({read_only} read-only" in manifest
    assert f"\n{len(visible)} commands. " in CLI_GUIDE.read_text(encoding="utf-8")


def _heading_anchors(path: Path) -> set[str]:
    """The `#anchor` GitHub gives each heading of a Markdown file."""
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    headings = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in headings}


def test_local_doc_links_resolve():
    """Links from the README and docs/ to this repo point at a file, and a heading, that exist."""
    base = "https://github.com/G-Schumacher44/strata-oss/blob/main/"
    raw = "https://raw.githubusercontent.com/G-Schumacher44/strata-oss/main/"
    broken = []
    for page in [README, *sorted((REPO_ROOT / "docs").glob("*.md"))]:
        text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
        for link in re.findall(r"\]\(([^)\s]+)[^)]*\)|src=\"([^\"]+)\"", text):
            target, _, anchor = (link[0] or link[1]).partition("#")
            if target.startswith((base, raw)):
                path = REPO_ROOT / target.removeprefix(base).removeprefix(raw)
            elif re.match(r"[a-z]+:", target):
                continue
            else:
                path = page.parent / target if target else page
            missing = not path.exists()
            if not missing and anchor and path.suffix == ".md":
                missing = anchor not in _heading_anchors(path)
            if missing:
                broken.append(f"{page.name}: {link[0] or link[1]}")
    assert broken == []
