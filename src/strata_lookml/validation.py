"""Offline validation-scope planning over a resolved IR graph."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path, PurePath
from typing import Any

from strata_lookml.identifiers import explore_matches, explores_by_key, parse_changed
from strata_lookml.ir.types import IRGraph, explore_id, explore_key
from strata_lookml.l1.enrich import direct_view_consumers, view_consumer_map


@dataclass(frozen=True)
class ChangedObject:
    kind: str
    name: str

    @classmethod
    def from_value(cls, value: str | dict[str, Any]) -> ChangedObject:
        kind, name = parse_changed(value)
        return cls(kind=kind, name=name)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validation_scope(
    graph: IRGraph, changed: list[str | dict[str, Any] | ChangedObject]
) -> dict[str, Any]:
    files = FileIndex(graph)
    changed_objects = list(
        dict.fromkeys(obj for item in changed for obj in _changed_objects(files, item))
    )
    edges_by_target = _edges_by_target(graph)
    # A changed view reaches the explores over every view that extends it; a changed table only
    # those that read it, since a child view may have a table of its own.
    explores_by_view = view_consumer_map(graph)
    explores_by_own_table = direct_view_consumers(graph)
    explores: dict[tuple[str, str], dict[str, set[str]]] = {}
    unmatched: list[dict[str, str]] = []

    def impact(key: tuple[str, str], item: ChangedObject, view: str | None = None) -> None:
        entry = explores.setdefault(key, {"impacted_views": set(), "changed_inputs": set()})
        entry["changed_inputs"].add(f"{item.kind}:{item.name}")
        if view:
            entry["impacted_views"].add(view)

    for item in changed_objects:
        if item.kind in {"explore", "model"}:
            keys = _impacted_explores(graph, item)
            matched = bool(keys)
            for key in keys:
                impact(key, item)
        else:
            views = _impacted_views(graph, edges_by_target, item)
            matched = bool(views)
            reached = explores_by_view if item.kind == "view" else explores_by_own_table
            for view in views:
                for name in reached.get(view, []):
                    model, _, explore = name.partition(".")
                    impact((model, explore), item, view)
        if not matched:
            unmatched.append(item.to_dict())

    return {
        "changed": [item.to_dict() for item in changed_objects],
        "explores": [
            {
                "model": model,
                "explore": explore,
                "impacted_views": sorted(entry["impacted_views"]),
                "changed_inputs": sorted(entry["changed_inputs"]),
            }
            for (model, explore), entry in sorted(
                explores.items(), key=lambda item: explore_key(*item[0])
            )
        ],
        "unmatched": sorted(unmatched, key=lambda item: (item["kind"], item["name"])),
    }


class FileIndex:
    """What each `.lkml` file changes, indexed once per graph: every view and explore it declares
    or refines. A model file changes its model, whose settings reach every explore in it."""

    def __init__(self, graph: IRGraph) -> None:
        self._root = _parts(str(Path(graph.repo_path).absolute()))
        self._objects: dict[tuple[str, ...], list[ChangedObject]] = {}
        for node in graph.nodes.values():
            if node.kind not in {"view", "explore", "model"}:
                continue
            name = node.name
            if node.kind == "explore" and node.attrs.get("model"):
                name = explore_key(node.attrs["model"], node.name)
            for file in dict.fromkeys(node.attrs.get("source_files") or [node.source_file]):
                self._objects.setdefault(_parts(str(file)), []).append(
                    ChangedObject(node.kind, name)
                )

    def objects(self, path: str) -> list[ChangedObject]:
        """The objects of the file at `path`: written from the LookML root, from a folder above
        it (the git root) or in full, or just the end of it, such as the file name. A path that
        leads to no file in the graph gives nothing, however familiar its name looks."""
        wanted = _parts(path)
        found = self._objects.get(wanted)
        if found is None:
            # `looker/views/a.view.lkml` in a repo whose LookML root is `.../looker`.
            for n in range(1, len(wanted)):
                if wanted[:n] == self._root[-n:] and wanted[n:] in self._objects:
                    found = self._objects[wanted[n:]]
        if found is None:
            found = [
                item
                for file, items in self._objects.items()
                if file[-len(wanted) :] == wanted
                for item in items
            ]
        models = {item.name for item in found if item.kind == "model"}
        return sorted(
            # An explore of a model that is itself in the file is covered by the model.
            {i for i in found if i.kind != "explore" or i.name.partition(".")[0] not in models},
            key=lambda item: (item.kind, item.name),
        )


def _parts(path: str) -> tuple[str, ...]:
    return tuple(part for part in PurePath(path).as_posix().split("/") if part)


def _changed_objects(
    files: FileIndex, value: str | dict[str, Any] | ChangedObject
) -> list[ChangedObject]:
    if isinstance(value, str) and value.strip().endswith(".lkml"):
        declared = files.objects(value.strip())
        if declared:
            return declared
        # A file the graph does not hold (deleted, renamed): its name says what it was.
    return [_coerce_changed(value)]


def _impacted_explores(graph: IRGraph, item: ChangedObject) -> list[tuple[str, str]]:
    """The (model, explore) pairs a changed explore or model reaches: the explore itself, or
    every explore of the model, and each explore that extends one of them."""
    if item.kind == "model":
        changed = [
            (item.name, node.name)
            for node in graph.nodes_by_kind("explore")
            if node.attrs.get("model") == item.name
        ]
    else:
        changed = explores_by_key(graph, item.name) or explore_matches(graph, item.name)
    models_by_name: dict[str, set[str]] = {}
    for model, name in changed:
        models_by_name.setdefault(name, set()).add(model)
    found = set(changed)
    for node in graph.nodes_by_kind("explore"):
        model = str(node.attrs.get("model", ""))
        for base in {entry.lstrip("+") for entry in node.attrs.get("resolution_chain", [])}:
            # An `extends` base is the one in the same model, else another model's.
            if base != node.name and base in models_by_name:
                own = graph.get_node(explore_id(model, base)) is not None
                if model in models_by_name[base] or not own:
                    found.add((model, node.name))
    return sorted(found)


def _coerce_changed(value: str | dict[str, Any] | ChangedObject) -> ChangedObject:
    if isinstance(value, ChangedObject):
        return value
    return ChangedObject.from_value(value)


def _edges_by_target(graph: IRGraph) -> dict[str, list]:
    result: dict[str, list] = {}
    for edge in graph.edges:
        result.setdefault(edge.target, []).append(edge)
    return result


def _impacted_views(
    graph: IRGraph, edges_by_target: dict[str, list], item: ChangedObject
) -> set[str]:
    if item.kind == "view":
        return {item.name} if graph.get_node(f"view:{item.name}") else set()
    if item.kind in {"physical_table", "table"}:
        return _views_for_physical_table(graph, edges_by_target, item.name)
    return set()


def _views_for_physical_table(
    graph: IRGraph, edges_by_target: dict[str, list], table: str
) -> set[str]:
    table_id = f"physical_table:{table}"
    if table_id not in graph.nodes:
        return set()

    views: set[str] = set()
    for edge in edges_by_target.get(table_id, []):
        if edge.relation == "view→physical_table":
            views.add(edge.source.removeprefix("view:"))
        elif edge.relation == "pdt→upstream":
            pdt = graph.get_node(edge.source)
            if pdt:
                views.add(pdt.name)
    return views
