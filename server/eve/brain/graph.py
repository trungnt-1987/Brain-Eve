# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Wikilink graph of the vault (EVE-033, BRN-04).

Links resolve the way Obsidian does: an exact vault path (with or without ``.md``) wins,
otherwise the note whose file name matches, case-insensitive. Unresolved links become
"missing" nodes so the user can see notes that are referenced but not written yet.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from eve.brain.notes import Note


@dataclass(frozen=True)
class GraphNode:
    """A note, or a link target that does not exist yet (``missing``)."""

    id: str
    title: str
    folder: str
    tags: list[str] = field(default_factory=list)
    missing: bool = False


@dataclass(frozen=True)
class GraphEdge:
    """A wikilink from one note to another."""

    source: str
    target: str


@dataclass(frozen=True)
class Graph:
    """Nodes and edges, plus inbound counts for quick "orphan" checks."""

    nodes: list[GraphNode]
    edges: list[GraphEdge]

    def backlinks(self, node_id: str) -> list[str]:
        """Notes that link to ``node_id``."""
        return sorted({e.source for e in self.edges if e.target == node_id})


class LinkResolver:
    """Map a wikilink target to a vault path."""

    def __init__(self, paths: list[str]) -> None:
        self._exact = {p.lower(): p for p in paths}
        self._by_name: dict[str, str] = {}
        for path in sorted(paths, key=lambda p: (p.count("/"), p)):
            name = path.rsplit("/", 1)[-1].removesuffix(".md").lower()
            self._by_name.setdefault(name, path)

    def resolve(self, target: str) -> str | None:
        """Vault path for ``target`` or ``None``."""
        key = target.strip().lower().replace("\\", "/")
        if not key.endswith(".md") and f"{key}.md" in self._exact:
            return self._exact[f"{key}.md"]
        if key in self._exact:
            return self._exact[key]
        return self._by_name.get(key.rsplit("/", 1)[-1].removesuffix(".md"))


def build_graph(notes: list[Note]) -> Graph:
    """Build the graph for a list of notes."""
    resolver = LinkResolver([n.path for n in notes])
    nodes = {
        n.path: GraphNode(id=n.path, title=n.title, folder=n.folder, tags=n.tags) for n in notes
    }
    edges: dict[tuple[str, str], GraphEdge] = {}
    for note in notes:
        for target in note.links:
            resolved = resolver.resolve(target)
            if resolved is None:
                resolved = f"missing:{target.strip().lower()}"
                nodes.setdefault(
                    resolved, GraphNode(id=resolved, title=target.strip(), folder="", missing=True)
                )
            if resolved != note.path:
                edges.setdefault((note.path, resolved), GraphEdge(note.path, resolved))
    return Graph(nodes=list(nodes.values()), edges=list(edges.values()))
