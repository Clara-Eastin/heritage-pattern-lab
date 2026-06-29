from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.data.collection_store import DB_PATH, collection_scope_statistics, ensure_collection_schema


@dataclass
class CollectionAudit:
    scope: dict
    per_museum: pd.DataFrame
    latest_crawl_logs: pd.DataFrame
    quality: pd.DataFrame


def _connect(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def per_museum_collection_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    ensure_collection_schema(db_path)
    with _connect(db_path) as conn:
        frame = pd.read_sql_query(
            """
            WITH image_summary AS (
                SELECT
                    artifact_id,
                    COUNT(*) AS image_count
                FROM artifact_images
                WHERE COALESCE(image_url, image_path, local_path, '') <> ''
                GROUP BY artifact_id
            ),
            ai_summary AS (
                SELECT
                    artifact_id,
                    COUNT(*) AS prediction_count
                FROM ai_motif_predictions
                GROUP BY artifact_id
            )
            SELECT
                m.museum_name AS 博物馆,
                m.province AS 省份,
                m.city AS 城市,
                COUNT(a.artifact_id) AS 馆藏记录数,
                SUM(CASE WHEN COALESCE(img.image_count, 0) > 0 THEN 1 ELSE 0 END) AS 有图馆藏数,
                COALESCE(SUM(img.image_count), 0) AS 图片记录数,
                SUM(CASE WHEN COALESCE(ai.prediction_count, 0) > 0 THEN 1 ELSE 0 END) AS AI已识别数,
                SUM(CASE WHEN COALESCE(a.dynasty_raw, a.dynasty_group, '') = '' THEN 1 ELSE 0 END) AS 年代缺失数,
                SUM(CASE WHEN COALESCE(a.description, '') = '' THEN 1 ELSE 0 END) AS 描述缺失数,
                SUM(CASE WHEN COALESCE(a.artifact_category, '') = '' THEN 1 ELSE 0 END) AS 类别缺失数,
                m.crawl_status AS 采集状态,
                m.last_crawled_at AS 最近采集时间
            FROM museums m
            LEFT JOIN artifacts a ON a.museum_id = m.museum_id
            LEFT JOIN image_summary img ON img.artifact_id = a.artifact_id
            LEFT JOIN ai_summary ai ON ai.artifact_id = a.artifact_id
            GROUP BY m.museum_id, m.museum_name, m.province, m.city, m.crawl_status, m.last_crawled_at
            ORDER BY 馆藏记录数 DESC, 博物馆
            """,
            conn,
        )

    if frame.empty:
        return frame
    denominator = frame["馆藏记录数"].replace(0, pd.NA)
    frame["有图率"] = (frame["有图馆藏数"] / denominator).fillna(0).round(4)
    frame["AI覆盖率"] = (frame["AI已识别数"] / denominator).fillna(0).round(4)
    frame["年代缺失率"] = (frame["年代缺失数"] / denominator).fillna(0).round(4)
    frame["描述缺失率"] = (frame["描述缺失数"] / denominator).fillna(0).round(4)
    frame["类别缺失率"] = (frame["类别缺失数"] / denominator).fillna(0).round(4)
    return frame


def latest_crawl_log_frame(db_path: str | Path = DB_PATH, limit: int = 20) -> pd.DataFrame:
    ensure_collection_schema(db_path)
    with _connect(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT
                museum_name AS 博物馆,
                crawler_name AS 爬虫,
                run_mode AS 运行模式,
                listing_discovered_count AS 列表页发现数,
                detail_requested_count AS 详情页请求数,
                detail_success_count AS 详情页成功数,
                database_inserted_count AS 数据库新增数,
                duplicate_skipped_count AS 重复跳过数,
                field_missing_count AS 字段缺失数,
                image_count AS 有图数,
                no_image_count AS 无图数,
                status AS 状态,
                message AS 说明,
                started_at AS 开始时间,
                finished_at AS 结束时间
            FROM crawl_logs
            ORDER BY COALESCE(finished_at, started_at) DESC
            LIMIT ?
            """,
            conn,
            params=(limit,),
        )


def collection_quality_frame(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    frame = per_museum_collection_frame(db_path)
    if frame.empty:
        return frame
    quality = frame[
        [
            "博物馆",
            "馆藏记录数",
            "有图率",
            "年代缺失率",
            "描述缺失率",
            "类别缺失率",
            "AI覆盖率",
        ]
    ].copy()
    completeness = 1 - (
        quality["年代缺失率"] * 0.20
        + quality["描述缺失率"] * 0.25
        + quality["类别缺失率"] * 0.20
    )
    quality["公开馆藏可用性系数"] = (
        quality["有图率"] * 0.35 + completeness.clip(lower=0, upper=1) * 0.65
    ).round(4)
    return quality.sort_values(["公开馆藏可用性系数", "馆藏记录数"], ascending=[False, False])


def data_volume_root_cause_notes() -> list[str]:
    return [
        "当前数据库中的 155 件主要来自早期课程演示种子数据和少量补充数据，不应被解释为 15 家博物馆的公开馆藏总量。",
        "旧采集脚本存在默认 limit、只抓少量列表项以及 if_exists='replace' 覆盖表的风险，导致数据规模与采集证据不足。",
        "现在将“公开馆藏记录数”和“AI纹样分析样本数”分开统计；真实采集博物馆数改为依据 crawl_logs，而不是依据 artifacts 中是否出现馆名。",
        "后续需要为各馆分别实现页面适配器；通用爬虫只适合结构简单且允许访问的公开页面。",
    ]


def build_collection_audit(db_path: str | Path = DB_PATH) -> CollectionAudit:
    return CollectionAudit(
        scope=collection_scope_statistics(db_path),
        per_museum=per_museum_collection_frame(db_path),
        latest_crawl_logs=latest_crawl_log_frame(db_path),
        quality=collection_quality_frame(db_path),
    )
