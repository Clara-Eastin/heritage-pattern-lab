from __future__ import annotations

import numpy as np
import pandas as pd


FEATURE_COLUMNS = [
    "color_entropy",
    "saturation_mean",
    "brightness_mean",
    "edge_density",
    "symmetry_score",
    "texture_contrast",
    "texture_homogeneity",
    "texture_energy",
    "lbp_entropy",
    "contour_complexity",
    "pattern_density",
    "complexity_score",
]

UNCERTAIN_MOTIF = "无可确认装饰纹样"


def _truthy(value) -> bool:
    if value is None or pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "verified", "通过", "已复核"}


def modelable_features_only(features: pd.DataFrame) -> pd.DataFrame:
    """Keep only verified feature rows derived from real motif crops."""
    if features.empty:
        return features.copy()

    frame = features.copy()
    mask = pd.Series(True, index=frame.index)

    required_truthy = [
        column for column in ["is_pattern_eligible", "pattern_crop_verified", "verified"] if column in frame.columns
    ]
    if required_truthy:
        for column in required_truthy:
            mask &= frame[column].map(_truthy)
    else:
        mask &= False

    if "feature_source_type" in frame.columns:
        source_type = frame["feature_source_type"].fillna("").astype(str)
        mask &= source_type.eq("真实纹样裁剪特征")

    if "image_role" in frame.columns:
        role = frame["image_role"].fillna("").astype(str)
        mask &= role.str.contains("纹样裁剪图|motif crop|pattern crop", case=False, regex=True)
        mask &= ~role.str.contains("同类参考|reference", case=False, regex=True)

    if "crop_path" in frame.columns:
        mask &= frame["crop_path"].fillna("").astype(str).str.len() > 0

    if "motif_family" in frame.columns:
        motif = frame["motif_family"].fillna("").astype(str)
        mask &= motif.ne(UNCERTAIN_MOTIF)

    if "image_id" in frame.columns:
        mask &= frame["image_id"].fillna("").astype(str).str.len() > 0

    return frame.loc[mask].copy()


def feature_matrix(features: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    features = modelable_features_only(features)
    available = [column for column in FEATURE_COLUMNS if column in features.columns]
    if features.empty or not available:
        return pd.DataFrame(columns=["artifact_id"] + available), np.empty((0, len(available)))
    matrix = features[available].astype(float).to_numpy()
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0)
    std[std == 0] = 1
    return features[["artifact_id"] + available].copy(), (matrix - mean) / std


def find_similar_patterns(query_id: str, features: pd.DataFrame, top_k: int = 6) -> pd.DataFrame:
    ids, matrix = feature_matrix(features)
    if ids.empty or matrix.size == 0:
        return pd.DataFrame(columns=["artifact_id", "similarity"])
    matches = np.where(ids["artifact_id"].to_numpy() == query_id)[0]
    if len(matches) == 0:
        return pd.DataFrame(columns=["artifact_id", "similarity"])
    q = matrix[matches[0]]
    denominator = np.linalg.norm(matrix, axis=1) * np.linalg.norm(q)
    denominator[denominator == 0] = 1
    similarity = matrix @ q / denominator
    result = ids[["artifact_id"]].copy()
    result["similarity"] = similarity
    result = result[result["artifact_id"] != query_id]
    return result.sort_values("similarity", ascending=False).head(top_k).reset_index(drop=True)
