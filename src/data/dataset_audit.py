from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from src.data.source_registry import core_source_registry_frame
from src.database.connection import load_table


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
UNCERTAIN_MOTIF = "无可确认装饰纹样"


def _safe_table(db_path: str | Path, table_name: str) -> pd.DataFrame:
    try:
        return load_table(db_path, table_name)
    except Exception:
        return pd.DataFrame()


def _truthy(value: Any) -> bool:
    if value is None or pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "verified", "通过", "已复核"}


def verified_crop_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    crops = _safe_table(db_path, "pattern_crops")
    if crops.empty or "verified" not in crops.columns:
        return crops.iloc[0:0].copy()

    verified = crops.loc[crops["verified"].map(_truthy)].copy()
    if "crop_path" in verified.columns:
        verified = verified.loc[
            verified["crop_path"].notna() & (verified["crop_path"].astype(str).str.len() > 0)
        ].copy()
    for role_column in ["image_role", "crop_role"]:
        if role_column in verified.columns:
            role = verified[role_column].fillna("").astype(str)
            verified = verified.loc[~role.str.contains("同类参考|reference", case=False, regex=True)].copy()
    return verified


def modelable_pattern_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    artifacts = _safe_table(db_path, "artifacts")
    annotations = _safe_table(db_path, "motif_annotations")
    crops = verified_crop_frame(db_path)
    features = _safe_table(db_path, "pattern_features")
    if artifacts.empty or annotations.empty or crops.empty:
        return pd.DataFrame()

    eligible_ids = set(crops["artifact_id"].dropna().astype(str))
    artifacts = artifacts.loc[artifacts["artifact_id"].astype(str).isin(eligible_ids)].copy()
    annotations = annotations.loc[annotations["artifact_id"].astype(str).isin(eligible_ids)].copy()
    if "is_pattern_eligible" in annotations.columns:
        annotations = annotations.loc[annotations["is_pattern_eligible"].map(_truthy)].copy()
    if "motif_family" in annotations.columns:
        annotations = annotations.loc[annotations["motif_family"].fillna("").astype(str) != UNCERTAIN_MOTIF].copy()
    if artifacts.empty or annotations.empty:
        return pd.DataFrame()

    merged = artifacts.merge(
        annotations.drop_duplicates("artifact_id"),
        on="artifact_id",
        how="inner",
        suffixes=("", "_annotation"),
    )
    merged = merged.merge(
        crops.drop_duplicates("artifact_id"),
        on="artifact_id",
        how="inner",
        suffixes=("", "_crop"),
    )
    if not features.empty and "artifact_id" in features.columns:
        merged = merged.merge(
            features.drop_duplicates("artifact_id"),
            on="artifact_id",
            how="left",
            suffixes=("", "_feature"),
        )
    merged["pattern_crop_verified"] = 1
    merged["is_pattern_eligible"] = 1
    merged["verified"] = 1
    merged["image_role"] = "纹样裁剪图"
    return merged


