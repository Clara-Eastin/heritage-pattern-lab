"""统一雷达图评分模型 — 5维标准化 + 权重 + 均值基线 + 解释卡片。

数据来源：image_features / ai_motif_predictions / motif_annotations / clustering_results。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

# ── 固定5维 + 权重 ──
RADAR_DIMENSIONS = [
    "motif_clarity",
    "visual_complexity",
    "category_consistency",
    "cultural_value_score",
    "ai_confidence_score",
]

RADAR_WEIGHTS = {
    "cultural_value_score": 0.25,
    "motif_clarity": 0.25,
    "ai_confidence_score": 0.20,
    "visual_complexity": 0.15,
    "category_consistency": 0.15,
}

DIMENSION_LABELS = {
    "motif_clarity": "纹样清晰度",
    "visual_complexity": "视觉复杂度",
    "category_consistency": "类别一致性",
    "cultural_value_score": "文化价值",
    "ai_confidence_score": "AI置信度",
}


def _minmax_normalize(series: pd.Series) -> pd.Series:
    """Min-Max 归一化到 0~1。"""
    mn, mx = series.min(), series.max()
    if mx - mn < 1e-9:
        return pd.Series(0.5, index=series.index)
    return (series - mn) / (mx - mn)


def compute_radar_scores(
    frames: dict[str, pd.DataFrame],
    artifact_id: str,
) -> dict[str, Any] | None:
    """对单个文物计算5维雷达评分。

    返回 None 表示数据不足。
    """
    merged = frames.get("merged", pd.DataFrame())
    features = frames.get("image_features", pd.DataFrame())
    links = frames.get("ai_motif_links", pd.DataFrame())
    clustering = frames.get("clustering_results", pd.DataFrame())

    # 1) ai_confidence_score — 从 artifact_motif_links 取平均置信度
    conf_val = 0.5
    if not links.empty and "artifact_id" in links.columns and "confidence" in links.columns:
        row_links = links[links["artifact_id"].astype(str) == str(artifact_id)]
        if not row_links.empty:
            conf_val = float(row_links["confidence"].mean())

    # 2) visual_complexity — 从 image_features 取 complexity_score
    comp_val = 0.5
    if not features.empty and "artifact_id" in features.columns:
        row_feat = features[features["artifact_id"].astype(str) == str(artifact_id)]
        if not row_feat.empty and "complexity_score" in row_feat.columns:
            comp_val = float(row_feat["complexity_score"].iloc[0])

    # 3) motif_clarity — 从 image_features: edge_density + symmetry_score 组合
    clarity_val = 0.5
    if not features.empty and "artifact_id" in features.columns:
        row_feat = features[features["artifact_id"].astype(str) == str(artifact_id)]
        if not row_feat.empty:
            edge = float(row_feat["edge_density"].iloc[0]) if "edge_density" in row_feat.columns else 0.5
            sym = float(row_feat["symmetry_score"].iloc[0]) if "symmetry_score" in row_feat.columns else 0.5
            clarity_val = 0.5 * edge + 0.5 * sym

    # 4) category_consistency — 从聚类结果: 该文物是否在其簇中心附近
    cat_val = 0.5
    if not clustering.empty and "artifact_id" in clustering.columns:
        row_cl = clustering[clustering["artifact_id"].astype(str) == str(artifact_id)]
        if not row_cl.empty and "silhouette" in row_cl.columns:
            cat_val = float(row_cl["silhouette"].iloc[0])
        elif not row_cl.empty and "cluster_id" in clustering.columns:
            # 同簇文物数量占比作为一致性代理
            cid = row_cl["cluster_id"].iloc[0]
            same_cluster = (clustering["cluster_id"] == cid).sum()
            total = len(clustering)
            cat_val = min(1.0, same_cluster / max(total, 1) * 3)

    # 5) cultural_value_score — 从 dynasty 数量 + motif_family 覆盖度
    cult_val = 0.5
    if not merged.empty:
        row_merged = merged[merged["artifact_id"].astype(str) == str(artifact_id)]
        if not row_merged.empty:
            motif = str(row_merged["motif_family"].iloc[0] or "")
            if motif and motif not in ("nan", "无可确认装饰纹样"):
                # 该纹样在数据库中的文物数量占比
                motif_count = (merged["motif_family"].astype(str) == motif).sum()
                cult_val = min(1.0, motif_count / max(len(merged), 1) * 5)
            # 朝代跨度加分
            if "cross_dynasty_continuity_index" in row_merged.columns:
                cult_val = 0.6 * cult_val + 0.4 * float(row_merged["cross_dynasty_continuity_index"].iloc[0])

    # ── 收集原始值 ──
    raw_values = {
        "motif_clarity": round(clarity_val, 4),
        "visual_complexity": round(comp_val, 4),
        "category_consistency": round(cat_val, 4),
        "cultural_value_score": round(cult_val, 4),
        "ai_confidence_score": round(conf_val, 4),
    }

    # ── 计算数据集均值基线 ──
    baseline = _compute_baseline(frames)

    # ── 加权综合得分 ──
    weighted = sum(raw_values[d] * RADAR_WEIGHTS[d] for d in RADAR_DIMENSIONS)

    # ── 最强/最弱维度 ──
    sorted_dims = sorted(RADAR_DIMENSIONS, key=lambda d: raw_values[d])
    strongest = sorted_dims[-1]
    weakest = sorted_dims[0]

    # ── 推荐提示 ──
    hints = []
    if raw_values["motif_clarity"] > 0.7:
        hints.append("纹样清晰度高，适合精细雕刻类产品")
    if raw_values["visual_complexity"] < 0.3:
        hints.append("复杂度较低，推荐大面积重复图案应用")
    if raw_values["ai_confidence_score"] > 0.8:
        hints.append("AI识别置信度高，纹样类别确定性强")
    if raw_values["cultural_value_score"] > 0.6:
        hints.append("文化价值较高，适合文化主题商品开发")
    if raw_values["category_consistency"] > 0.6:
        hints.append("类别一致性强，纹样定位明确")
    if not hints:
        hints.append("综合指标均衡，适合多元化文创探索")

    return {
        "raw_values": raw_values,
        "baseline": baseline,
        "weighted_score": round(weighted, 4),
        "strongest_dimension": DIMENSION_LABELS[strongest],
        "weakest_dimension": DIMENSION_LABELS[weakest],
        "recommendation_hints": hints,
        "weights": RADAR_WEIGHTS,
    }


def _compute_baseline(frames: dict[str, pd.DataFrame]) -> dict[str, float]:
    """计算全数据集均值基线。"""
    features = frames.get("image_features", pd.DataFrame())
    links = frames.get("ai_motif_links", pd.DataFrame())
    merged = frames.get("merged", pd.DataFrame())
    clustering = frames.get("clustering_results", pd.DataFrame())

    baseline = {}

    # ai_confidence
    if not links.empty and "confidence" in links.columns:
        baseline["ai_confidence_score"] = round(float(links["confidence"].mean()), 4)
    else:
        baseline["ai_confidence_score"] = 0.5

    # visual_complexity
    if not features.empty and "complexity_score" in features.columns:
        baseline["visual_complexity"] = round(float(features["complexity_score"].mean()), 4)
    else:
        baseline["visual_complexity"] = 0.5

    # motif_clarity
    if not features.empty:
        edge = float(features["edge_density"].mean()) if "edge_density" in features.columns else 0.5
        sym = float(features["symmetry_score"].mean()) if "symmetry_score" in features.columns else 0.5
        baseline["motif_clarity"] = round(0.5 * edge + 0.5 * sym, 4)
    else:
        baseline["motif_clarity"] = 0.5

    # category_consistency
    if not clustering.empty and "silhouette" in clustering.columns:
        baseline["category_consistency"] = round(float(clustering["silhouette"].mean()), 4)
    else:
        baseline["category_consistency"] = 0.5

    # cultural_value_score
    baseline["cultural_value_score"] = 0.5
    if not merged.empty and "cross_dynasty_continuity_index" in merged.columns:
        baseline["cultural_value_score"] = round(float(merged["cross_dynasty_continuity_index"].mean()), 4)

    return baseline
