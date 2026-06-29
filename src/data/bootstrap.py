from __future__ import annotations

from pathlib import Path

from src.data.image_provenance import sync_image_provenance
from src.data.pattern_taxonomy import apply_pattern_taxonomy
from src.data.seed_data import build_seed_frames
from src.data.collection_store import ensure_collection_schema
from src.ai.motif_classifier import ensure_ai_tables
from src.database.connection import initialize_database, load_table


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"


def _needs_seed_refresh(artifacts) -> bool:
    """Return whether the local database is clearly stale or incomplete."""
    if artifacts is None or artifacts.empty:
        return True
    dynasty_values = {str(value).strip() for value in artifacts.get("dynasty_group", []) if str(value).strip()}
    has_seed_anchor = bool({"先秦", "秦汉"} & dynasty_values)
    return len(artifacts) < 100 or not has_seed_anchor


def ensure_database() -> Path:
    refresh = not DB_PATH.exists()
    if not refresh:
        try:
            artifacts = load_table(DB_PATH, "artifacts")
            refresh = _needs_seed_refresh(artifacts)
        except Exception:
            refresh = True
    if refresh:
        initialize_database(DB_PATH, build_seed_frames())
        sync_image_provenance(DB_PATH, force=True)
    else:
        sync_image_provenance(DB_PATH)
    ensure_collection_schema(DB_PATH)
    apply_pattern_taxonomy(DB_PATH)
    ensure_ai_tables(DB_PATH)
    return DB_PATH


def _safe_load_table(db_path: Path, table_name: str):
    try:
        return load_table(db_path, table_name)
    except Exception:
        return artifacts_empty_frame()


def artifacts_empty_frame():
    return build_seed_frames().get("artifacts").iloc[0:0].copy()


def primary_annotations(annotations):
    """Return one display annotation per artifact while preserving the raw table."""
    if annotations.empty or "artifact_id" not in annotations.columns:
        return annotations
    sort_columns = [column for column in ["is_primary", "annotation_id"] if column in annotations.columns]
    if "is_primary" in sort_columns:
        ordered = annotations.sort_values(sort_columns, ascending=[False] + [True] * (len(sort_columns) - 1))
    elif sort_columns:
        ordered = annotations.sort_values(sort_columns)
    else:
        ordered = annotations
    return ordered.drop_duplicates("artifact_id", keep="first").copy()


def primary_records(frame, key="artifact_id"):
    """Return one display row per artifact without mutating the raw table."""
    if frame.empty or key not in frame.columns:
        return frame
    return frame.drop_duplicates(key, keep="first").copy()


def ai_primary_labels(ai_motif_links):
    if ai_motif_links.empty or "artifact_id" not in ai_motif_links.columns:
        return ai_motif_links
    frame = ai_motif_links.copy()
    if "final_confidence" not in frame.columns:
        frame["final_confidence"] = frame.get("confidence", 0)
    frame["final_confidence"] = frame["final_confidence"].fillna(frame.get("confidence", 0)).fillna(0)
    unknown = {"其他/未识别", "无可确认装饰纹样", "暂无可确认纹样"}
    frame["is_unknown_label"] = frame["motif_label"].astype(str).isin(unknown)
    ordered = frame.sort_values(["artifact_id", "is_unknown_label", "final_confidence"], ascending=[True, True, False])
    primary = ordered.drop_duplicates("artifact_id", keep="first").copy()
    label_lists = (
        ordered.groupby("artifact_id")["motif_label"]
        .apply(lambda values: "、".join(dict.fromkeys(str(value) for value in values if str(value).strip())))
        .reset_index(name="ai_motif_labels")
    )
    primary = primary.merge(label_lists, on="artifact_id", how="left")
    rename_map = {
        "motif_label": "ai_primary_motif",
        "confidence": "ai_qwen_confidence",
        "final_confidence": "ai_final_confidence",
        "confidence_level": "ai_confidence_level",
        "visual_evidence": "ai_visual_evidence",
        "text_evidence": "ai_text_evidence",
        "cluster_id": "ai_cluster_id",
    }
    keep = ["artifact_id"] + [column for column in rename_map if column in primary.columns] + ["ai_motif_labels"]
    return primary[keep].rename(columns=rename_map)


