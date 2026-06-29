from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from src.data.crop_workflow import ensure_crop_review_schema


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
UNCERTAIN_MOTIF = "无可确认装饰纹样"

ARTIFACT_COLUMNS = {
    "museum_id": "TEXT",
    "artifact_form": "TEXT",
    "subject_theme": "TEXT",
    "is_pattern_eligible": "INTEGER DEFAULT 0",
}

ANNOTATION_COLUMNS = {
    "image_id": "TEXT",
    "motif_label_source": "TEXT",
    "motif_label_confidence": "REAL DEFAULT 0",
    "pattern_crop_verified": "INTEGER DEFAULT 0",
    "is_pattern_eligible": "INTEGER DEFAULT 0",
    "original_motif_family": "TEXT",
}


def _read_table(conn: sqlite3.Connection, table_name: str) -> pd.DataFrame:
    try:
        return pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    except Exception:
        return pd.DataFrame()


def _ensure_columns(conn: sqlite3.Connection, table_name: str, columns: dict[str, str]) -> None:
    info = pd.read_sql_query(f"PRAGMA table_info({table_name})", conn)
    existing = set(info["name"].tolist())
    for column, column_type in columns.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column} {column_type}")


def _text(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value)


def _contains(value: Any, keywords: list[str]) -> bool:
    text = _text(value)
    return any(keyword in text for keyword in keywords)


def _truthy(value: Any) -> bool:
    if value is None or pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "verified", "通过", "已复核"}


def infer_artifact_form(row: pd.Series) -> str:
    category = row.get("artifact_category")
    name = row.get("artifact_name")
    material = row.get("material")

    if _contains(name, ["陶鹰鼎", "鹰形", "鸟形", "兽形", "马形", "羊形", "动物形"]):
        return "动物造型"
    if _contains(category, ["书画"]) or _contains(name, ["书法", "绘画", "图卷", "手卷", "立轴", "山水图"]):
        return "绘画/书法"
    if _contains(category, ["纸"]) or _contains(material, ["纸"]):
        return "纸本文献"
    if _contains(category, ["青铜", "鼎", "尊", "壶", "簋"]):
        return "青铜器"
    if _contains(category, ["陶瓷", "瓷", "陶"]):
        return "陶瓷器"
    if _contains(category, ["织绣", "丝", "纺织"]):
        return "织绣服饰"
    if _contains(category, ["漆"]):
        return "漆木器"
    if _contains(category, ["玉", "石"]):
        return "玉石器"
    if _contains(category, ["金银"]):
        return "金银器"
    return "器物"


def infer_subject_theme(row: pd.Series) -> str:
    name = _text(row.get("artifact_name"))
    motif = row.get("original_motif_family", row.get("motif_family"))
    if _contains(name, ["山水", "花鸟", "人物", "故事", "佛", "菩萨", "神", "马", "鹰", "鸟", "兽"]):
        return name
    return _text(motif) if _text(motif) else "未记录题材"


def _build_museum_table(artifacts: pd.DataFrame) -> pd.DataFrame:
    names = artifacts.get("museum_name", pd.Series(dtype=str)).dropna().astype(str).drop_duplicates().tolist()
    return pd.DataFrame(
        [{"museum_id": f"M{index + 1:03d}", "museum_name": name} for index, name in enumerate(sorted(names))]
    )


