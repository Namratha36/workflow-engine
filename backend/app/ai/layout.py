from collections import defaultdict, deque
from typing import Any
from uuid import uuid4

from app.ai.schemas import GeneratedWorkflow


def assign_positions_and_ids(generated: GeneratedWorkflow) -> dict[str, Any]:
    """Ensure unique node/edge IDs and assign a layered left-to-right layout (250px gaps)."""
    id_map: dict[str, str] = {}
    used_ids: set[str] = set()
    raw_nodes: list[dict[str, Any]] = []

    for idx, node in enumerate(generated.nodes):
        orig_id = node.id.strip() if node.id else ""
        nid = orig_id if orig_id and orig_id not in used_ids else f"{node.type}-{uuid4().hex[:8]}"
        used_ids.add(nid)
        if orig_id:
            id_map[orig_id] = nid
        raw_nodes.append(
            {
                "id": nid,
                "type": node.type,
                "config": node.config.model_dump(mode="json"),
                "_idx": idx,
            }
        )

    raw_edges: list[dict[str, Any]] = []
    used_edge_ids: set[str] = set()
    adj: dict[str, list[str]] = defaultdict(list)

    for edge in generated.edges:
        src = id_map.get(edge.source, edge.source)
        tgt = id_map.get(edge.target, edge.target)
        eid = edge.id.strip() if edge.id else ""
        if not eid or eid in used_edge_ids:
            eid = f"edge-{uuid4().hex[:8]}"
        used_edge_ids.add(eid)
        raw_edges.append(
            {
                "id": eid,
                "source": src,
                "target": tgt,
                "source_handle": edge.source_handle,
            }
        )
        adj[src].append(tgt)

    # BFS layered assignment starting from trigger node(s)
    layer: dict[str, int] = {}
    triggers = [n["id"] for n in raw_nodes if n["type"] == "trigger"]
    q: deque[str] = deque()
    for tid in triggers:
        layer[tid] = 0
        q.append(tid)

    while q:
        cur = q.popleft()
        for nxt in adj.get(cur, []):
            candidate = layer[cur] + 1
            if nxt not in layer or candidate > layer[nxt]:
                layer[nxt] = candidate
                q.append(nxt)

    max_layer = max(layer.values(), default=0)
    for n in raw_nodes:
        if n["id"] not in layer:
            max_layer += 1
            layer[n["id"]] = max_layer

    layer_buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for n in raw_nodes:
        layer_buckets[layer[n["id"]]].append(n)

    positioned_nodes: list[dict[str, Any]] = []
    for l_idx, bucket in sorted(layer_buckets.items()):
        for row_idx, n in enumerate(bucket):
            positioned_nodes.append(
                {
                    "id": n["id"],
                    "type": n["type"],
                    "position": {"x": 80 + l_idx * 250, "y": 80 + row_idx * 150},
                    "config": n["config"],
                }
            )

    return {"nodes": positioned_nodes, "edges": raw_edges}
