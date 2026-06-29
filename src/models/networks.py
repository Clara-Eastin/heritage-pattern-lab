from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd

from src.models.similarity import FEATURE_COLUMNS, feature_matrix


def build_similarity_network(
    merged: pd.DataFrame,
    threshold: float = 0.90,
    max_edges: int = 80,
    top_k: int | None = None,
) -> nx.Graph:
    """Build an artifact similarity network from normalized visual features."""

    guard_columns = [
        column
        for column in [
            "is_pattern_eligible",
            "pattern_crop_verified",
            "verified",
            "feature_source_type",
            "image_role",
            "crop_path",
            "motif_family",
            "image_id",
        ]
        if column in merged.columns
    ]
    features = merged[
        ["artifact_id"] + [c for c in FEATURE_COLUMNS if c in merged.columns] + guard_columns
    ].drop_duplicates("artifact_id")
    ids, matrix = feature_matrix(features)
    denominator = np.linalg.norm(matrix, axis=1)[:, None] * np.linalg.norm(matrix, axis=1)[None, :]
    denominator[denominator == 0] = 1
    similarity = matrix @ matrix.T / denominator

    graph = nx.Graph()
    meta = merged.drop_duplicates("artifact_id").set_index("artifact_id")
    for artifact_id in ids["artifact_id"]:
        row = meta.loc[artifact_id]
        graph.add_node(
            artifact_id,
            artifact_id=artifact_id,
            node_type="artifact",
            label=row.get("artifact_name", artifact_id),
            museum_name=row.get("museum_name", "未知来源"),
            dynasty_group=row.get("dynasty_group", "未知年代"),
            motif_family=row.get("motif_family", "未知纹样"),
            image_path=row.get("image_path", ""),
        )

    artifact_ids = ids["artifact_id"].to_list()
    candidates: list[tuple[float, str, str]] = []
    if top_k is None:
        for i, source in enumerate(artifact_ids):
            for j in range(i + 1, len(artifact_ids)):
                weight = float(similarity[i, j])
                if weight >= threshold:
                    candidates.append((weight, source, artifact_ids[j]))
    else:
        for i, source in enumerate(artifact_ids):
            order = np.argsort(similarity[i])[::-1]
            selected = [j for j in order if j != i and similarity[i, j] >= threshold][:top_k]
            for j in selected:
                candidates.append((float(similarity[i, j]), source, artifact_ids[j]))

    seen: set[tuple[str, str]] = set()
    candidates.sort(reverse=True, key=lambda item: item[0])
    for weight, source, target in candidates:
        edge_key = tuple(sorted((source, target)))
        if edge_key in seen:
            continue
        seen.add(edge_key)
        graph.add_edge(source, target, weight=round(weight, 4))
        if len(seen) >= max_edges:
            break
    return graph


def build_dynasty_motif_network(merged: pd.DataFrame) -> nx.Graph:
    graph = nx.Graph()
    counts = merged.groupby(["dynasty_group", "motif_family"]).size().reset_index(name="count")
    for _, row in counts.iterrows():
        dynasty = f"朝代:{row['dynasty_group']}"
        motif = f"纹样:{row['motif_family']}"
        graph.add_node(dynasty, node_type="dynasty", label=row["dynasty_group"])
        graph.add_node(motif, node_type="motif", label=row["motif_family"])
        graph.add_edge(dynasty, motif, weight=int(row["count"]))
    return graph


def build_artifact_product_network(adaptation: pd.DataFrame, artifact_name: str, top_n: int = 5) -> nx.Graph:
    graph = nx.Graph()
    artifact_node = f"文物:{artifact_name}"
    graph.add_node(artifact_node, node_type="artifact", label=artifact_name)
    for _, row in adaptation.head(top_n).iterrows():
        product = f"文创:{row['product_category']}"
        graph.add_node(product, node_type="product", label=row["product_category"])
        graph.add_edge(artifact_node, product, weight=float(row["score"]) / 100)
    return graph


def network_to_frames(graph: nx.Graph, seed: int = 20260622) -> tuple[pd.DataFrame, pd.DataFrame]:
    if graph.number_of_nodes() == 0:
        return pd.DataFrame(), pd.DataFrame()
    pos = nx.spring_layout(graph, seed=seed, weight="weight", k=0.75)
    node_rows = [{"node": node, "x": pos[node][0], "y": pos[node][1], **attrs} for node, attrs in graph.nodes(data=True)]
    edge_rows = []
    for source, target, attrs in graph.edges(data=True):
        edge_rows.append(
            {
                "source": source,
                "target": target,
                "x0": pos[source][0],
                "y0": pos[source][1],
                "x1": pos[target][0],
                "y1": pos[target][1],
                "weight": float(attrs.get("weight", 1)),
            }
        )
    return pd.DataFrame(node_rows), pd.DataFrame(edge_rows)