def apply_pattern_taxonomy(db_path: str | Path = DB_PATH) -> dict[str, int]:
    ensure_crop_review_schema(db_path)
    conn = sqlite3.connect(db_path)
    try:
        _ensure_columns(conn, "artifacts", ARTIFACT_COLUMNS)
        _ensure_columns(conn, "motif_annotations", ANNOTATION_COLUMNS)
        _ensure_columns(conn, "artifact_images", {"museum_id": "TEXT"})
        _ensure_columns(conn, "pattern_crops", {"museum_id": "TEXT"})

        artifacts = _read_table(conn, "artifacts")
        annotations = _read_table(conn, "motif_annotations")
        images = _read_table(conn, "artifact_images")
        crops = _read_table(conn, "pattern_crops")
        if artifacts.empty:
            return {"updated_artifacts": 0, "corrected_annotations": 0, "modelable_samples": 0}

        museums = _build_museum_table(artifacts)
        museum_map = museums.set_index("museum_name")["museum_id"].to_dict() if not museums.empty else {}
        artifacts = artifacts.copy()
        artifacts["museum_id"] = artifacts["museum_name"].map(museum_map)
        artifacts["artifact_form"] = artifacts.apply(infer_artifact_form, axis=1)

        primary = annotations.drop_duplicates("artifact_id", keep="first") if "artifact_id" in annotations.columns else pd.DataFrame()
        primary_map = primary.set_index("artifact_id").to_dict(orient="index") if not primary.empty else {}
        artifacts["subject_theme"] = artifacts.apply(
            lambda row: infer_subject_theme(pd.Series({**row.to_dict(), **primary_map.get(row["artifact_id"], {})})),
            axis=1,
        )

        verified_crops = crops.loc[crops.get("verified", pd.Series(dtype=int)).map(_truthy)].copy() if not crops.empty else pd.DataFrame()
        if not verified_crops.empty and "crop_path" in verified_crops.columns:
            verified_crops = verified_crops.loc[
                verified_crops["crop_path"].notna() & (verified_crops["crop_path"].astype(str).str.len() > 0)
            ].copy()
        verified_artifact_ids = set(verified_crops.get("artifact_id", pd.Series(dtype=str)).dropna().astype(str))

        structurally_ineligible = artifacts["artifact_form"].isin(["绘画/书法", "纸本文献", "动物造型"])
        artifacts["is_pattern_eligible"] = (
            artifacts["artifact_id"].astype(str).isin(verified_artifact_ids) & ~structurally_ineligible
        ).astype(int)
        eligible_map = artifacts.set_index("artifact_id")["is_pattern_eligible"].to_dict()
        form_map = artifacts.set_index("artifact_id")["artifact_form"].to_dict()
        museum_id_map = artifacts.set_index("artifact_id")["museum_id"].to_dict()

        corrected = 0
        if not annotations.empty:
            annotations = annotations.copy()
            if "original_motif_family" not in annotations.columns:
                annotations["original_motif_family"] = annotations.get("motif_family")
            annotations["original_motif_family"] = annotations["original_motif_family"].fillna(annotations.get("motif_family"))
            before_uncertain = (annotations.get("motif_family", pd.Series(dtype=str)).astype(str) == UNCERTAIN_MOTIF).sum()
            annotations["pattern_crop_verified"] = annotations["artifact_id"].astype(str).isin(verified_artifact_ids).astype(int)
            annotations["is_pattern_eligible"] = annotations["artifact_id"].map(eligible_map).fillna(0).astype(int)
            annotations["motif_label_source"] = annotations.get("annotation_source", "课程种子标签")
            annotations["motif_label_confidence"] = pd.to_numeric(
                annotations.get("annotation_confidence", 0), errors="coerce"
            ).fillna(0)
            if "image_id" not in annotations.columns:
                annotations["image_id"] = None
            if not images.empty and "artifact_id" in images.columns:
                image_map = images.drop_duplicates("artifact_id", keep="first").set_index("artifact_id")["image_id"].to_dict()
                annotations["image_id"] = annotations["artifact_id"].map(image_map)
            annotations.loc[annotations["is_pattern_eligible"] == 0, "motif_family"] = UNCERTAIN_MOTIF
            corrected = int((annotations["motif_family"].astype(str) == UNCERTAIN_MOTIF).sum() - before_uncertain)
            annotations.to_sql("motif_annotations", conn, if_exists="replace", index=False)

        motif_map = annotations.drop_duplicates("artifact_id").set_index("artifact_id")["motif_family"].to_dict() if not annotations.empty else {}
        if not images.empty:
            images = images.copy()
            images["museum_id"] = images["artifact_id"].map(museum_id_map).fillna(images.get("museum_name", pd.Series(dtype=str)).map(museum_map))
            images["motif_family"] = images["artifact_id"].map(motif_map).fillna(images.get("motif_family"))
            images.to_sql("artifact_images", conn, if_exists="replace", index=False)
        if not crops.empty:
            crops = crops.copy()
            crops["museum_id"] = crops["artifact_id"].map(museum_id_map).fillna(crops.get("museum_name", pd.Series(dtype=str)).map(museum_map))
            crops["motif_family"] = crops["artifact_id"].map(motif_map).fillna(crops.get("motif_family"))
            ineligible_crop = crops["artifact_id"].map(form_map).isin(["绘画/书法", "纸本文献", "动物造型"])
            if "verified" in crops.columns:
                crops.loc[ineligible_crop, "verified"] = 0
            if "review_status" in crops.columns:
                crops.loc[ineligible_crop, "review_status"] = "结构性不适合"
            crops.to_sql("pattern_crops", conn, if_exists="replace", index=False)

        artifacts.to_sql("artifacts", conn, if_exists="replace", index=False)
        museums.to_sql("museums", conn, if_exists="replace", index=False)
        conn.commit()
        return {
            "updated_artifacts": int(len(artifacts)),
            "corrected_annotations": max(corrected, 0),
            "modelable_samples": int(artifacts["is_pattern_eligible"].sum()),
        }
    finally:
        conn.close()
