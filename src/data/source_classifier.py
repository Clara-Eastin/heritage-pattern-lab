"""统一数据来源分类与有效博物馆查询。"""

from __future__ import annotations

import pandas as pd


def _get_image_path_series(df: pd.DataFrame):
    """安全获取图片路径Series，兼容多种列名。"""
    for column in ("image_path", "local_image_path", "local_path"):
        if column in df.columns:
            return df[column].fillna("").astype(str).str.strip()
    return pd.Series("", index=df.index, dtype="object")


def _has_image(df: pd.DataFrame) -> pd.Series:
    """返回布尔Series：是否有有效图片路径。"""
    s = _get_image_path_series(df)
    return (s != "") & (s != "nan") & s.notna()


def classify_source(artifact_id: str) -> str:
    """根据 artifact_id 前缀分类数据来源。"""
    aid = str(artifact_id)
    if aid.startswith("PM"):
        return "official_museum"
    if aid.startswith("NM"):
        return "official_museum"
    if aid.startswith("WD"):
        return "unverified_open_data"
    if aid.startswith("HP"):
        return "seed_demo"
    if aid.startswith("UP"):
        return "user_upload"
    return "unverified_open_data"


def is_official(artifact_id: str) -> bool:
    return classify_source(artifact_id) == "official_museum"


def is_seed(artifact_id: str) -> bool:
    return classify_source(artifact_id) == "seed_demo"


def _safe_col(df: pd.DataFrame, col: str):
    """安全获取列，不存在返回空Series。"""
    if col in df.columns:
        return df[col]
    return pd.Series(pd.NA, index=df.index, dtype="object")


def get_active_museum_ids(merged: pd.DataFrame) -> list[str]:
    """返回有官方真实图片的博物馆ID列表。"""
    if merged.empty:
        return []
    if "artifact_id" not in merged.columns:
        return []
    official_mask = merged["artifact_id"].apply(is_official)
    official = merged.loc[official_mask]
    if official.empty:
        return []
    img_mask = _has_image(official)
    museum_col = _safe_col(official, "museum_id")
    active = museum_col.loc[img_mask].dropna().unique().tolist()
    return sorted(active)


def get_active_museum_names(merged: pd.DataFrame) -> list[str]:
    """返回有官方真实图片的博物馆名称列表。"""
    if merged.empty:
        return []
    if "artifact_id" not in merged.columns:
        return []
    official_mask = merged["artifact_id"].apply(is_official)
    official = merged.loc[official_mask]
    if official.empty:
        return []
    img_mask = _has_image(official)
    museum_col = _safe_col(official, "museum_name")
    names = museum_col.loc[img_mask].dropna().unique().tolist()
    return sorted(names)


def filter_by_source(merged: pd.DataFrame, sources: list[str]) -> pd.DataFrame:
    """按来源类型过滤。sources 如 ['official_museum', 'unverified_open_data']。"""
    if merged.empty:
        return merged.copy()
    mask = merged["artifact_id"].apply(lambda x: classify_source(x) in sources)
    return merged.loc[mask].copy()


def core_model_ready(merged: pd.DataFrame) -> pd.DataFrame:
    """核心纹样模型数据：official + 有图片 + 有evidence。"""
    return filter_by_source(merged, ["official_museum"])
