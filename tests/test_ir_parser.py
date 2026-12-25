from pathlib import Path

import pytest

from strata_lookml.ir.parser import parse_file, parse_repo

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_simple_view():
    parsed = parse_file(FIXTURES / "simple.view.lkml", FIXTURES)

    assert parsed.file_type == "view"
    view = parsed.declarations[0]
    assert view.kind == "view"
    assert view.name == "simple"
    assert view.body["sql_table_name"] == "analytics.simple"
    assert view.body["dimension"][0]["sql"] == "${TABLE}.id"
    assert view.body["dimension"][0]["tags"] == ["core"]


def test_parse_model_explores_and_joins():
    parsed = parse_file(FIXTURES / "test_model.model.lkml", FIXTURES)

    assert parsed.file_type == "model"
    assert parsed.properties["connection"] == "analytics_readonly"
    assert parsed.properties["include"] == ["*.view.lkml"]
    explores = {declaration.name: declaration for declaration in parsed.declarations}
    assert explores["customer"].body["from"] == "customer_extended"
    assert explores["customer"].body["join"][0]["name"] == "chain_final"
    assert (
        explores["customer"].body["join"][0]["sql_on"]
        == "${customer_extended.id} = ${chain_final.id}"
    )


def test_parse_repo_reads_all_synthetic_fixtures():
    parsed = parse_repo(FIXTURES)

    assert len(parsed) == 10
    names = {declaration.name for file in parsed for declaration in file.declarations}
    assert {
        "base_customer",
        "customer_extended",
        "chain_final",
        "refined_customer",
        "pdt_orders",
    } <= names


def _view_body(tmp_path, text):
    (tmp_path / "v.view.lkml").write_text(text, encoding="utf-8")
    return parse_file(tmp_path / "v.view.lkml", tmp_path).declarations[0].body


@pytest.mark.parametrize(
    ("block", "expected"),
    [
        (
            "{ type: string sql: ${TABLE}.sku ;; }",
            {"name": "sku", "type": "string", "sql": "${TABLE}.sku"},
        ),
        ("{ type: yesno hidden: yes }", {"name": "sku", "type": "yesno", "hidden": "yes"}),
        ('{ hidden: yes label: "SKU" }', {"name": "sku", "hidden": "yes", "label": "SKU"}),
        (
            "{\n type: number # surrogate: { key }\n hidden: yes\n}",
            {"name": "sku", "type": "number", "hidden": "yes"},
        ),
        ("{type:string}", {"name": "sku", "type": "string"}),
        ("{ type: string ;; hidden: no }", {"name": "sku", "type": "string", "hidden": "no"}),
    ],
)
def test_an_unquoted_value_is_one_word(tmp_path, block, expected):
    body = _view_body(tmp_path, f"view: v {{\n  dimension: sku {block}\n}}\n")

    assert body["dimension"] == [expected]


def test_comments_inside_a_list_are_skipped(tmp_path):
    body = _view_body(
        tmp_path,
        "view: v {\n  extends: [p1, # keep\n    p2]\n"
        "  set: s { fields: [\n    a,\n    # isn't needed: old_field\n    b # last\n  ] }\n"
        '  dimension: d { tags: ["#1", "x"] }\n}\n',
    )

    assert body["extends"] == ["p1", "p2"]
    assert body["set"]["fields"] == ["a", "b"]
    assert body["dimension"][0]["tags"] == ["#1", "x"]


def test_expression_custom_filter_runs_to_its_terminator(tmp_path):
    body = _view_body(
        tmp_path,
        "view: v {\n  derived_table: {\n    explore_source: o {\n      column: id {}\n"
        "      expression_custom_filter: ${o.id} > 1 ;;\n    }\n  }\n}\n",
    )

    source = body["derived_table"]["explore_source"]
    assert source["expression_custom_filter"] == "${o.id} > 1"


def test_parse_repo_keeps_going_past_an_unreadable_file(tmp_path):
    (tmp_path / "bad.view.lkml").write_text('view: bad {\n  label: "never closed\n}\n')
    (tmp_path / "latin.view.lkml").write_bytes(b'view: latin { label: "caf\xe9" }\n')
    (tmp_path / "ok.view.lkml").write_text("view: ok {}\n")

    parsed = {p.path: p for p in parse_repo(tmp_path)}

    assert (parsed["bad.view.lkml"].error, parsed["bad.view.lkml"].error_line) == (
        "unterminated string",
        2,
    )
    assert parsed["latin.view.lkml"].error == "not UTF-8 text"
    assert parsed["bad.view.lkml"].declarations == []
    assert parsed["ok.view.lkml"].error is None
    assert [d.name for d in parsed["ok.view.lkml"].declarations] == ["ok"]


@pytest.mark.parametrize(
    "text",
    [
        'view: v\n{\n  dimension: d # why\n  {\n    label:\n      "D"\n    type: # note\n      string\n  }\n}\n',
        'view: v { dimension: d { label: "D" type: string } }',
    ],
)
def test_a_value_or_a_block_may_start_on_a_later_line(tmp_path, text):
    assert _view_body(tmp_path, text)["dimension"] == [
        {"name": "d", "label": "D", "type": "string"}
    ]


def test_a_property_without_a_value_does_not_take_the_next_one(tmp_path):
    body = _view_body(
        tmp_path, "view: v {\n  dimension: d {\n    label:\n    type: string\n  }\n}\n"
    )

    assert body["dimension"] == [{"name": "d", "label": "", "type": "string"}]


@pytest.mark.parametrize(
    ("text", "error", "line"),
    [
        ("explore: a {}\n}\nexplore: b {}\n", "'}' closes nothing", 2),
        ("view: a {\n  dimension: x { type: string\n}\nview: b {}\n", "'{' is never closed", 1),
        ("view: a {\n  sql_table_name: s.a\n}\n", "sql_table_name has no closing ;;", 2),
    ],
)
def test_a_file_that_would_lose_content_is_unreadable(tmp_path, text, error, line):
    (tmp_path / "v.view.lkml").write_text(text, encoding="utf-8")

    parsed = parse_repo(tmp_path)[0]

    assert (parsed.error, parsed.error_line) == (error, line)
