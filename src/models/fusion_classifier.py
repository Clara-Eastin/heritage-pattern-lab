from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from src.ai.motif_rules import description_match_score, is_unknown_label, keyword_rule_score
from src.models.image_features import IMAGE_FEATURE_VERSION, compute_image_metrics


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
CONFIG_PATH = ROOT / "config" / "motif_fusion_weights.json"
CLUSTER_VERSION = "cluster-v1"
FUSION_VERSION = "fusion-v1"


FEATURE_COLUMNS = [
    "complexity_score",
    "symmetry_score",
    "edge_density",
    "color_entropy",
    "texture_contrast",
    "repetition_score",
    "texture_richness",
]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_fusion_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else CONFIG_PATH
    config = json.loads(config_path.read_text(encoding="utf-8"))
    weights = config.get("weights", {})
    total = float(sum(float(value) for value in weights.values()))
    if total <= 0:
        raise ValueError("融合权重总和必须大于0。")
    config["weights"] = {key: float(value) / total for key, value in weights.items()}
    config.setdefault("thresholds", {"high": 0.8, "medium": 0.6, "low": 0.4})
    return config


def _clip01(value: Any) -> float:
    try:
        numeric = float(value)
    except Exception:
        numeric = 0.0
    return round(max(0.0, min(1.0, numeric)), 4)


def fuse_label_confidence(
    *,
    qwen_visual: float,
    description_match: float,
    keyword_rule: float,
    cluster_consistency: float,
    config: dict[str, Any] | None = None,
) -> float:
    cfg = config or load_fusion_config()
    weights = cfg["weights"]
    score = (
        _clip01(qwen_visual) * weights.get("qwen_visual", 0.0)
        + _clip01(description_match) * weights.get("description_match", 0.0)
        + _clip01(keyword_rule) * weights.get("keyword_rule", 0.0)
        + _clip01(cluster_consistency) * weights.get("cluster_consistency", 0.0)
    )
    return _clip01(score)


