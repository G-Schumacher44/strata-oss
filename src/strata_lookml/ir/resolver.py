"""Resolve LookML extends/refinement chains into a trustworthy IR graph."""

from __future__ import annotations

import copy
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import networkx as nx

from strata_lookml.ir.includes import files_by_model
from strata_lookml.ir.lineage import Lineage, explore_sources, is_sql_table_ref, sql_table_refs
from strata_lookml.ir.types import IREdge, IRGraph, IRNode, explore_id

FIELD_KEYS = ("dimension_group", "dimension", "measure", "filter", "parameter")
# Where a derived table keeps the SQL it runs; `sql_step` sits in a `create_process` block.
_DERIVED_SQL_KEYS = ("sql", "sql_create", "sql_step")
_FUNCTION_FROM = re.compile(
    r"\b(?:extract|trim|substring)\s*\((?:[^()]|\([^()]*\))*?\bfrom\b", re.IGNORECASE
)
# A SQL Server table hint after a table name: `(NOLOCK)`, `(UPDLOCK, INDEX(ix))`.
_TABLE_HINT = re.compile(
    r"\s*\(\s*(?:\w+lockx?|readpast|serializable|repeatableread|snapshot"
    r"|read(?:un)?committed|noexpand|forceseek|forcescan|index)\b(?:[^()]|\([^()]*\))*\)",
    re.IGNORECASE,
)


class ResolutionError(ValueError):
    """Raised for unrecoverable resolution setup errors."""


def resolve_graph(raw_graph: IRGraph) -> IRGraph:
    """Resolve parsed LookML into a canonical graph."""

    parsed_files = raw_graph.metadata.get("parsed_files", [])
    resolved = IRGraph(
        repo_path=raw_graph.repo_path,
        built_at=datetime.now(UTC).isoformat(),
        cache_path=raw_graph.cache_path,
        metadata={"resolution_errors": _parse_errors(parsed_files), "orphans": []},
    )
    models = _collect_models(parsed_files)
    view_defs, view_refinements = _collect_declarations(parsed_files, "view")

    resolved_views = _resolve_named_objects(view_defs, view_refinements, "view")
    resolved_explores = _resolve_explores(parsed_files)
    resolved.metadata["resolution_errors"].extend(resolved_views.errors)
    resolved.metadata["resolution_errors"].extend(resolved_explores.errors)

    _emit_models(resolved, models)
    _emit_views(resolved, resolved_views.objects)
    _emit_explores(resolved, models, resolved_explores.objects)
    _emit_view_uses(resolved)
    resolved.metadata["used_by_imported"] = _uses_by_imported(resolved, parsed_files)
    _mark_orphans(resolved)
    _record_unresolved(resolved, parsed_files)
    return resolved


def build_resolved_graph(repo_path: str | Path) -> IRGraph:
    from strata_lookml.ir.builder import build_repo_graph
    from strata_lookml.ir.source_lines import attach_source_lines

    graph = resolve_graph(build_repo_graph(repo_path))
    attach_source_lines(graph)
    return graph


