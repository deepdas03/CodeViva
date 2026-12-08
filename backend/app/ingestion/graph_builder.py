from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from app.ingestion.ast_parser import ParsedSymbol


@dataclass
class SymbolGraphNode:
    symbol: ParsedSymbol
    callers: list[str] = field(default_factory=list)
    resolved_callees: list[str] = field(default_factory=list)
    centrality_score: float = 0.0
    hotspot_score: float = 0.0


@dataclass
class GraphBuildResult:
    nodes: list[SymbolGraphNode]
    summary: dict[str, Any]


def build_call_graph(
    symbols: list[ParsedSymbol],
    file_churn_map: dict[str, dict[str, int]] | None = None,
) -> GraphBuildResult:
    """Build a directed call graph across parsed repository symbols and rank hotspots."""
    churn_map = file_churn_map or {}
    graph = nx.DiGraph()

    by_qualified: dict[str, ParsedSymbol] = {}
    by_short_name: dict[str, list[ParsedSymbol]] = defaultdict(list)

    for sym in symbols:
        by_qualified[sym.qualified_name] = sym
        by_short_name[sym.symbol_name].append(sym)
        graph.add_node(sym.qualified_name)

    for sym in symbols:
        for callee_name in sym.callees:
            candidates = by_short_name.get(callee_name, [])
            if not candidates:
                continue
            # Prefer a match in the same file when multiple symbols share a name
            same_file = [
                c
                for c in candidates
                if c.file_path == sym.file_path and c.qualified_name != sym.qualified_name
            ]
            other_files = [c for c in candidates if c.qualified_name != sym.qualified_name]
            targets = same_file if same_file else other_files[:2]
            for target in targets:
                graph.add_edge(sym.qualified_name, target.qualified_name)

    if graph.number_of_nodes() > 0:
        try:
            centrality = (
                nx.pagerank(graph)
                if graph.number_of_edges() > 0
                else {n: 0.0 for n in graph.nodes}
            )
        except Exception:
            centrality = nx.degree_centrality(graph)
    else:
        centrality = {}

    max_centrality = max(centrality.values(), default=0.0) or 1.0
    max_complexity = max((s.complexity for s in symbols), default=1) or 1
    max_churn = max((v.get("commits", 0) for v in churn_map.values()), default=1) or 1

    enriched_nodes: list[SymbolGraphNode] = []
    for sym in symbols:
        qname = sym.qualified_name
        norm_centrality = float(centrality.get(qname, 0.0)) / max_centrality
        norm_complexity = sym.complexity / max_complexity
        file_commits = churn_map.get(sym.file_path, {}).get("commits", 0)
        norm_churn = file_commits / max_churn

        # Weighted score prioritizing complex, well-connected, frequently modified code
        hotspot = round(
            (0.45 * norm_complexity + 0.35 * norm_centrality + 0.20 * norm_churn) * 100,
            2,
        )

        callers = sorted(graph.predecessors(qname))
        resolved_callees = sorted(graph.successors(qname))

        enriched_nodes.append(
            SymbolGraphNode(
                symbol=sym,
                callers=callers,
                resolved_callees=resolved_callees,
                centrality_score=round(float(centrality.get(qname, 0.0)), 5),
                hotspot_score=hotspot,
            )
        )

    enriched_nodes.sort(key=lambda n: n.hotspot_score, reverse=True)

    entry_points = [
        n.symbol.qualified_name
        for n in enriched_nodes
        if not n.callers and n.resolved_callees
    ][:10]

    top_hotspots = [
        {
            "qualified_name": n.symbol.qualified_name,
            "file_path": n.symbol.file_path,
            "start_line": n.symbol.start_line,
            "end_line": n.symbol.end_line,
            "complexity": n.symbol.complexity,
            "hotspot_score": n.hotspot_score,
            "caller_count": len(n.callers),
            "callee_count": len(n.resolved_callees),
        }
        for n in enriched_nodes[:10]
    ]

    summary = {
        "node_count": graph.number_of_nodes(),
        "edge_count": graph.number_of_edges(),
        "entry_points": entry_points,
        "top_hotspots": top_hotspots,
    }

    return GraphBuildResult(nodes=enriched_nodes, summary=summary)
