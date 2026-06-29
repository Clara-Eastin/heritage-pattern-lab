from __future__ import annotations

import argparse
import json
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.ai.motif_rules import rule_labels as external_rule_labels
from src.ai.motif_rules import standardize_label as external_standardize_label
from src.ai.qwen_vl_client import DEFAULT_MODEL, QwenVLClient, redact_secret
from src.models.fusion_classifier import (
    compute_and_store_image_features,
    ensure_fusion_tables,
    fuse_existing_predictions,
    run_feature_clustering,
    upsert_image_features,
)


MODEL_NAME = DEFAULT_MODEL
PROMPT_VERSION = "v1"
ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"

LABEL_ALIASES = {
    "饕餮纹": "兽面纹",
    "兽面": "兽面纹",
    "兽面纹": "兽面纹",
    "云雷": "云雷纹",
    "云雷纹": "云雷纹",
    "几何": "几何纹",
    "几何纹": "几何纹",
    "动物": "动物纹",
    "动物纹": "动物纹",
    "植物": "植物纹",
    "植物纹": "植物纹",
    "莲花": "莲花纹",
    "莲花纹": "莲花纹",
    "缠枝": "缠枝纹",
    "缠枝纹": "缠枝纹",
    "缠枝花卉": "缠枝纹",
    "龙凤": "龙凤纹",
    "龙凤纹": "龙凤纹",
    "人物": "人物故事纹",
    "人物故事": "人物故事纹",
    "人物故事纹": "人物故事纹",
    "山水": "山水自然纹",
    "山水自然": "山水自然纹",
    "山水自然纹": "山水自然纹",
    "文字": "文字吉祥纹",
    "文字吉祥": "文字吉祥纹",
    "文字吉祥纹": "文字吉祥纹",
    "海水江崖": "海水江崖纹",
    "海水江崖纹": "海水江崖纹",
    "其他": "其他/未识别",
    "未识别": "其他/未识别",
    "其他/未识别": "其他/未识别",
}

