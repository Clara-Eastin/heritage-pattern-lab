from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


DB_PATH = Path(__file__).resolve().parents[2] / "database" / "heritage_patterns.db"


MUSEUM_COLUMNS: dict[str, str] = {
    "museum_id": "TEXT PRIMARY KEY",
    "museum_name": "TEXT NOT NULL",
    "province": "TEXT",
    "city": "TEXT",
    "official_url": "TEXT",
    "collection_url": "TEXT",
    "crawler_name": "TEXT",
    "crawl_status": "TEXT",
    "last_crawled_at": "TEXT",
}

ARTIFACT_COLUMNS: dict[str, str] = {
    "artifact_id": "TEXT PRIMARY KEY",
    "museum_id": "TEXT",
    "source_item_id": "TEXT",
    "artifact_name": "TEXT",
    "collection_number": "TEXT",
    "dynasty_raw": "TEXT",
    "dynasty_group": "TEXT",
    "artifact_category": "TEXT",
    "material": "TEXT",
    "technique": "TEXT",
    "dimensions": "TEXT",
    "description": "TEXT",
    "source_url": "TEXT",
    "crawl_time": "TEXT",
    "record_source": "TEXT",
    "raw_payload": "TEXT",
}

IMAGE_COLUMNS: dict[str, str] = {
    "image_id": "TEXT PRIMARY KEY",
    "artifact_id": "TEXT",
    "museum_id": "TEXT",
    "image_url": "TEXT",
    "source_image_url": "TEXT",
    "local_path": "TEXT",
    "image_path": "TEXT",
    "image_role": "TEXT",
    "copyright_note": "TEXT",
    "download_status": "TEXT",
    "image_hash": "TEXT",
    "width": "INTEGER",
    "height": "INTEGER",
    "created_at": "TEXT",
}

CRAWL_LOG_COLUMNS: dict[str, str] = {
    "log_id": "TEXT PRIMARY KEY",
    "museum_id": "TEXT",
    "museum_name": "TEXT",
    "crawler_name": "TEXT",
    "run_mode": "TEXT",
    "listing_discovered_count": "INTEGER DEFAULT 0",
    "detail_requested_count": "INTEGER DEFAULT 0",
    "detail_success_count": "INTEGER DEFAULT 0",
    "database_inserted_count": "INTEGER DEFAULT 0",
    "duplicate_skipped_count": "INTEGER DEFAULT 0",
    "field_missing_count": "INTEGER DEFAULT 0",
    "image_count": "INTEGER DEFAULT 0",
    "no_image_count": "INTEGER DEFAULT 0",
    "status": "TEXT",
    "message": "TEXT",
    "started_at": "TEXT",
    "finished_at": "TEXT",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def stable_id(prefix: str, *parts: Any) -> str:
    payload = "|".join(str(part or "").strip() for part in parts)
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"


def _connect(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _use_row_factory(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row


def _row_value(row: Any, key: str, index: int = 0) -> Any:
    if row is None:
        return None
    try:
        return row[key]
    except (TypeError, KeyError, IndexError):
        return row[index]


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    return (
        conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (table_name,)).fetchone()
        is not None
    )


def _existing_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    if not _table_exists(conn, table_name):
        return set()
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _ensure_table(conn: sqlite3.Connection, table_name: str, columns: dict[str, str]) -> None:
    column_sql = ", ".join(f"{name} {definition}" for name, definition in columns.items())
    conn.execute(f"CREATE TABLE IF NOT EXISTS {table_name} ({column_sql})")
    existing = _existing_columns(conn, table_name)
    for name, definition in columns.items():
        if name not in existing:
            alter_definition = definition
            if "PRIMARY KEY" in alter_definition.upper():
                alter_definition = "TEXT"
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {name} {alter_definition}")


def ensure_collection_schema(db_path: str | Path = DB_PATH) -> Path:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(path)
    try:
        _ensure_table(conn, "museums", MUSEUM_COLUMNS)
        _ensure_table(conn, "artifacts", ARTIFACT_COLUMNS)
        _ensure_table(conn, "artifact_images", IMAGE_COLUMNS)
        _ensure_table(conn, "crawl_logs", CRAWL_LOG_COLUMNS)
        _ensure_ai_tables(conn)
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_artifact_source ON artifacts(museum_id, source_item_id)"
            )
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_artifact_image_url ON artifact_images(artifact_id, image_url)"
            )
        except sqlite3.IntegrityError:
            pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_artifacts_museum ON artifacts(museum_id)")
        conn.commit()
    finally:
        conn.close()
    return path


