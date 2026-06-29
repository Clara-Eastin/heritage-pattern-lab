from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
IMAGE_MODEL_VERSION = "heritage-image-features-v1"


def _normal_path(path_value: Any) -> str:
    if path_value is None or pd.isna(path_value):
        return ""
    return str(path_value).replace("\\", "/").strip()


def is_reference_image_path(path_value: Any) -> bool:
    return "assets/real_motifs/" in _normal_path(path_value).lower()


def is_generated_placeholder_path(path_value: Any) -> bool:
    value = _normal_path(path_value).lower()
    return bool(value) and (
        value.endswith(".svg") or "assets/motifs/" in value or "/motif_" in value or value.startswith("motif_")
    )


def is_generated_or_reference_image(path_value: Any) -> bool:
    return is_generated_placeholder_path(path_value) or is_reference_image_path(path_value)


def _absolute_path(path_value: Any) -> Path | None:
    value = _normal_path(path_value)
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def resolve_trusted_image_path(path_value: Any) -> str | None:
    if not path_value or is_generated_or_reference_image(path_value):
        return None
    path = _absolute_path(path_value)
    if path and path.exists() and path.is_file():
        return str(path)
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _image_size(path: Path) -> tuple[int | None, int | None]:
    try:
        with Image.open(path) as image:
            return image.size
    except Exception:
        return None, None


def _read_table(conn: sqlite3.Connection, table_name: str) -> pd.DataFrame:
    try:
        return pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    except Exception:
        return pd.DataFrame()


def _dedupe_by_artifact(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    if frame.empty or "artifact_id" not in frame.columns:
        return frame, 0
    before = len(frame)
    deduped = frame.drop_duplicates("artifact_id", keep="first").copy()
    return deduped, before - len(deduped)


def _truthy(value: Any) -> bool:
    if value is None or pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "verified", "通过", "已复核"}