def confidence_level(score: float, config: dict[str, Any] | None = None) -> str:
    thresholds = (config or load_fusion_config()).get("thresholds", {})
    if score >= float(thresholds.get("high", 0.8)):
        return "高置信度"
    if score >= float(thresholds.get("medium", 0.6)):
        return "中置信度"
    if score >= float(thresholds.get("low", 0.4)):
        return "低置信度推断"
    return "其他/未识别"


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _add_column(conn: sqlite3.Connection, table_name: str, column_name: str, definition: str) -> None:
    if column_name not in _table_columns(conn, table_name):
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def ensure_fusion_tables(db_path: str | Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS image_features (
                feature_id TEXT PRIMARY KEY,
                artifact_id TEXT,
                image_id TEXT,
                image_path TEXT,
                feature_version TEXT,
                complexity_score REAL,
                symmetry_score REAL,
                edge_density REAL,
                color_entropy REAL,
                texture_contrast REAL,
                repetition_score REAL,
                texture_richness REAL,
                saturation_mean REAL,
                brightness_mean REAL,
                texture_homogeneity REAL,
                texture_energy REAL,
                lbp_entropy REAL,
                contour_complexity REAL,
                pattern_density REAL,
                created_at TEXT,
                UNIQUE(image_id, feature_version)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS clustering_results (
                cluster_result_id TEXT PRIMARY KEY,
                artifact_id TEXT,
                image_id TEXT,
                cluster_id INTEGER,
                pca_x REAL,
                pca_y REAL,
                silhouette REAL,
                cluster_version TEXT,
                feature_version TEXT,
                created_at TEXT,
                UNIQUE(image_id, cluster_version, feature_version)
            )
            """
        )
        if "artifact_motif_links" in {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }:
            for column_name, definition in {
                "description_match": "REAL",
                "keyword_rule_score": "REAL",
                "cluster_consistency": "REAL",
                "final_confidence": "REAL",
                "confidence_level": "TEXT",
                "fusion_version": "TEXT",
                "evidence_sources": "TEXT",
                "cluster_id": "INTEGER",
            }.items():
                _add_column(conn, "artifact_motif_links", column_name, definition)
        conn.commit()
    finally:
        conn.close()


def upsert_image_features(
    db_path: str | Path,
    *,
    artifact_id: str,
    image_id: str,
    image_path: str | Path,
    feature_version: str = IMAGE_FEATURE_VERSION,
) -> bool:
    input_path = Path(image_path)

    # 实际读取图片时使用绝对路径
    if input_path.is_absolute():
        absolute_path = input_path.resolve()
    else:
        absolute_path = (ROOT / input_path).resolve()

    if not absolute_path.exists():
        return False

    # 数据库中保存项目相对路径
    try:
        relative_path = absolute_path.relative_to(
            ROOT.resolve()
        ).as_posix()
    except ValueError:
        # 文件不在项目目录中，不写入数据库
        return False

    metrics = compute_image_metrics(absolute_path)

    ensure_fusion_tables(db_path)

    conn = sqlite3.connect(db_path)

    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO image_features
            (
                feature_id,
                artifact_id,
                image_id,
                image_path,
                feature_version,
                complexity_score,
                symmetry_score,
                edge_density,
                color_entropy,
                texture_contrast,
                repetition_score,
                texture_richness,
                saturation_mean,
                brightness_mean,
                texture_homogeneity,
                texture_energy,
                lbp_entropy,
                contour_complexity,
                pattern_density,
                created_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                str(uuid.uuid4()),
                artifact_id,
                image_id,
                relative_path,
                feature_version,
                *[
                    metrics.get(column)
                    for column in FEATURE_COLUMNS
                ],
                metrics.get("saturation_mean"),
                metrics.get("brightness_mean"),
                metrics.get("texture_homogeneity"),
                metrics.get("texture_energy"),
                metrics.get("lbp_entropy"),
                metrics.get("contour_complexity"),
                metrics.get("pattern_density"),
                _now(),
            ),
        )

        conn.commit()
        return True

    finally:
        conn.close()


def compute_and_store_image_features(
    db_path: str | Path = DB_PATH,
    *,
    only_missing: bool = True,
    limit: int | None = None,
) -> dict[str, int]:
    ensure_fusion_tables(db_path)
    conn = sqlite3.connect(db_path)
    try:
        where = ["i.image_path IS NOT NULL", "TRIM(i.image_path) <> ''"]
        if only_missing:
            where.append(
                """
                NOT EXISTS (
                    SELECT 1 FROM image_features f
                    WHERE f.image_id = i.image_id AND f.feature_version = ?
                )
                """
            )
            params: list[Any] = [IMAGE_FEATURE_VERSION]
        else:
            params = []
        sql = f"""
        SELECT a.artifact_id, i.image_id, i.image_path
        FROM artifacts a
        JOIN artifact_images i ON a.artifact_id = i.artifact_id
        WHERE {' AND '.join(where)}
        ORDER BY a.artifact_id
        """
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        rows = pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()
    summary = {"selected": int(len(rows)), "stored": 0, "missing_file": 0}
    for row in rows.to_dict("records"):
        ok = upsert_image_features(
            db_path,
            artifact_id=str(row["artifact_id"]),
            image_id=str(row["image_id"]),
            image_path=str(row["image_path"]),
        )
        summary["stored" if ok else "missing_file"] += 1
    return summary


def run_feature_clustering(
    db_path: str | Path = DB_PATH,
    *,
    n_clusters: int | None = None,
    cluster_version: str = CLUSTER_VERSION,
) -> dict[str, Any]:
    ensure_fusion_tables(db_path)
    conn = sqlite3.connect(db_path)
    try:
        features = pd.read_sql_query(
            "SELECT * FROM image_features WHERE feature_version = ?",
            conn,
            params=[IMAGE_FEATURE_VERSION],
        )
    finally:
        conn.close()
    features = features.dropna(subset=FEATURE_COLUMNS)
    if len(features) < 3:
        return {"samples": int(len(features)), "clusters": 0, "silhouette": None}
    matrix = features[FEATURE_COLUMNS].astype(float).to_numpy()
    scaled = StandardScaler().fit_transform(matrix)
    pca = PCA(n_components=2, random_state=42)
    coords = pca.fit_transform(scaled)
    if n_clusters is None:
        n_clusters = max(2, min(6, int(np.sqrt(len(features)))))
    n_clusters = max(2, min(int(n_clusters), len(features) - 1))
    labels = KMeans(n_clusters=n_clusters, random_state=42, n_init=10).fit_predict(scaled)
    sil = float(silhouette_score(scaled, labels)) if len(set(labels)) > 1 else None
    now = _now()
    conn = sqlite3.connect(db_path)
    try:
        for idx, row in features.reset_index(drop=True).iterrows():
            conn.execute(
                """
                INSERT OR REPLACE INTO clustering_results
                (cluster_result_id, artifact_id, image_id, cluster_id, pca_x, pca_y, silhouette,
                 cluster_version, feature_version, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    row["artifact_id"],
                    row["image_id"],
                    int(labels[idx]),
                    float(coords[idx, 0]),
                    float(coords[idx, 1]),
                    sil,
                    cluster_version,
                    IMAGE_FEATURE_VERSION,
                    now,
                ),
            )
        conn.commit()
    finally:
        conn.close()
    return {"samples": int(len(features)), "clusters": int(n_clusters), "silhouette": sil}


def _cluster_consistency(links: pd.DataFrame, row: pd.Series) -> float:
    cluster_id = row.get("feature_cluster_id")
    if pd.isna(cluster_id):
        return 0.0
    peers = links[(links["feature_cluster_id"] == cluster_id) & (links["confidence"] >= 0.6)]
    peers = peers[~peers["motif_label"].apply(is_unknown_label)]
    if peers.empty:
        return 0.0
    same = peers[peers["motif_label"] == row.get("motif_label")]
    return float(len(same) / len(peers))


def fuse_existing_predictions(db_path: str | Path = DB_PATH) -> dict[str, int]:
    ensure_fusion_tables(db_path)
    config = load_fusion_config()
    conn = sqlite3.connect(db_path)
    try:
        links = pd.read_sql_query(
            """
            SELECT l.*, a.artifact_name, a.description, a.material, a.artifact_category,
                   a.dynasty_group, m.motif_keywords, c.cluster_id AS feature_cluster_id
            FROM artifact_motif_links l
            LEFT JOIN artifacts a ON l.artifact_id = a.artifact_id
            LEFT JOIN motif_annotations m ON l.artifact_id = m.artifact_id
            LEFT JOIN clustering_results c ON l.image_id = c.image_id
                AND c.cluster_version = ?
                AND c.feature_version = ?
            """,
            conn,
            params=[CLUSTER_VERSION, IMAGE_FEATURE_VERSION],
        )
        if links.empty:
            return {"updated": 0}
        for _, row in links.iterrows():
            metadata = row.to_dict()
            desc_score = description_match_score(str(row.get("motif_label", "")), metadata)
            rule_score = keyword_rule_score(str(row.get("motif_label", "")), metadata)
            cluster_score = _cluster_consistency(links, row)
            final = fuse_label_confidence(
                qwen_visual=float(row.get("confidence") or 0.0),
                description_match=desc_score,
                keyword_rule=rule_score,
                cluster_consistency=cluster_score,
                config=config,
            )
            if is_unknown_label(row.get("motif_label")):
                final = min(final, 0.39)
            level = confidence_level(final, config)
            evidence = {
                "qwen_visual": float(row.get("confidence") or 0.0),
                "description_match": desc_score,
                "keyword_rule": rule_score,
                "cluster_consistency": cluster_score,
            }
            conn.execute(
                """
                UPDATE artifact_motif_links
                SET description_match = ?, keyword_rule_score = ?, cluster_consistency = ?,
                    final_confidence = ?, confidence_level = ?, fusion_version = ?,
                    evidence_sources = ?, cluster_id = ?
                WHERE link_id = ?
                """,
                (
                    desc_score,
                    rule_score,
                    cluster_score,
                    final,
                    level,
                    FUSION_VERSION,
                    json.dumps(evidence, ensure_ascii=False),
                    None if pd.isna(row.get("feature_cluster_id")) else int(row.get("feature_cluster_id")),
                    row["link_id"],
                ),
            )
        conn.commit()
        return {"updated": int(len(links))}
    finally:
        conn.close()