RULE_KEYWORDS = {
    "兽面纹": ["兽面", "饕餮"],
    "云雷纹": ["云雷", "雷纹", "回纹"],
    "龙凤纹": ["龙凤", "龙纹", "凤纹", "夔龙", "蟠龙"],
    "莲花纹": ["莲花", "莲瓣", "荷花"],
    "缠枝纹": ["缠枝", "卷草", "花卉"],
    "海水江崖纹": ["海水江崖", "海水", "江崖"],
    "人物故事纹": ["人物", "故事", "仕女", "婴戏"],
    "文字吉祥纹": ["吉祥", "寿", "福", "铭文", "文字"],
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def strip_markdown_fence(text: str) -> str:
    value = text.strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        value = "\n".join(lines).strip()
    return value


def parse_qwen_json_response(text: str) -> dict[str, Any]:
    value = strip_markdown_fence(text)
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        start = value.find("{")
        end = value.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(value[start : end + 1])
            except json.JSONDecodeError as exc:
                raise ValueError("模型返回内容不是可解析 JSON。") from exc
        raise ValueError("模型返回内容不是可解析 JSON。")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def standardize_label(label: Any) -> str:
    return external_standardize_label(label)


def _confidence(value: Any) -> float:
    try:
        numeric = float(value)
    except Exception:
        numeric = 0.0
    return round(max(0.0, min(1.0, numeric)), 4)


def _rule_labels(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    return external_rule_labels(metadata)


def normalize_prediction(raw: dict[str, Any], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    motif_items = raw.get("motif_labels") or []
    if not isinstance(motif_items, list):
        motif_items = []
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in motif_items:
        if not isinstance(item, dict):
            continue
        label = standardize_label(item.get("label"))
        if not label or label in seen:
            continue
        seen.add(label)
        normalized.append(
            {
                "label": label,
                "confidence": _confidence(item.get("confidence")),
                "visual_evidence": str(item.get("visual_evidence", "") or "").strip(),
                "text_evidence": str(item.get("text_evidence", "") or "").strip(),
            }
        )
    if metadata:
        for item in _rule_labels(metadata):
            if item["label"] not in seen:
                seen.add(item["label"])
                normalized.append(item)
    if not normalized:
        normalized = [
            {
                "label": "其他/未识别",
                "confidence": 0.0,
                "visual_evidence": "",
                "text_evidence": "",
            }
        ]
    return {
        "artifact_form": _as_list(raw.get("artifact_form")),
        "subject_themes": _as_list(raw.get("subject_themes")),
        "has_surface_motif": bool(raw.get("has_surface_motif", False)),
        "motif_labels": normalized,
        "dominant_colors": _as_list(raw.get("dominant_colors")),
        "symmetry_level": _confidence(raw.get("symmetry_level")),
        "visual_complexity": _confidence(raw.get("visual_complexity")),
        "repetition_level": _confidence(raw.get("repetition_level")),
        "texture_richness": _confidence(raw.get("texture_richness")),
        "overall_reasoning": str(raw.get("overall_reasoning", "") or "").strip(),
        "model_name": raw.get("model_name") or MODEL_NAME,
        "prompt_version": raw.get("prompt_version") or PROMPT_VERSION,
    }


def build_prompt(metadata: dict[str, Any]) -> str:
    payload = {
        "文物名称": metadata.get("artifact_name", ""),
        "博物馆": metadata.get("museum_name", ""),
        "历史时期": metadata.get("dynasty_group", ""),
        "材质": metadata.get("material", ""),
        "文物类别": metadata.get("artifact_category", ""),
        "馆藏描述": metadata.get("description", ""),
        "已有纹样说明": metadata.get("motif_keywords", ""),
    }
    return f"""
你是中国文物纹样识别助手。请观察图片并结合元数据，只返回一个 JSON 对象，不要返回 Markdown、解释段落或代码块。

必须严格区分：
1. artifact_form：器物整体造型，例如鼎、尊、罐、俑、镜、盘、书画等。
2. subject_themes：画面或文物题材，例如人物、山水、花鸟、礼器、墓葬等。
3. motif_labels：表面装饰纹样，可多标签。不要把器物整体动物造型自动等同于动物纹；只有表面装饰中明确出现的动物、植物、几何、文字等图案，才作为纹样。

可选纹样标签包括：兽面纹、云雷纹、动物纹、植物纹、几何纹、文字吉祥纹、人物故事纹、山水自然纹、龙凤纹、莲花纹、缠枝纹、海水江崖纹、其他/未识别。
如果没有明显表面装饰纹样，has_surface_motif 为 false，motif_labels 可给“其他/未识别”。

元数据：
{json.dumps(payload, ensure_ascii=False, indent=2)}

固定输出格式：
{{
  "artifact_form": [],
  "subject_themes": [],
  "has_surface_motif": true,
  "motif_labels": [
    {{
      "label": "",
      "confidence": 0.0,
      "visual_evidence": "",
      "text_evidence": ""
    }}
  ],
  "dominant_colors": [],
  "symmetry_level": 0.0,
  "visual_complexity": 0.0,
  "repetition_level": 0.0,
  "texture_richness": 0.0,
  "overall_reasoning": "",
  "model_name": "{MODEL_NAME}",
  "prompt_version": "{PROMPT_VERSION}"
}}
""".strip()


def ensure_ai_tables(db_path: str | Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS artifact_forms (
                artifact_id TEXT PRIMARY KEY,
                image_id TEXT,
                artifact_form TEXT,
                subject_themes TEXT,
                model_name TEXT,
                prompt_version TEXT,
                updated_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_motif_predictions (
                prediction_id TEXT PRIMARY KEY,
                artifact_id TEXT,
                image_id TEXT,
                artifact_form TEXT,
                subject_themes TEXT,
                has_surface_motif INTEGER,
                raw_response TEXT,
                model_name TEXT,
                prompt_version TEXT,
                status TEXT,
                error_message TEXT,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS artifact_motif_links (
                link_id TEXT PRIMARY KEY,
                artifact_id TEXT,
                image_id TEXT,
                motif_label TEXT,
                confidence REAL,
                visual_evidence TEXT,
                text_evidence TEXT,
                model_name TEXT,
                prompt_version TEXT,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS api_usage_logs (
                usage_id TEXT PRIMARY KEY,
                artifact_id TEXT,
                image_id TEXT,
                model_name TEXT,
                prompt_version TEXT,
                status TEXT,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                total_tokens INTEGER,
                elapsed_seconds REAL,
                error_message TEXT,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS crawl_logs (
                crawl_id TEXT PRIMARY KEY,
                museum_name TEXT,
                source_url TEXT,
                status TEXT,
                record_count INTEGER,
                message TEXT,
                created_at TEXT
            )
            """
        )
        prediction_columns = {row[1] for row in conn.execute("PRAGMA table_info(ai_motif_predictions)").fetchall()}
        for column_name, definition in {
            "dominant_colors": "TEXT",
            "symmetry_level": "REAL",
            "visual_complexity": "REAL",
            "repetition_level": "REAL",
            "texture_richness": "REAL",
        }.items():
            if column_name not in prediction_columns:
                conn.execute(f"ALTER TABLE ai_motif_predictions ADD COLUMN {column_name} {definition}")
        conn.commit()
    finally:
        conn.close()
    ensure_fusion_tables(db_path)


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _display_list(value: Any) -> str:
    if isinstance(value, list):
        return "、".join(str(item).strip() for item in value if str(item).strip())
    if value is None:
        return ""
    return str(value)


def save_prediction(
    db_path: str | Path,
    *,
    artifact_id: str,
    image_id: str,
    prediction: dict[str, Any],
    raw_response: str,
    status: str,
    usage: dict[str, Any] | None = None,
    elapsed_seconds: float = 0.0,
    error_message: str | None = None,
) -> dict[str, int]:
    ensure_ai_tables(db_path)
    now = _now()
    usage = usage or {}
    prediction_id = str(uuid.uuid4())
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO ai_motif_predictions
            (prediction_id, artifact_id, image_id, artifact_form, subject_themes, has_surface_motif,
             raw_response, model_name, prompt_version, status, error_message, created_at,
             dominant_colors, symmetry_level, visual_complexity, repetition_level, texture_richness)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prediction_id,
                artifact_id,
                image_id,
                _json_text(prediction.get("artifact_form", [])),
                _json_text(prediction.get("subject_themes", [])),
                int(bool(prediction.get("has_surface_motif"))),
                raw_response,
                prediction.get("model_name", MODEL_NAME),
                prediction.get("prompt_version", PROMPT_VERSION),
                status,
                redact_secret(error_message),
                now,
                _json_text(prediction.get("dominant_colors", [])),
                _confidence(prediction.get("symmetry_level")),
                _confidence(prediction.get("visual_complexity")),
                _confidence(prediction.get("repetition_level")),
                _confidence(prediction.get("texture_richness")),
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO artifact_forms
            (artifact_id, image_id, artifact_form, subject_themes, model_name, prompt_version, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                artifact_id,
                image_id,
                _display_list(prediction.get("artifact_form", [])),
                _display_list(prediction.get("subject_themes", [])),
                prediction.get("model_name", MODEL_NAME),
                prediction.get("prompt_version", PROMPT_VERSION),
                now,
            ),
        )
        conn.execute(
            """
            DELETE FROM artifact_motif_links
            WHERE artifact_id = ? AND image_id = ? AND model_name = ? AND prompt_version = ?
            """,
            (artifact_id, image_id, prediction.get("model_name", MODEL_NAME), prediction.get("prompt_version", PROMPT_VERSION)),
        )
        link_count = 0
        if status == "success":
            for item in prediction.get("motif_labels", []):
                conn.execute(
                    """
                    INSERT INTO artifact_motif_links
                    (link_id, artifact_id, image_id, motif_label, confidence, visual_evidence, text_evidence,
                     model_name, prompt_version, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        artifact_id,
                        image_id,
                        item.get("label", "其他/未识别"),
                        _confidence(item.get("confidence")),
                        item.get("visual_evidence", ""),
                        item.get("text_evidence", ""),
                        prediction.get("model_name", MODEL_NAME),
                        prediction.get("prompt_version", PROMPT_VERSION),
                        now,
                    ),
                )
                link_count += 1
        conn.execute(
            """
            INSERT INTO api_usage_logs
            (usage_id, artifact_id, image_id, model_name, prompt_version, status, prompt_tokens,
             completion_tokens, total_tokens, elapsed_seconds, error_message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                artifact_id,
                image_id,
                prediction.get("model_name", MODEL_NAME),
                prediction.get("prompt_version", PROMPT_VERSION),
                status,
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
                usage.get("total_tokens"),
                elapsed_seconds,
                redact_secret(error_message),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"prediction_count": 1, "motif_link_count": link_count}


def select_artifacts_for_classification(
    db_path: str | Path = DB_PATH,
    *,
    museum: str | None = None,
    limit: int = 10,
    offset: int = 0,
    only_unclassified: bool = True,
    retry_failed: bool = False,
    model_name: str = MODEL_NAME,
    prompt_version: str = PROMPT_VERSION,
) -> pd.DataFrame:
    ensure_ai_tables(db_path)
    conn = sqlite3.connect(db_path)
    try:
        has_annotations = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='motif_annotations'"
            ).fetchone()
        )
        params: list[Any] = []
        where = ["i.image_path IS NOT NULL", "TRIM(i.image_path) <> ''"]
        if museum:
            where.append("a.museum_name = ?")
            params.append(museum)
        status_filter = ""
        if only_unclassified:
            status_filter = """
            AND NOT EXISTS (
                SELECT 1 FROM ai_motif_predictions p
                WHERE p.artifact_id = a.artifact_id
                  AND p.image_id = i.image_id
                  AND p.model_name = ?
                  AND p.prompt_version = ?
                  AND p.status = 'success'
            )
            """
            params.extend([model_name, prompt_version])
        elif retry_failed:
            status_filter = """
            AND EXISTS (
                SELECT 1 FROM ai_motif_predictions p
                WHERE p.artifact_id = a.artifact_id
                  AND p.image_id = i.image_id
                  AND p.model_name = ?
                  AND p.prompt_version = ?
                  AND p.status = 'failed'
            )
            """
            params.extend([model_name, prompt_version])
        params.extend([int(limit), int(offset)])
        annotation_select = "m.motif_keywords, m.motif_family," if has_annotations else "'' AS motif_keywords, '' AS motif_family,"
        annotation_join = "LEFT JOIN motif_annotations m ON a.artifact_id = m.artifact_id" if has_annotations else ""
        sql = f"""
        SELECT
            a.artifact_id, a.museum_id, a.museum_name, a.artifact_name, a.dynasty_group,
            a.material, a.artifact_category, a.description, a.source_url,
            {annotation_select}
            i.image_id, i.image_path, i.source_url AS image_source_url, i.copyright_note
        FROM artifacts a
        JOIN artifact_images i ON a.artifact_id = i.artifact_id
        {annotation_join}
        WHERE {' AND '.join(where)}
        {status_filter}
        GROUP BY a.artifact_id, i.image_id
        ORDER BY a.museum_name, a.artifact_id
        LIMIT ? OFFSET ?
        """
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()


def classify_rows(
    db_path: str | Path,
    rows: pd.DataFrame,
    *,
    client: QwenVLClient | None = None,
    dry_run: bool = False,
    retries: int = 2,
    request_interval: float = 0.8,
) -> dict[str, Any]:
    ensure_ai_tables(db_path)
    summary = {"selected": int(len(rows)), "success": 0, "failed": 0, "skipped": 0, "total_tokens": 0}
    if rows.empty:
        return summary
    if dry_run:
        return {**summary, "dry_run": True}
    client = client or QwenVLClient.from_env()
    for _, row in rows.iterrows():
        image_path = Path(str(row.get("image_path", "")))
        if not image_path.is_absolute():
            image_path = ROOT / image_path
        if not image_path.exists():
            summary["skipped"] += 1
            continue
        metadata = row.to_dict()
        prompt = build_prompt(metadata)
        started = time.perf_counter()
        try:
            result = client.classify_image(image_path, prompt, retries=retries, request_interval=request_interval)
            raw = parse_qwen_json_response(result.content)
            prediction = normalize_prediction(raw, metadata=metadata)
            save_prediction(
                db_path,
                artifact_id=str(row["artifact_id"]),
                image_id=str(row["image_id"]),
                prediction=prediction,
                raw_response=result.content,
                status="success",
                usage=result.usage,
                elapsed_seconds=result.elapsed_seconds,
            )
            upsert_image_features(
                db_path,
                artifact_id=str(row["artifact_id"]),
                image_id=str(row["image_id"]),
                image_path=image_path,
            )
            summary["success"] += 1
            summary["total_tokens"] += int(result.usage.get("total_tokens") or 0)
        except Exception as exc:
            elapsed = time.perf_counter() - started
            prediction = normalize_prediction({"artifact_form": [], "subject_themes": [], "has_surface_motif": False})
            save_prediction(
                db_path,
                artifact_id=str(row["artifact_id"]),
                image_id=str(row["image_id"]),
                prediction=prediction,
                raw_response="",
                status="failed",
                usage={},
                elapsed_seconds=elapsed,
                error_message=redact_secret(exc),
            )
            summary["failed"] += 1
    if summary["success"]:
        cluster_summary = run_feature_clustering(db_path)
        fusion_summary = fuse_existing_predictions(db_path)
        summary["cluster_samples"] = cluster_summary.get("samples", 0)
        summary["cluster_count"] = cluster_summary.get("clusters", 0)
        summary["silhouette"] = cluster_summary.get("silhouette")
        summary["fusion_updated"] = fusion_summary.get("updated", 0)
    return summary


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Qwen3-VL-Plus 文物纹样批量识别")
    parser.add_argument("--museum", default=None, help="只处理指定博物馆")
    parser.add_argument("--limit", type=int, default=10, help="本次最多处理数量，默认 10")
    parser.add_argument("--offset", type=int, default=0, help="偏移量")
    parser.add_argument("--only-unclassified", action="store_true", default=True, help="默认跳过已成功识别记录")
    parser.add_argument("--retry-failed", action="store_true", help="只重试失败记录")
    parser.add_argument("--dry-run", action="store_true", help="只查看将处理的记录，不调用 API")
    parser.add_argument("--refresh-derived", action="store_true", help="只刷新图像特征、聚类和融合评分，不调用 API")
    args = parser.parse_args(argv)

    if args.refresh_derived:
        feature_summary = compute_and_store_image_features(DB_PATH, only_missing=True)
        cluster_summary = run_feature_clustering(DB_PATH)
        fusion_summary = fuse_existing_predictions(DB_PATH)
        print(
            json.dumps(
                {
                    "image_features": feature_summary,
                    "clustering": cluster_summary,
                    "fusion": fusion_summary,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    rows = select_artifacts_for_classification(
        DB_PATH,
        museum=args.museum,
        limit=args.limit,
        offset=args.offset,
        only_unclassified=not args.retry_failed and args.only_unclassified,
        retry_failed=args.retry_failed,
    )
    summary = classify_rows(DB_PATH, rows, dry_run=args.dry_run)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0
