from __future__ import annotations

import numpy as np
import pandas as pd


def _norm(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").fillna(0.0)
    low = float(values.min())
    high = float(values.max())
    if high - low < 1e-9:
        return pd.Series(np.zeros(len(values)), index=values.index)
    return (values - low) / (high - low)


def _clip01(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(0.0).clip(0, 1)


def compute_custom_indices(merged: pd.DataFrame) -> pd.DataFrame:
    """Compute interpretable motif indices used by the dashboard.

    The indices are deterministic and bounded to 0..1 so they can be compared
    across museums, dynasties, and product scenarios.
    """
    data = merged.copy()
    required = ["artifact_id", "motif_family", "dynasty_group", "museum_name"]
    for column in required:
        if column not in data.columns:
            data[column] = "未知"

    complexity = (
        _clip01(data.get("complexity_score", 0)) * 0.42
        + _clip01(data.get("edge_density", 0)) * 0.24
        + _clip01(data.get("pattern_density", 0)) * 0.20
        + _clip01(data.get("color_entropy", 0)) * 0.14
    )
    symmetry = _clip01(data.get("symmetry_score", 0))

    motif_stats = data.groupby("motif_family").agg(
        dynasty_span=("dynasty_group", "nunique"),
        museum_span=("museum_name", "nunique"),
        motif_count=("artifact_id", "count"),
    )
    motif_stats["continuity"] = _norm(motif_stats["dynasty_span"])
    motif_stats["influence"] = (
        _norm(motif_stats["dynasty_span"]) * 0.36
        + _norm(motif_stats["museum_span"]) * 0.32
        + _norm(motif_stats["motif_count"]) * 0.32
    )

    key = ["dynasty_group", "motif_family", "material"]
    if not all(column in data.columns for column in key):
        data["material"] = data.get("artifact_category", "未知")
    group_size = data.groupby(key)["artifact_id"].transform("count")
    homogeneity = _norm(group_size)

    creative = (
        _clip01(data.get("adaptability_base", 0)) * 0.34
        + symmetry * 0.18
        + (1 - (complexity - 0.55).abs() / 0.55).clip(0, 1) * 0.24
        + _clip01(data.get("data_quality_score", 0)) * 0.14
        + (1 - homogeneity) * 0.10
    )
    innovation = (
        _clip01(data.get("color_entropy", 0)) * 0.24
        + _clip01(data.get("texture_contrast", 0)) * 0.24
        + complexity * 0.20
        + (1 - homogeneity) * 0.22
        + motif_stats.reindex(data["motif_family"])["influence"].fillna(0).to_numpy() * 0.10
    )

    result = data[["artifact_id"]].copy()
    result["motif_complexity_index"] = complexity.clip(0, 1).round(4)
    result["motif_symmetry_index"] = symmetry.clip(0, 1).round(4)
    result["cross_dynasty_continuity_index"] = (
        motif_stats.reindex(data["motif_family"])["continuity"].fillna(0).to_numpy().clip(0, 1).round(4)
    )
    result["motif_influence_index"] = (
        motif_stats.reindex(data["motif_family"])["influence"].fillna(0).to_numpy().clip(0, 1).round(4)
    )
    result["creative_adaptation_index"] = creative.clip(0, 1).round(4)
    result["innovation_potential_index"] = innovation.clip(0, 1).round(4)
    result["homogeneity_risk_index"] = homogeneity.clip(0, 1).round(4)
    return result