def merge_ai_display_labels(merged, ai_labels):
    if merged.empty or ai_labels.empty:
        return merged
    result = merged.merge(ai_labels, on="artifact_id", how="left")
    has_ai = result.get("ai_primary_motif").notna() if "ai_primary_motif" in result.columns else False
    old_unknown = result.get("motif_family", "").astype(str).isin(["无可确认装饰纹样", "其他/未识别", ""])
    if "ai_primary_motif" in result.columns:
        result.loc[has_ai & old_unknown, "motif_family"] = result.loc[has_ai & old_unknown, "ai_primary_motif"]
    return result


def load_project_frames() -> dict:
    db_path = ensure_database()
    artifacts_raw = load_table(db_path, "artifacts")
    annotations = load_table(db_path, "motif_annotations")
    features_raw = load_table(db_path, "pattern_features")
    products = load_table(db_path, "cultural_products")
    artifact_images = load_table(db_path, "artifact_images")
    pattern_crops = load_table(db_path, "pattern_crops")
    image_sources = load_table(db_path, "image_sources")
    image_audit = load_table(db_path, "image_audit")
    ai_predictions = _safe_load_table(db_path, "ai_motif_predictions")
    ai_motif_links = _safe_load_table(db_path, "artifact_motif_links")
    artifact_forms = _safe_load_table(db_path, "artifact_forms")
    api_usage_logs = _safe_load_table(db_path, "api_usage_logs")
    image_features = _safe_load_table(db_path, "image_features")
    clustering_results = _safe_load_table(db_path, "clustering_results")
    try:
        museums = load_table(db_path, "museums")
    except Exception:
        museums = artifacts_raw.iloc[0:0].copy()

    artifacts = primary_records(artifacts_raw)
    computed_features = primary_records(image_features, key="artifact_id")
    if computed_features.empty:
        features = primary_records(features_raw)
    else:
        features = primary_records(features_raw).merge(
            computed_features,
            on="artifact_id",
            how="outer",
            suffixes=("", "_computed"),
        )
        for column in [
            "complexity_score",
            "symmetry_score",
            "edge_density",
            "color_entropy",
            "texture_contrast",
            "repetition_score",
            "texture_richness",
            "saturation_mean",
            "brightness_mean",
            "texture_homogeneity",
            "texture_energy",
            "lbp_entropy",
            "contour_complexity",
            "pattern_density",
            "image_id",
        ]:
            computed = f"{column}_computed"
            if computed in features.columns:
                if column in features.columns:
                    features[column] = features[computed].combine_first(features[column])
                else:
                    features[column] = features[computed]
    annotation_primary = primary_annotations(annotations)
    merged = artifacts.merge(annotation_primary, on="artifact_id", how="left").merge(
        features, on="artifact_id", how="left"
    )
    merged = merge_ai_display_labels(merged, ai_primary_labels(ai_motif_links))
    for base_column in ["image_id", "is_pattern_eligible"]:
        candidates = [column for column in [base_column, f"{base_column}_x", f"{base_column}_y"] if column in merged.columns]
        if candidates:
            merged[base_column] = merged[candidates].bfill(axis=1).iloc[:, 0]
    for base_column in ["verified", "pattern_crop_verified"]:
        candidates = [column for column in [base_column, f"{base_column}_x", f"{base_column}_y"] if column in merged.columns]
        if candidates:
            merged[base_column] = merged[candidates].bfill(axis=1).iloc[:, 0]
    return {
        "artifacts": artifacts,
        "artifacts_raw": artifacts_raw,
        "annotations": annotations,
        "annotation_primary": annotation_primary,
        "features": features,
        "features_raw": features_raw,
        "products": products,
        "artifact_images": artifact_images,
        "pattern_crops": pattern_crops,
        "image_sources": image_sources,
        "image_audit": image_audit,
        "ai_predictions": ai_predictions,
        "ai_motif_links": ai_motif_links,
        "artifact_forms": artifact_forms,
        "api_usage_logs": api_usage_logs,
        "image_features": image_features,
        "clustering_results": clustering_results,
        "museums": museums,
        "merged": merged,
    }
