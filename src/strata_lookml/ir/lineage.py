"""How views are reached from explores: the one place that decides what counts as a use.

A view is used when an explore targets it (base view or join) and also when a used view extends
it, reads its table through `${view.SQL_TABLE_NAME}`, or builds a native derived table from an
explore (`explore_source`) over it. The resolver's orphan check and the L1 dead-code register and
PDT ledger all walk these edges here, so they cannot disagree.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import Any

from strata_lookml.ir.types import IRGraph

_SQL_TABLE_REF = re.compile(r"\$\{\s*(\w+)\.SQL_TABLE_NAME\s*\}")


def sql_table_refs(value: Any) -> list[str]:
    """The views whose table `value` reads, from every string in a (nested) LookML body."""
    return list(dict.fromkeys(name for text in _strings(value) for name in _refs_in(text)))


def is_sql_table_ref(text: str) -> bool:
    """True when the whole text is one `${view.SQL_TABLE_NAME}`: a view's table, not a name."""
    return _SQL_TABLE_REF.fullmatch(text.strip()) is not None


def explore_sources(body: dict[str, Any]) -> list[str]:
    """The explores a view body's native derived table is built from."""
    derived = body.get("derived_table")
    names: list[str] = []
    for table in derived if isinstance(derived, list) else [derived]:
        source = table.get("explore_source") if isinstance(table, dict) else None
        for item in source if isinstance(source, list) else [source]:
            name = item.get("name") if isinstance(item, dict) else item
            if name:
                names.append(str(name))
    return list(dict.fromkeys(names))


def _refs_in(text: str) -> list[str]:
    return _SQL_TABLE_REF.findall(text) if "SQL_TABLE_NAME" in text else []


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


class Lineage:
    """The use edges of one resolved graph, indexed once."""

    def __init__(self, graph: IRGraph) -> None:
        self._graph = graph
        self.explore_views: dict[str, set[str]] = {}
        self._table_refs: dict[str, set[str]] = {}
        self._sources: dict[str, set[str]] = {}
        self._ancestors: dict[str, set[str]] = {}
        for edge in graph.edges:
            source, target = edge.source, edge.target
            if edge.relation in {
                "explore→base_view",
                "explore→joined_view",
                "explore→sql_table_ref",
            }:
                self.explore_views.setdefault(source, set()).add(target.removeprefix("view:"))
            elif edge.relation == "view→sql_table_ref":
                self._table_refs.setdefault(source.removeprefix("view:"), set()).add(
                    target.removeprefix("view:")
                )
            elif edge.relation == "view→explore_source":
                self._sources.setdefault(source.removeprefix("view:"), set()).add(target)
        for node in graph.nodes_by_kind("view"):
            chain = {item.lstrip("+") for item in node.attrs.get("resolution_chain", [])}
            if len(chain) > 1:
                self._ancestors[node.name] = chain - {node.name}

    def views_behind(self, views: Iterable[str], model: str) -> set[str]:
        """`views` plus every view they need to exist: ancestors, table references and the views
        of an explore they are built from. Deleting any of them breaks one of `views`. `model` is
        that of the explore that uses them: it decides which explore an `explore_source` names."""
        return {view for view, _ in self._walk(((view, model) for view in views), ancestors=True)}

    def tables_behind(self, views: Iterable[str], model: str) -> set[str]:
        """The views whose own table is read when `views` are queried in `model`. Not ancestors:
        a child view queries its own materialisation, never its parent's."""
        return {view for view, _ in self._walk(((view, model) for view in views), ancestors=False)}

    def explores_feeding(self, explore: str) -> set[str]:
        """The other explores whose query runs when `explore` (a node id) is queried: the
        `explore_source` of a derived table it reads, and theirs in turn."""
        model = self._model(explore)
        return self._feeding((view, model) for view in self.explore_views.get(explore, ())) - {
            explore
        }

    def used_by_imported(self, *, ancestors: bool) -> set[str]:
        """The views in use by a refinement of an imported view or explore, which is not in the
        graph; with `ancestors`, also those they extend."""
        uses = self._imported_uses(ancestors=ancestors)
        return {view for view, _ in self._walk(uses, ancestors=ancestors)}

    def explores_feeding_imported(self) -> set[str]:
        """The explores such a refinement extends or reads through a derived table."""
        uses = self._graph.metadata.get("used_by_imported", {})
        found = set(uses.get("explores", ())) | self._feeding(self._imported_uses(ancestors=False))
        for parent, model in uses.get("parents", ()):
            found |= self._source_explores(parent, model)
        return found

    def _imported_uses(self, *, ancestors: bool) -> list[tuple[str, str]]:
        """Where those refinements start from. An imported child runs its parent's definition,
        not its parent's table: without `ancestors`, a parent stands for what it reads."""
        uses = self._graph.metadata.get("used_by_imported", {})
        found = [(view, model) for view, model in uses.get("views", ())]
        for parent, model in uses.get("parents", ()):
            found += [(parent, model)] if ancestors else self._reads(parent, model)
        for explore in uses.get("explores", ()):
            model = self._model(explore)
            found += [(view, model) for view in self.explore_views.get(explore, ())]
        return found

    def _model(self, explore: str) -> str:
        return str(self._graph.nodes[explore].attrs.get("model", ""))

    def _source_explores(self, view: str, model: str) -> set[str]:
        """The explores `view` is built from. A derived table names its explore without a model:
        the one in the querying explore's model when there is one, else every one of that name."""
        sources = self._sources.get(view, set())
        by_name: dict[str, set[str]] = {}
        for source in sources:
            by_name.setdefault(self._graph.nodes[source].name, set()).add(source)
        found: set[str] = set()
        for same_name in by_name.values():
            found |= {s for s in same_name if self._model(s) == model} or same_name
        return found

    def _feeding(self, uses: Iterable[tuple[str, str]]) -> set[str]:
        return {
            source
            for view, model in self._walk(uses, ancestors=False)
            for source in self._source_explores(view, model)
        }

    def _reads(self, view: str, model: str) -> list[tuple[str, str]]:
        """The (view, model) pairs whose tables the SQL of `view` reads directly."""
        found = [(ref, model) for ref in self._table_refs.get(view, ())]
        for explore in self._source_explores(view, model):
            source_model = self._model(explore)
            found += [(v, source_model) for v in self.explore_views.get(explore, ())]
        return found

    def _walk(self, uses: Iterable[tuple[str, str]], *, ancestors: bool) -> set[tuple[str, str]]:
        """Every (view, model it is read in) reached from `uses`."""
        seen: set[tuple[str, str]] = set()
        stack = list(uses)
        while stack:
            use = stack.pop()
            if use in seen:
                continue
            seen.add(use)
            view, model = use
            stack.extend(self._reads(view, model))
            if ancestors:
                stack.extend((ancestor, model) for ancestor in self._ancestors.get(view, ()))
        return seen