def ensure_image_tables(db_path: str | Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS artifact_images (
                image_id TEXT PRIMARY KEY,
                artifact_id TEXT NOT NULL,
                museum_name TEXT,
                artifact_name TEXT,
                dynasty_group TEXT,
                motif_family TEXT,
                image_role TEXT,
                image_path TEXT NOT NULL,
                source_url TEXT,
                source_image_url TEXT,
                copyright_note TEXT,
                crawl_time TEXT,
                is_original_image INTEGER,
                is_manual_crop INTEGER,
                image_sha256 TEXT,
                width INTEGER,
                height INTEGER,
                audit_status TEXT,
                audit_note TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pattern_crops (
                crop_id TEXT PRIMARY KEY,
                image_id TEXT,
                artifact_id TEXT NOT NULL,
                crop_path TEXT NOT NULL,
                motif_family TEXT,
                crop_sha256 TEXT,
                width INTEGER,
                height INTEGER,
                is_manual_crop INTEGER,
                audit_status TEXT,
                audit_note TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS image_sources (
                source_id TEXT PRIMARY KEY,
                image_id TEXT,
                artifact_id TEXT,
                source_url TEXT,
                image_url TEXT,
                provider TEXT,
                copyright_note TEXT,
                crawl_time TEXT,
                usage_scope TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS image_audit (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_time TEXT,
                artifact_id TEXT,
                issue_type TEXT,
                issue_detail TEXT,
                old_image_path TEXT,
                action TEXT,
                audit_status TEXT
            )
            """
        )
        features = _read_table(conn, "pattern_features")
        for column, column_type in {
            "image_id": "TEXT",
            "feature_model_version": "TEXT",
            "feature_source_type": "TEXT",
        }.items():
            if not features.empty and column not in features.columns:
                conn.execute(f"ALTER TABLE pattern_features ADD COLUMN {column} {column_type}")
        conn.commit()
    finally:
        conn.close()

    from src.data.crop_workflow import ensure_crop_review_schema

    ensure_crop_review_schema(db_path)


def _link_issue(row: pd.Series, path_column: str = "image_path") -> tuple[str | None, str | None]:
    path_value = row.get(path_column)
    if not _normal_path(path_value):
        return "missing_image", "未记录本地图像路径"
    if is_reference_image_path(path_value):
        return "reference_as_original", "同类参考图不能作为该文物原图"
    if is_generated_placeholder_path(path_value):
        return "generated_placeholder", "程序生成示意图不能作为真实馆藏图像"
    if resolve_trusted_image_path(path_value) is None:
        return "missing_local_file", "本地图像文件不存在或不可访问"
    if not str(row.get("source_url", "")).startswith("http"):
        return "missing_source_url", "缺少可追溯来源链接"
    return None, None


def sync_image_provenance(db_path: str | Path = DB_PATH, force: bool = False) -> dict[str, Any]:
    ensure_image_tables(db_path)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(db_path)
    try:
        artifacts = _read_table(conn, "artifacts")
        annotations = _read_table(conn, "motif_annotations")
        features = _read_table(conn, "pattern_features")
        if artifacts.empty:
            return {"stats": {}}

        artifacts, artifact_duplicates = _dedupe_by_artifact(artifacts)
        annotations, annotation_duplicates = _dedupe_by_artifact(annotations)
        features, feature_duplicates = _dedupe_by_artifact(features)
        if artifact_duplicates:
            artifacts.to_sql("artifacts", conn, if_exists="replace", index=False)
        if annotation_duplicates:
            annotations.to_sql("motif_annotations", conn, if_exists="replace", index=False)
        if feature_duplicates:
            features.to_sql("pattern_features", conn, if_exists="replace", index=False)

        annotation_one = (
            annotations.drop_duplicates("artifact_id", keep="first")
            if "artifact_id" in annotations.columns
            else pd.DataFrame(columns=["artifact_id"])
        )
        annotation_cols = [c for c in ["artifact_id", "motif_family", "crop_path"] if c in annotation_one.columns]
        merged = artifacts.merge(annotation_one[annotation_cols], on="artifact_id", how="left") if annotation_cols else artifacts

        existing = _read_table(conn, "artifact_images")
        trusted_mask = (
            merged["image_path"].map(resolve_trusted_image_path).notna()
            if "image_path" in merged.columns
            else pd.Series(False, index=merged.index)
        )
        expected_count = int(trusted_mask.sum())
        if not force and not existing.empty and len(existing) == expected_count:
            return audit_image_links(db_path)

        image_rows: list[dict[str, Any]] = []
        source_rows: list[dict[str, Any]] = []
        audit_rows: list[dict[str, Any]] = []
        feature_image_map: dict[str, str] = {}
        unlink_ids: set[str] = set()

        for _, row in merged.iterrows():
            artifact_id = str(row["artifact_id"])
            issue_type, issue_detail = _link_issue(row, "image_path")
            if issue_type:
                unlink_ids.add(artifact_id)
                audit_rows.append(
                    {
                        "audit_time": now,
                        "artifact_id": artifact_id,
                        "issue_type": issue_type,
                        "issue_detail": issue_detail,
                        "old_image_path": _normal_path(row.get("image_path")),
                        "action": "解除真实图片关联，保留为非图像样本",
                        "audit_status": "已处理",
                    }
                )
                continue

            image_path = Path(resolve_trusted_image_path(row.get("image_path")) or "")
            image_id = f"IMG_{artifact_id}"
            feature_image_map[artifact_id] = image_id
            width, height = _image_size(image_path)
            image_rows.append(
                {
                    "image_id": image_id,
                    "artifact_id": artifact_id,
                    "museum_name": row.get("museum_name"),
                    "artifact_name": row.get("artifact_name"),
                    "dynasty_group": row.get("dynasty_group"),
                    "motif_family": row.get("motif_family"),
                    "image_role": "原文物图片",
                    "image_path": _normal_path(row.get("image_path")),
                    "source_url": row.get("source_url"),
                    "source_image_url": row.get("image_url"),
                    "copyright_note": row.get("copyright_note"),
                    "crawl_time": row.get("crawl_time"),
                    "is_original_image": 1,
                    "is_manual_crop": 0,
                    "image_sha256": _sha256_file(image_path),
                    "width": width,
                    "height": height,
                    "audit_status": "通过",
                    "audit_note": "本地图像存在，来源链接可追溯",
                }
            )
            source_rows.append(
                {
                    "source_id": f"SRC_{image_id}",
                    "image_id": image_id,
                    "artifact_id": artifact_id,
                    "source_url": row.get("source_url"),
                    "image_url": row.get("image_url"),
                    "provider": "Wikidata/Commons 或公开馆藏页面",
                    "copyright_note": row.get("copyright_note"),
                    "crawl_time": row.get("crawl_time"),
                    "usage_scope": "课程研究展示；版权以原始来源页面为准",
                }
            )

        if unlink_ids:
            mask = artifacts["artifact_id"].astype(str).isin(unlink_ids)
            for column in ["image_path", "local_image_path"]:
                if column in artifacts.columns:
                    artifacts.loc[mask, column] = None
            artifacts.to_sql("artifacts", conn, if_exists="replace", index=False)

        pd.DataFrame(image_rows).to_sql("artifact_images", conn, if_exists="replace", index=False)
        pd.DataFrame(source_rows).to_sql("image_sources", conn, if_exists="replace", index=False)
        pd.DataFrame(audit_rows).to_sql("image_audit", conn, if_exists="replace", index=False)

        if not features.empty:
            features = features.copy()
            features["image_id"] = features["artifact_id"].astype(str).map(feature_image_map)
            features["feature_model_version"] = features["image_id"].map(
                lambda value: IMAGE_MODEL_VERSION if isinstance(value, str) and value else None
            )
            features["feature_source_type"] = features["image_id"].map(
                lambda value: "原文物图片特征暂不入模" if isinstance(value, str) and value else "非图像种子指标"
            )
            features.to_sql("pattern_features", conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    return audit_image_links(db_path)


def audit_image_links(db_path: str | Path = DB_PATH) -> dict[str, Any]:
    ensure_image_tables(db_path)
    conn = sqlite3.connect(db_path)
    try:
        artifacts = _read_table(conn, "artifacts")
        artifact_images = _read_table(conn, "artifact_images")
        pattern_crops = _read_table(conn, "pattern_crops")
        image_audit = _read_table(conn, "image_audit")
        image_sources = _read_table(conn, "image_sources")
        features = _read_table(conn, "pattern_features")
    finally:
        conn.close()

    duplicate_groups = 0
    if not artifact_images.empty and "image_sha256" in artifact_images.columns:
        counts = artifact_images["image_sha256"].dropna().value_counts()
        duplicate_groups = int((counts > 1).sum())

    stats = {
        "total_samples": int(len(artifacts)),
        "real_original_images": int(len(artifact_images)),
        "real_motif_crops": int(len(pattern_crops)),
        "missing_images": int(max(len(artifacts) - len(artifact_images), 0)),
        "mismatches": int(len(image_audit)),
        "duplicate_image_groups": duplicate_groups,
        "image_backed_features": int(features["image_id"].notna().sum()) if "image_id" in features else 0,
        "feature_rows_without_image": int(features["image_id"].isna().sum()) if "image_id" in features else int(len(features)),
    }
    return {
        "stats": stats,
        "artifact_images": artifact_images,
        "pattern_crops": pattern_crops,
        "image_sources": image_sources,
        "image_audit": image_audit,
    }


def has_verified_pattern_crop(row: pd.Series) -> bool:
    crop_path = _normal_path(row.get("crop_path"))
    if not crop_path:
        return False
    if is_generated_or_reference_image(crop_path):
        return False
    if not (_truthy(row.get("verified")) or _truthy(row.get("pattern_crop_verified"))):
        return False
    role = str(row.get("image_role", row.get("crop_role", "纹样裁剪图")))
    if "同类参考" in role or "reference" in role.lower():
        return False
    return resolve_trusted_image_path(crop_path) is not None


def has_image_backed_features(row: pd.Series) -> bool:
    return has_verified_pattern_crop(row) and row.get("feature_source_type") == "真实纹样裁剪特征"