def missing_image_status_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    artifacts = _safe_table(db_path, "artifacts")
    images = _safe_table(db_path, "artifact_images")
    audits = _safe_table(db_path, "image_audit")
    columns = ["artifact_id", "文物名称", "博物馆", "历史阶段", "纹样类型", "补图状态", "原因", "source_url"]
    if artifacts.empty:
        return pd.DataFrame(columns=columns)

    image_ids = set(images.get("artifact_id", pd.Series(dtype=str)).dropna().astype(str))
    audit_map: dict[str, dict[str, Any]] = {}
    if not audits.empty and "artifact_id" in audits.columns:
        latest = audits.drop_duplicates("artifact_id", keep="last")
        audit_map = latest.set_index("artifact_id").to_dict(orient="index")

    rows: list[dict[str, Any]] = []
    for _, row in artifacts.iterrows():
        artifact_id = str(row.get("artifact_id", ""))
        if artifact_id in image_ids:
            status = "已有真实原图"
            reason = "artifact_images 表中存在可追溯原文物图像"
        else:
            audit = audit_map.get(artifact_id, {})
            issue_type = str(audit.get("issue_type", ""))
            source_url = str(row.get("source_url", "") or "")
            image_url = str(row.get("image_url", "") or "")
            if issue_type == "reference_as_original":
                status = "只有同类参考图"
                reason = "原先绑定的是同类参考图，已解除作为原图的关联"
            elif source_url.startswith("http") or image_url.startswith("http"):
                status = "可从官方馆藏页补图"
                reason = "已有可追溯来源链接，但本地尚无可信图片文件"
            else:
                status = "暂时无法补图"
                reason = "缺少可追溯来源或原图链接，不能用占位图替代"
        rows.append(
            {
                "artifact_id": artifact_id,
                "文物名称": row.get("artifact_name"),
                "博物馆": row.get("museum_name"),
                "历史阶段": row.get("dynasty_group"),
                "纹样类型": row.get("motif_family"),
                "补图状态": status,
                "原因": reason,
                "source_url": row.get("source_url"),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def per_museum_scope_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    artifacts = _safe_table(db_path, "artifacts")
    images = _safe_table(db_path, "artifact_images")
    crops = _safe_table(db_path, "pattern_crops")
    verified = verified_crop_frame(db_path)
    modelable = modelable_pattern_frame(db_path)
    columns = ["博物馆", "清洗后馆藏数", "有真实原图数", "裁剪候选数", "已复核裁剪数", "可建模纹样数"]
    if artifacts.empty or "museum_name" not in artifacts.columns:
        return pd.DataFrame(columns=columns)

    artifact_counts = artifacts.groupby("museum_name").size().rename("清洗后馆藏数")
    image_counts = (
        images.groupby("museum_name").size().rename("有真实原图数")
        if "museum_name" in images.columns and not images.empty
        else pd.Series(dtype=int, name="有真实原图数")
    )
    crop_counts = (
        crops.groupby("museum_name").size().rename("裁剪候选数")
        if "museum_name" in crops.columns and not crops.empty
        else pd.Series(dtype=int, name="裁剪候选数")
    )
    verified_counts = (
        verified.groupby("museum_name").size().rename("已复核裁剪数")
        if "museum_name" in verified.columns and not verified.empty
        else pd.Series(dtype=int, name="已复核裁剪数")
    )
    modelable_counts = (
        modelable.groupby("museum_name").size().rename("可建模纹样数")
        if "museum_name" in modelable.columns and not modelable.empty
        else pd.Series(dtype=int, name="可建模纹样数")
    )
    frame = (
        pd.concat([artifact_counts, image_counts, crop_counts, verified_counts, modelable_counts], axis=1)
        .fillna(0)
        .astype(int)
        .reset_index()
        .rename(columns={"museum_name": "博物馆"})
    )
    if "博物馆" not in frame.columns and len(frame.columns) > 0:
        frame = frame.rename(columns={frame.columns[0]: "博物馆"})
    return frame[columns].sort_values("清洗后馆藏数", ascending=False).reset_index(drop=True)


def raw_crawl_record_count(db_path: str | Path = DB_PATH) -> int:
    with sqlite3.connect(db_path) as conn:
        tables = pd.read_sql_query("SELECT name FROM sqlite_master WHERE type='table'", conn)["name"].tolist()
    if "raw_artifacts" in tables:
        return len(_safe_table(db_path, "raw_artifacts"))
    return len(_safe_table(db_path, "artifacts"))


def dataset_scope_summary(db_path: str | Path = DB_PATH) -> dict[str, Any]:
    artifacts = _safe_table(db_path, "artifacts")
    images = _safe_table(db_path, "artifact_images")
    crops = _safe_table(db_path, "pattern_crops")
    features = _safe_table(db_path, "pattern_features")
    registry = core_source_registry_frame()
    configured_names = set(registry["博物馆"].dropna().astype(str)) if "博物馆" in registry.columns else set()
    acquired_names = set(artifacts.get("museum_name", pd.Series(dtype=str)).dropna().astype(str))
    verified = verified_crop_frame(db_path)
    modelable = modelable_pattern_frame(db_path)
    verified_image_ids = (
        set(verified.get("image_id", pd.Series(dtype=str)).dropna().astype(str))
        if not verified.empty and "image_id" in verified.columns
        else set()
    )
    feature_image_count = (
        int(features["image_id"].dropna().astype(str).isin(verified_image_ids).sum())
        if not features.empty and "image_id" in features.columns and verified_image_ids
        else 0
    )
    return {
        "configured_museum_count": int(len(configured_names)),
        "acquired_museum_count": int(len(acquired_names)),
        "raw_crawl_record_count": int(raw_crawl_record_count(db_path)),
        "cleaned_artifact_count": int(len(artifacts)),
        "real_original_image_count": int(len(images)),
        "missing_original_image_count": int(max(len(artifacts) - len(images), 0)),
        "pattern_crop_count": int(len(crops)),
        "verified_pattern_crop_count": int(len(verified)),
        "modelable_motif_sample_count": int(len(modelable)),
        "image_backed_feature_count": feature_image_count,
        "per_museum": per_museum_scope_frame(db_path),
        "missing_image_status": missing_image_status_frame(db_path),
        "metric_explanation": {
            "cleaned_artifact_count": "清洗后馆藏记录数：artifacts 表去重后的文物记录，不等于可建模纹样样本。",
            "modelable_motif_sample_count": "可进入建模的纹样样本数：仅统计 verified=true 的真实纹样裁剪图。",
            "raw_crawl_record_count": "原始抓取记录数：若未保留 raw_artifacts 表，则以清洗后馆藏数作为可追溯下限。",
        },
    }


def print_dataset_scope(db_path: str | Path = DB_PATH) -> None:
    summary = dataset_scope_summary(db_path)
    for key in [
        "configured_museum_count",
        "acquired_museum_count",
        "raw_crawl_record_count",
        "cleaned_artifact_count",
        "real_original_image_count",
        "pattern_crop_count",
        "verified_pattern_crop_count",
        "modelable_motif_sample_count",
    ]:
        print(f"{key}: {summary[key]}")
    print("\nper_museum:")
    print(summary["per_museum"].to_string(index=False))
    print("\nmissing_image_status:")
    print(summary["missing_image_status"]["补图状态"].value_counts().to_string())