def _ensure_ai_tables(conn: sqlite3.Connection) -> None:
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
            final_confidence REAL,
            confidence_level TEXT,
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
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            status TEXT,
            created_at TEXT
        )
        """
    )


def _get_existing_id(
    conn: sqlite3.Connection, table_name: str, id_column: str, where_sql: str, params: tuple[Any, ...]
) -> str | None:
    _use_row_factory(conn)
    row = conn.execute(f"SELECT {id_column} FROM {table_name} WHERE {where_sql} LIMIT 1", params).fetchone()
    value = _row_value(row, id_column, 0)
    return str(value) if value else None


def _upsert_by_id(conn: sqlite3.Connection, table_name: str, id_column: str, row: dict[str, Any]) -> None:
    columns = list(row.keys())
    assignments = ", ".join(f"{column}=excluded.{column}" for column in columns if column != id_column)
    placeholders = ", ".join("?" for _ in columns)
    sql = (
        f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT({id_column}) DO UPDATE SET {assignments}"
    )
    values = [row[column] for column in columns]
    try:
        conn.execute(sql, values)
    except sqlite3.OperationalError as exc:
        if "ON CONFLICT" not in str(exc).upper():
            raise
        existing = _get_existing_id(conn, table_name, id_column, f"{id_column} = ?", (row[id_column],))
        if existing:
            update_columns = [column for column in columns if column != id_column]
            update_sql = (
                f"UPDATE {table_name} SET {', '.join(f'{column}=?' for column in update_columns)} "
                f"WHERE {id_column}=?"
            )
            conn.execute(update_sql, [row[column] for column in update_columns] + [row[id_column]])
        else:
            insert_sql = f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders})"
            conn.execute(insert_sql, values)


def upsert_museum(conn: sqlite3.Connection, museum: dict[str, Any]) -> str:
    _use_row_factory(conn)
    name = str(museum.get("museum_name") or "").strip()
    if not name:
        raise ValueError("museum_name is required")
    existing_id = _get_existing_id(conn, "museums", "museum_id", "museum_name = ?", (name,))
    museum_id = str(museum.get("museum_id") or existing_id or stable_id("M", name))
    row = {column: museum.get(column) for column in MUSEUM_COLUMNS}
    row["museum_id"] = museum_id
    row["museum_name"] = name
    row["last_crawled_at"] = museum.get("last_crawled_at") or row.get("last_crawled_at")
    _upsert_by_id(conn, "museums", "museum_id", row)
    return museum_id


def upsert_artifact(conn: sqlite3.Connection, artifact: dict[str, Any]) -> tuple[str, bool]:
    _use_row_factory(conn)
    museum_id = str(artifact.get("museum_id") or "").strip()
    source_item_id = str(artifact.get("source_item_id") or artifact.get("source_url") or "").strip()
    if not museum_id:
        raise ValueError("museum_id is required")
    if not source_item_id:
        source_item_id = stable_id("SOURCE", artifact.get("artifact_name"), artifact.get("source_url"))

    existing_id = _get_existing_id(
        conn,
        "artifacts",
        "artifact_id",
        "museum_id = ? AND source_item_id = ?",
        (museum_id, source_item_id),
    )
    artifact_id = str(artifact.get("artifact_id") or existing_id or stable_id("A", museum_id, source_item_id))
    created = existing_id is None
    row = {column: artifact.get(column) for column in ARTIFACT_COLUMNS}
    row["artifact_id"] = artifact_id
    row["museum_id"] = museum_id
    row["source_item_id"] = source_item_id
    row["artifact_name"] = artifact.get("artifact_name") or "未命名馆藏"
    row["crawl_time"] = artifact.get("crawl_time") or now_iso()
    row["record_source"] = artifact.get("record_source") or "official_collection"
    _upsert_by_id(conn, "artifacts", "artifact_id", row)
    return artifact_id, created


def upsert_artifact_image(conn: sqlite3.Connection, image: dict[str, Any]) -> tuple[str, bool]:
    _use_row_factory(conn)
    artifact_id = str(image.get("artifact_id") or "").strip()
    image_url = str(image.get("image_url") or image.get("source_image_url") or "").strip()
    if not artifact_id:
        raise ValueError("artifact_id is required")
    if not image_url:
        image_url = stable_id("IMAGEURL", artifact_id, image.get("local_path"), image.get("image_hash"))
    existing_id = _get_existing_id(
        conn,
        "artifact_images",
        "image_id",
        "artifact_id = ? AND image_url = ?",
        (artifact_id, image_url),
    )
    image_id = str(image.get("image_id") or existing_id or stable_id("IMG", artifact_id, image_url))
    created = existing_id is None
    museum_row = conn.execute("SELECT museum_id FROM artifacts WHERE artifact_id = ?", (artifact_id,)).fetchone()
    row = {column: image.get(column) for column in IMAGE_COLUMNS}
    row["image_id"] = image_id
    row["artifact_id"] = artifact_id
    row["museum_id"] = image.get("museum_id") or _row_value(museum_row, "museum_id", 0)
    row["image_url"] = image_url
    row["source_image_url"] = image.get("source_image_url") or image_url
    row["image_path"] = image.get("image_path") or image.get("local_path")
    row["local_path"] = image.get("local_path") or image.get("image_path")
    row["image_role"] = image.get("image_role") or "原文物图"
    row["download_status"] = image.get("download_status") or "pending"
    row["created_at"] = image.get("created_at") or now_iso()
    _upsert_by_id(conn, "artifact_images", "image_id", row)
    return image_id, created


def log_crawl_run(conn: sqlite3.Connection, stats: dict[str, Any]) -> str:
    _use_row_factory(conn)
    log_id = str(stats.get("log_id") or stable_id("LOG", stats.get("museum_id"), stats.get("started_at"), now_iso()))
    row = {column: stats.get(column) for column in CRAWL_LOG_COLUMNS}
    row["log_id"] = log_id
    row["started_at"] = stats.get("started_at") or now_iso()
    row["finished_at"] = stats.get("finished_at") or now_iso()
    _upsert_by_id(conn, "crawl_logs", "log_id", row)
    return log_id


def _database_path_from_connection(conn: sqlite3.Connection) -> Path:
    _use_row_factory(conn)
    row = conn.execute("PRAGMA database_list").fetchone()
    value = _row_value(row, "file", 2)
    if value:
        return Path(value)
    return DB_PATH


def collection_scope_statistics(db_path: str | Path = DB_PATH) -> dict[str, Any]:
    ensure_collection_schema(db_path)
    conn = _connect(db_path)
    try:
        configured = conn.execute("SELECT COUNT(*) FROM museums").fetchone()[0]
        cleaned = conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
        acquired = conn.execute(
            """
            SELECT COUNT(DISTINCT museum_id)
            FROM crawl_logs
            WHERE COALESCE(detail_success_count, 0) > 0
               OR COALESCE(database_inserted_count, 0) > 0
               OR status = 'success'
            """
        ).fetchone()[0]
        raw_row = conn.execute("SELECT COALESCE(SUM(listing_discovered_count), 0) FROM crawl_logs").fetchone()
        raw_count = int(raw_row[0] or cleaned)
        image_artifacts = conn.execute(
            "SELECT COUNT(DISTINCT artifact_id) FROM artifact_images WHERE image_url IS NOT NULL OR image_path IS NOT NULL"
        ).fetchone()[0]
        image_count = conn.execute("SELECT COUNT(*) FROM artifact_images").fetchone()[0]
        ai_prediction_count = conn.execute("SELECT COUNT(*) FROM ai_motif_predictions").fetchone()[0]
        multi_label_count = conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT artifact_id, COUNT(DISTINCT motif_label) AS label_count
                FROM artifact_motif_links
                GROUP BY artifact_id
                HAVING label_count > 1
            )
            """
        ).fetchone()[0]
        unknown_label_count = conn.execute(
            """
            SELECT COUNT(DISTINCT artifact_id)
            FROM artifact_motif_links
            WHERE motif_label IN ('其他/未识别', '无可确认装饰纹样')
            """
        ).fetchone()[0]
        per_museum = pd.read_sql_query(
            """
            SELECT
                m.museum_name AS museum_name,
                COUNT(DISTINCT a.artifact_id) AS artifact_count,
                COUNT(DISTINCT i.artifact_id) AS image_artifact_count,
                COUNT(i.image_id) AS image_count
            FROM museums m
            LEFT JOIN artifacts a ON a.museum_id = m.museum_id
            LEFT JOIN artifact_images i ON i.artifact_id = a.artifact_id
            GROUP BY m.museum_id, m.museum_name
            ORDER BY artifact_count DESC, m.museum_name
            """,
            conn,
        )
    finally:
        conn.close()
    return {
        "configured_museum_count": int(configured),
        "acquired_museum_count": int(acquired),
        "raw_crawl_record_count": int(raw_count),
        "cleaned_artifact_count": int(cleaned),
        "real_image_artifact_count": int(image_artifacts),
        "real_original_image_count": int(image_count),
        "ai_prediction_count": int(ai_prediction_count),
        "multi_label_motif_count": int(multi_label_count),
        "multi_label_artifact_count": int(multi_label_count),
        "unknown_label_count": int(unknown_label_count),
        "per_museum": per_museum,
    }