def _parse_errors(parsed_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One error per file the parser could not read: its content is missing from the graph."""
    return [
        {
            "kind": "file",
            "type": "parse_error",
            "name": str(parsed["path"]),
            "source_file": str(parsed["path"]),
            "source_line": parsed.get("error_line"),
            "detail": parsed["error"],
        }
        for parsed in parsed_files
        if parsed.get("error")
    ]


class _ResolvedSet:
    def __init__(self, objects: dict[str, dict[str, Any]], errors: list[dict[str, Any]]) -> None:
        self.objects = objects
        self.errors = errors


def _collect_models(parsed_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    for parsed in parsed_files:
        if parsed.get("file_type") != "model":
            continue
        models.append(
            {
                "name": _model_name(parsed),
                "source_file": str(parsed["path"]),
                "properties": parsed.get("properties", {}),
            }
        )
    return models


def _collect_declarations(
    parsed_files: list[dict[str, Any]], kind: str, model: str | None = None
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """(definitions, refinements) by name. `model` is the model the files are read for; without
    it a declaration belongs to the model file it is in, or to none."""
    definitions: dict[str, dict[str, Any]] = {}
    refinements: dict[str, list[dict[str, Any]]] = {}
    for parsed in parsed_files:
        model_name = model or ""
        if model is None and parsed.get("file_type") == "model":
            model_name = _model_name(parsed)
        for declaration in parsed.get("declarations", []):
            if declaration.get("kind") != kind:
                continue
            name = str(declaration["name"])
            record = {
                "name": name,
                "kind": kind,
                "model": model_name,
                "source_file": declaration["source_file"],
                "body": copy.deepcopy(declaration.get("body", {})),
                "refinement": bool(declaration.get("refinement")),
            }
            if record["refinement"]:
                refinements.setdefault(name, []).append(record)
            elif name not in definitions:
                definitions[name] = record
            else:
                refinements.setdefault(name, []).append(record)
    return definitions, refinements


def _resolve_explores(parsed_files: list[dict[str, Any]]) -> _ResolvedSet:
    """Resolve explores per model; the result is keyed by explore node id.

    Looker names an explore `model.explore`, so two models may each declare `orders` and
    those are two explores (N9: keyed by name alone, the second became a refinement of the
    first). Each model resolves, in its own namespace, the explores in its model file and in
    every file it includes, with their extends and refinements. An explore in a file two
    models include is therefore two explores, as in Looker, and a refinement reaches only the
    models that include its file.

    An explore in a file no model includes belongs to no model: it stays one model-less node,
    and a refinement in such a file applies to every explore of its name. For an `extends`
    base a model does not see, a model falls back to any non-model file, then to the one other
    model whose file defines it (cross-model extends, which thelook and enterprise_mono
    exercise); a base two other models define is ambiguous and stays a missing extends target.
    Each namespace resolves only its own explores and the ancestors they reach, so a fallback
    explore it never extends cannot add a resolution error.
    """
    by_path = {str(parsed["path"]): parsed for parsed in parsed_files}
    by_model: dict[str, list[dict[str, Any]]] = {}
    seen_by_model: dict[str, dict[str, dict[str, Any]]] = {}
    included: set[str] = set()
    for model_path, reached in files_by_model(parsed_files).items():
        model = _model_name(by_path[model_path])
        by_model.setdefault(model, []).append(by_path[model_path])
        seen_by_model.setdefault(model, {}).update((path, by_path[path]) for path in reached)
        included.update(reached)

    shared = [parsed for parsed in parsed_files if parsed.get("file_type") != "model"]
    shared_defs, _ = _collect_declarations(shared, "explore")
    loose_defs, loose_refs = _collect_declarations(
        [parsed for parsed in shared if str(parsed["path"]) not in included], "explore"
    )
    scopes: dict[str, tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]] = {}
    owners: dict[str, list[str]] = {}
    for model, files in sorted(by_model.items()):
        # Included files first: the model file's own declarations are applied on top of them.
        defs, refs = _collect_declarations(
            [*seen_by_model[model].values(), *files], "explore", model
        )
        for name in sorted((set(refs) - set(defs)) & set(loose_defs)):
            # Refines an explore from a file no model includes, not one this model has.
            loose_refs.setdefault(name, []).extend(refs.pop(name))
        scopes[model] = (defs, refs)
        for name in _collect_declarations(files, "explore")[0]:
            owners.setdefault(name, []).append(model)

    objects: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    seen_errors: set[tuple[Any, ...]] = set()

    def resolve_scope(model: str, defs: dict[str, dict[str, Any]], refs: dict[str, Any]) -> None:
        """Resolve one namespace's own explores (`defs`) against its fallback layers."""
        # Another model's explore, as an extends base: its own refinements, plus any this
        # namespace declares for it (they never reach the other model's node). A name two
        # other models define is ambiguous and is left out.
        layers = [
            (
                {name: scopes[others[0]][0][name]},
                {name: scopes[others[0]][1].get(name, []) + refs.get(name, [])},
            )
            for name, models in sorted(owners.items())
            if len(others := [m for m in models if m != model]) == 1
        ]
        scope_defs: dict[str, dict[str, Any]] = {}
        scope_refs: dict[str, list[dict[str, Any]]] = {}
        # Later layers win: another model's explore < a shared one < this namespace's own.
        for layer_defs, layer_refs in [*layers, (shared_defs, {}), (defs, refs)]:
            for name, record in layer_defs.items():
                scope_defs[name] = record
                scope_refs[name] = loose_refs.get(name, []) + layer_refs.get(name, [])
        result = _resolve_named_objects(scope_defs, scope_refs, "explore", roots=set(defs))
        for name, obj in result.objects.items():
            if name in defs:
                objects[explore_id(model, name)] = obj
        for error in result.errors:
            # A chain through a shared or another model's explore is found again per namespace.
            key = (
                error["type"],
                error.get("name"),
                error.get("extended_by"),
                tuple(sorted(error.get("chain", []))),
            )
            if key not in seen_errors:
                seen_errors.add(key)
                errors.append(error)

    # The explores of no model resolve like a model's, with "" as their model: any explore
    # exactly one model defines can be an extends base.
    resolve_scope("", loose_defs, {})
    for model, (defs, refs) in scopes.items():
        resolve_scope(model, defs, refs)
    # Emitted by name, then model: deterministic, and every same-named explore side by side.
    ordered = sorted(objects.items(), key=lambda item: (item[1]["name"], item[1]["model"]))
    return _ResolvedSet(dict(ordered), errors)


def _model_name(parsed: dict[str, Any]) -> str:
    return Path(str(parsed["path"])).name.replace(".model.lkml", "")


def _resolve_named_objects(
    definitions: dict[str, dict[str, Any]],
    refinements: dict[str, list[dict[str, Any]]],
    kind: str,
    roots: set[str] | None = None,
) -> _ResolvedSet:
    """Resolve every definition, or only `roots` and the ancestors they extend: a fallback
    definition nothing in `roots` reaches is neither resolved nor reported."""
    extends_graph = nx.DiGraph()
    for name, record in definitions.items():
        extends_graph.add_node(name)
        for base in _extends(record, refinements.get(name, [])):
            extends_graph.add_edge(base, name)
    if roots is not None:
        reached = set(roots).union(*(nx.ancestors(extends_graph, root) for root in roots))
        extends_graph = extends_graph.subgraph(reached).copy()

    errors: list[dict[str, Any]] = []
    try:
        cycles = list(nx.simple_cycles(extends_graph))
    except nx.NetworkXException:
        cycles = []
    if cycles:
        for cycle in cycles:
            errors.append({"kind": kind, "type": "extends_cycle", "chain": cycle})

    resolved: dict[str, dict[str, Any]] = {}
    resolving: list[str] = []  # the DFS stack, in order, so a cycle hit can name only its members

    def resolve_one(name: str) -> dict[str, Any]:
        if name in resolved:
            return copy.deepcopy(resolved[name])
        if name in resolving:
            cycle = resolving[resolving.index(name) :]
            errors.append({"kind": kind, "type": "extends_cycle", "chain": cycle})
            return _empty_object(name, kind)
        record = definitions.get(name)
        if record is None:
            error = {"kind": kind, "type": "missing_extends_target", "name": name}
            if resolving:
                child = definitions[resolving[-1]]
                by = (
                    f"view:{child['name']}"
                    if kind == "view"
                    else explore_id(child["model"], child["name"])
                )
                error |= {"extended_by": by, "source_file": child["source_file"]}
            errors.append(error)
            return _empty_object(name, kind)

        resolving.append(name)
        body: dict[str, Any] = {}
        chain: list[str] = []
        bases = _extends(record, refinements.get(name, []))
        for base_name in bases:
            parent = resolve_one(base_name)
            body = _merge_body(body, parent["body"])
            chain.extend(parent["resolution_chain"])

        body = _merge_body(body, record["body"])
        chain.append(name)
        sources = [record["source_file"]]
        for refinement in refinements.get(name, []):
            body = _merge_body(body, refinement["body"])
            chain.append(f"+{name}")
            sources.append(refinement["source_file"])
        if bases:
            body["extends"] = bases

        resolving.pop()
        resolved[name] = {
            "name": name,
            "kind": kind,
            "model": record.get("model", ""),
            "source_file": record["source_file"],
            "source_files": sources,
            "body": body,
            "resolution_chain": _dedupe_keep_order(chain),
        }
        return copy.deepcopy(resolved[name])

    for name in sorted(definitions if roots is None else roots):
        resolve_one(name)

    # nx.simple_cycles and the resolve_one DFS recursion guard both fire for the same cycle,
    # producing duplicate extends_cycle entries. The guard reports only the stack slice from the
    # repeated name, so both name the same members; deduplicate by that member set.
    seen_cycle_keys: set[tuple[str, ...]] = set()
    deduped: list[dict[str, Any]] = []
    for e in errors:
        if e.get("type") == "extends_cycle":
            key = tuple(sorted(e.get("chain", [])))
            if key in seen_cycle_keys:
                continue
            seen_cycle_keys.add(key)
        deduped.append(e)
    return _ResolvedSet(resolved, deduped)


def _extends(record: dict[str, Any], refinements: list[dict[str, Any]]) -> list[str]:
    """Every parent of an object. `extends` inside a refinement adds to the object's own list,
    it does not replace it; two `extends` in one object arrive as a list of lists. A second plain
    declaration of the same name (another model's, in one repo) is no refinement: its `extends`
    is left out, or two valid views could read as a cycle."""
    names: list[str] = []
    for item in (record, *(r for r in refinements if r["refinement"])):
        for base in _as_list(item["body"].get("extends")):
            names.extend(str(name) for name in _as_list(base))
    return _dedupe_keep_order(names)


def _uses_by_imported(graph: IRGraph, parsed_files: list[dict[str, Any]]) -> dict[str, Any]:
    """What a refinement of a view or explore this repo does not declare (an imported project's)
    uses: views whose table it reads and views it extends, each as [name, model of the
    refinement], and explores (node ids). The refined object is not in the graph, so nothing
    else records these uses."""
    views: set[tuple[str, str]] = set()
    parents: set[tuple[str, str]] = set()
    explores: set[str] = set()
    by_name: dict[str, dict[str, str]] = {}
    for node in graph.nodes_by_kind("explore"):
        by_name.setdefault(node.name, {})[node.attrs.get("model", "")] = node.id

    def use_explore(name: str, model: str) -> None:
        found = by_name.get(name, {})
        explores.update([found[model]] if model in found else found.values())

    for record in _imported_refinements(parsed_files):
        body, model = record["body"], record["model"]
        views.update((name, model) for name in sql_table_refs(body))
        if record["kind"] == "view":
            parents.update((name, model) for name in _extends(record, []))
            for name in explore_sources(body):
                use_explore(name, model)
            continue
        for name in _extends(record, []):
            use_explore(name, model)
        views.update((str(body[key]), model) for key in ("from", "view_name") if body.get(key))
        views.update(
            (str(join.get("from") or join["name"]), model)
            for join in _as_list(body.get("join"))
            if isinstance(join, dict) and join.get("name")
        )
    return {
        "views": [list(use) for use in sorted(views)],
        "parents": [list(use) for use in sorted(parents)],
        "explores": sorted(explores),
    }


def _imported_refinements(parsed_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The refinements whose target no file of this repo declares. Explores are looked up per
    model: a refinement never reaches another model's explore of that name."""
    view_defs, view_refs = _collect_declarations(parsed_files, "view")
    all_defs, _ = _collect_declarations(parsed_files, "explore")
    by_path = {str(parsed["path"]): parsed for parsed in parsed_files}
    seen_by_model = files_by_model(parsed_files)
    included = {path for reached in seen_by_model.values() for path in reached}
    loose = [
        parsed
        for path, parsed in by_path.items()
        if parsed.get("file_type") != "model" and path not in included
    ]
    loose_defs, loose_refs = _collect_declarations(loose, "explore")
    found = [r for name, refs in view_refs.items() if name not in view_defs for r in refs]
    found += [r for name, refs in loose_refs.items() if name not in all_defs for r in refs]
    for model_path, reached in seen_by_model.items():
        files = [by_path[path] for path in (*reached, model_path)]
        defs, refs_by_name = _collect_declarations(
            files, "explore", _model_name(by_path[model_path])
        )
        known = defs.keys() | loose_defs.keys()
        found += [r for name, refs in refs_by_name.items() if name not in known for r in refs]
    return found


def _emit_models(graph: IRGraph, models: list[dict[str, Any]]) -> None:
    for model in models:
        node_id = f"model:{model['name']}"
        props = model["properties"]
        graph.add_node(
            IRNode(
                id=node_id,
                kind="model",
                name=model["name"],
                source_file=model["source_file"],
                attrs=copy.deepcopy(props),
            )
        )
        connection = props.get("connection")
        if connection:
            connection_id = f"connection:{connection}"
            if connection_id not in graph.nodes:
                graph.add_node(
                    IRNode(
                        id=connection_id,
                        kind="connection",
                        name=str(connection),
                        source_file=model["source_file"],
                    )
                )
            graph.add_edge(IREdge(node_id, connection_id, "model→connection", model["source_file"]))
        for include in _as_list(props.get("include")):
            include_id = f"include:{model['name']}:{include}"
            graph.add_node(
                IRNode(
                    id=include_id,
                    kind="include",
                    name=str(include),
                    source_file=model["source_file"],
                )
            )
            graph.add_edge(IREdge(node_id, include_id, "model→include", model["source_file"]))


def _emit_views(graph: IRGraph, views: dict[str, dict[str, Any]]) -> None:
    for view in views.values():
        body = view["body"]
        view_id = f"view:{view['name']}"
        graph.add_node(
            IRNode(
                id=view_id,
                kind="view",
                name=view["name"],
                source_file=view["source_file"],
                attrs={
                    "body": copy.deepcopy(body),
                    "resolution_chain": view["resolution_chain"],
                    "source_files": view["source_files"],
                },
            )
        )
        sql_table = body.get("sql_table_name")
        if sql_table:
            sql_table = _unquote_table_ref(str(sql_table).strip())
        if sql_table and not is_sql_table_ref(sql_table):
            table_id = f"physical_table:{sql_table}"
            if table_id not in graph.nodes:
                graph.add_node(IRNode(table_id, "physical_table", sql_table, view["source_file"]))
            graph.add_edge(IREdge(view_id, table_id, "view→physical_table", view["source_file"]))
        if "derived_table" in body:
            pdt_id = f"pdt:{view['name']}"
            graph.add_node(
                IRNode(
                    pdt_id,
                    "pdt",
                    view["name"],
                    view["source_file"],
                    {"derived_table": body["derived_table"]},
                )
            )
            graph.add_edge(IREdge(view_id, pdt_id, "view→pdt", view["source_file"]))
            for upstream in _sql_upstreams(_derived_sql(body["derived_table"])):
                table_id = f"physical_table:{upstream}"
                if table_id not in graph.nodes:
                    graph.add_node(
                        IRNode(table_id, "physical_table", upstream, view["source_file"])
                    )
                graph.add_edge(IREdge(pdt_id, table_id, "pdt→upstream", view["source_file"]))
        for field_kind in FIELD_KEYS:
            for field_def in _as_list(body.get(field_kind)):
                if not isinstance(field_def, dict) or not field_def.get("name"):
                    continue
                field_id = f"field:{view['name']}.{field_def['name']}"
                graph.add_node(
                    IRNode(
                        id=field_id,
                        kind="field",
                        name=f"{view['name']}.{field_def['name']}",
                        source_file=view["source_file"],
                        attrs={
                            **copy.deepcopy(field_def),
                            "view": view["name"],
                            "field_name": field_def["name"],
                            "field_kind": field_kind,
                            "resolution_chain": view["resolution_chain"],
                        },
                    )
                )
                if field_def.get("sql"):
                    graph.add_edge(
                        IREdge(
                            field_id,
                            view_id,
                            "field→underlying_sql",
                            view["source_file"],
                            {"sql": field_def["sql"]},
                        )
                    )


def _emit_explores(
    graph: IRGraph,
    models: list[dict[str, Any]],
    explores: dict[str, dict[str, Any]],
) -> None:
    model_by_source = {model["source_file"]: model["name"] for model in models}
    for explore in explores.values():
        model = explore.get("model") or model_by_source.get(explore["source_file"], "")
        node_id = explore_id(model, explore["name"])
        body = explore["body"]
        # `from` names the view; `view_name` does too, or renames it when `from` is also there.
        base_view = str(body.get("from") or body.get("view_name") or explore["name"])
        joins = [
            join
            for join in _as_list(body.get("join"))
            if isinstance(join, dict) and join.get("name")
        ]
        graph.add_node(
            IRNode(
                id=node_id,
                kind="explore",
                name=explore["name"],
                source_file=explore["source_file"],
                attrs={
                    "model": model,
                    "base_view": base_view,
                    "joins": copy.deepcopy(joins),
                    "body": copy.deepcopy(body),
                    "resolution_chain": explore["resolution_chain"],
                    "source_files": explore["source_files"],
                },
            )
        )
        graph.add_edge(
            IREdge(node_id, f"view:{base_view}", "explore→base_view", explore["source_file"])
        )
        for join in joins:
            joined_view = str(join.get("from") or join["name"])
            graph.add_edge(
                IREdge(
                    node_id,
                    f"view:{joined_view}",
                    "explore→joined_view",
                    explore["source_file"],
                    {
                        "name": join["name"],
                        "type": join.get("type"),
                        "relationship": join.get("relationship"),
                    },
                )
            )


def _imported_projects(parsed_files: list[dict[str, Any]]) -> list[str]:
    """The projects this repo includes files from (`include: "//project/..."`)."""
    return sorted({project for parsed in parsed_files for project in _imports_of(parsed)})


def _imports_of(parsed: dict[str, Any]) -> list[str]:
    includes = _as_list(parsed.get("properties", {}).get("include"))
    return [str(i)[2:].split("/", 1)[0] for i in includes if str(i).startswith("//")]


def _reach_of_imports(parsed_files: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """The files read next to an imported project's, and the names of the models that read one:
    a name missing there may be declared in that project. Anywhere else it is simply missing."""
    importing = {str(parsed["path"]) for parsed in parsed_files if _imports_of(parsed)}
    by_path = {str(parsed["path"]): parsed for parsed in parsed_files}
    files, models = set(importing), set()
    for model_path, reached in files_by_model(parsed_files).items():
        together = {model_path, *reached}
        if together & importing:
            files |= together
            models.add(_model_name(by_path[model_path]))
    return files, models


def _record_unresolved(graph: IRGraph, parsed_files: list[dict[str, Any]]) -> None:
    """Record every view or explore named in this repo but not declared in it: `unresolved`, or
    `not_loaded` when it may be declared in a project that is included next to it, which Strata
    does not load. A missing `extends` target of the second kind is not a resolution error.
    """
    files, models = _reach_of_imports(parsed_files)
    unresolved: list[dict[str, Any]] = []
    not_loaded: list[dict[str, Any]] = []

    def add(relation: str, kind: str, name: str, by: str, source_file: str, model: str) -> None:
        may_be_imported = model in models if model else source_file in files
        (not_loaded if may_be_imported else unresolved).append(
            {
                "id": f"unresolved:{relation}:{by}:{name}",
                "relation": relation,
                "kind": kind,
                "name": name,
                "used_by": by,
                "source_file": source_file,
            }
        )

    errors = graph.metadata["resolution_errors"]
    missing = [
        e for e in errors if e["type"] == "missing_extends_target" and e.get("source_file") in files
    ]
    graph.metadata["resolution_errors"] = [e for e in errors if e not in missing]
    for error in missing:
        source_file = error["source_file"]
        add("extends", error["kind"], error["name"], error["extended_by"], source_file, "")
    for node in graph.nodes_by_kind("explore"):
        body = node.attrs["body"]
        if str(body.get("extension", "")) == "required":
            continue  # a template: its base view may be the extending explore's to name
        model = str(node.attrs.get("model", ""))
        base = str(body.get("from") or body.get("view_name") or node.name)
        if f"view:{base}" not in graph.nodes:
            add("base_view", "view", base, node.id, node.source_file, model)
        for join in node.attrs["joins"]:
            view = str(join.get("from") or join["name"])
            if f"view:{view}" not in graph.nodes:
                add("join", "view", view, node.id, node.source_file, model)
    refined = {
        (r["kind"], r["name"], r["source_file"]) for r in _imported_refinements(parsed_files)
    }
    for kind, name, source_file in sorted(refined):
        add("refinement", kind, name, source_file, source_file, "")
    graph.metadata["imported_projects"] = _imported_projects(parsed_files)
    graph.metadata["unresolved"] = unresolved
    graph.metadata["not_loaded"] = not_loaded


def _emit_view_uses(graph: IRGraph) -> None:
    """The edges by which a view, or an explore's own SQL, reads another view's table."""
    explores_by_name: dict[str, list[str]] = {}
    for node in graph.nodes_by_kind("explore"):
        explores_by_name.setdefault(node.name, []).append(node.id)
        for name in sql_table_refs(node.attrs["body"]):
            if f"view:{name}" in graph.nodes:
                graph.add_edge(
                    IREdge(node.id, f"view:{name}", "explore→sql_table_ref", node.source_file)
                )
    for node in graph.nodes_by_kind("view"):
        body = node.attrs["body"]
        for name in sql_table_refs(body):
            if name != node.name and f"view:{name}" in graph.nodes:
                graph.add_edge(
                    IREdge(node.id, f"view:{name}", "view→sql_table_ref", node.source_file)
                )
        for name in explore_sources(body):
            for explore in explores_by_name.get(name, []):
                graph.add_edge(IREdge(node.id, explore, "view→explore_source", node.source_file))


def _mark_orphans(graph: IRGraph) -> None:
    lineage = Lineage(graph)
    used_views = lineage.used_by_imported(ancestors=True).union(
        *(
            lineage.views_behind(views, graph.nodes[explore].attrs.get("model", ""))
            for explore, views in lineage.explore_views.items()
        )
    )

    reason = "view is not used as an explore base, join target, resolved ancestor, or by the SQL of a used view"
    unread = sum(e["type"] == "parse_error" for e in graph.metadata["resolution_errors"])
    if unread:
        # The one use of this view may sit in a file that never made it into the graph.
        reason += f" in the files that could be read ({unread} could not)"
    orphans: list[dict[str, Any]] = []
    for node in graph.nodes_by_kind("view"):
        if node.name not in used_views:
            orphan = {
                "id": node.id,
                "kind": node.kind,
                "name": node.name,
                "source_file": node.source_file,
                "reason": reason,
            }
            orphans.append(orphan)
            graph.nodes[node.id] = IRNode(
                node.id, node.kind, node.name, node.source_file, {**node.attrs, "orphan": True}
            )
        else:
            graph.nodes[node.id] = IRNode(
                node.id, node.kind, node.name, node.source_file, {**node.attrs, "orphan": False}
            )
    graph.metadata["orphans"] = orphans


def _merge_body(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if key in FIELD_KEYS or key == "join":
            merged[key] = _merge_named_lists(_as_list(merged.get(key)), _as_list(value))
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_body(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _merge_named_lists(base: list[Any], override: list[Any]) -> list[Any]:
    by_name: dict[str, Any] = {}
    order: list[str] = []
    for item in base + override:
        if not isinstance(item, dict) or "name" not in item:
            synthetic = str(len(order))
            by_name[synthetic] = copy.deepcopy(item)
            order.append(synthetic)
            continue
        name = str(item["name"])
        if name not in by_name:
            order.append(name)
            by_name[name] = {}
        if isinstance(by_name[name], dict):
            by_name[name] = _merge_body(by_name[name], item)
        else:
            by_name[name] = copy.deepcopy(item)
    return [by_name[name] for name in order]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _dedupe_keep_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _empty_object(name: str, kind: str) -> dict[str, Any]:
    return {
        "name": name,
        "kind": kind,
        "model": "",
        "source_file": "",
        "source_files": [],
        "body": {},
        "resolution_chain": [name],
    }


def _unquote_table_ref(ref: str) -> str:
    """Canonical physical-table name: every BigQuery backtick dropped, whole or per part."""
    return ref.replace("`", "")


def _derived_sql(derived_table: Any) -> str:
    """The SQL a derived table runs, as written. Not the SQL that only decides when to rebuild it
    (`sql_trigger_value`), and nothing for a native derived table (`explore_source`)."""
    texts: list[str] = []
    for table in _as_list(derived_table):
        if not isinstance(table, dict):
            continue
        texts += [str(sql) for key in _DERIVED_SQL_KEYS for sql in _as_list(table.get(key))]
        texts.append(_derived_sql(table.get("create_process")))
    return "\n".join(texts)


def _sql_upstreams(sql: str) -> list[str]:
    # CTE names may be backtick-quoted too (`ranked` AS (...)); either way they are not tables.
    cte_names = {
        quoted or bare
        for quoted, bare in re.findall(r"(?:`(\w+)`|\b(\w+))\s+AS\s*\(", sql, flags=re.IGNORECASE)
    }
    # The `from` of a function's own syntax names a value: `EXTRACT(DAY FROM created_at)`.
    sql = _FUNCTION_FROM.sub("(", sql)
    sql = _TABLE_HINT.sub("", sql)
    # Unquoted identifiers: project.dataset.table (no hyphens in project name). A bare name
    # before a bracket is a function (`FROM UNNEST(...)`), not a table, unless the bracket holds
    # a SQL Server table hint (`FROM orders (NOLOCK)`).
    unquoted = {
        name
        for name, bracket in re.findall(
            r"\b(?:from|join)\s+([A-Za-z_][\w.]+)(?![\w.])(\s*\()?", sql, flags=re.IGNORECASE
        )
        if "." in name or not bracket
    }
    # Backtick-quoted BigQuery identifiers: `project-id.dataset.table`, including the
    # per-part form `project-id`.dataset.`table`. _unquote_table_ref is shared with
    # sql_table_name so both sides mint the same physical_table id. `${...}` is a LookML view
    # reference, not a table.
    backtick = {
        _unquote_table_ref(ref)
        for ref in re.findall(
            r"\b(?:from|join)\s+(`[^`]+`(?:\.(?:`[^`]+`|\w+))*)", sql, flags=re.IGNORECASE
        )
        if "${" not in ref
    }
    tables = unquoted | backtick
    return sorted(tables - cte_names)
