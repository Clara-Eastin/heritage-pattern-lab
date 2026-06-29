from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image, ImageFilter, ImageOps


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
CANDIDATE_DIR = ROOT / "data" / "crops" / "candidates"

CROP_REVIEW_COLUMNS: dict[str, str] = {
    "x": "INTEGER",
    "y": "INTEGER",
    "w": "INTEGER",
    "h": "INTEGER",
    "verified": "INTEGER DEFAULT 0",
    "review_status": "TEXT",
    "reviewer": "TEXT",
    "review_time": "TEXT",
    "source_url": "TEXT",
    "source_image_url": "TEXT",
    "museum_name": "TEXT",
    "artifact_name": "TEXT",
    "dynasty_group": "TEXT",
    "copyright_note": "TEXT",
    "created_time": "TEXT",
    "candidate_method": "TEXT",
    "is_candidate": "INTEGER DEFAULT 1",
}


def _read_table(conn: sqlite3.Connection, table_name: str) -> pd.DataFrame:
    try:
        return pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    except Exception:
        return pd.DataFrame()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _normal_path(path: Path | str | None) -> str:
    """将项目内路径转换为适合数据库保存的相对路径。"""
    if path is None:
        return ""

    path_obj = Path(path)

    if path_obj.is_absolute():
        absolute_path = path_obj.resolve()
    else:
        absolute_path = (ROOT / path_obj).resolve()

    try:
        return absolute_path.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return ""

def ensure_crop_review_schema(db_path: str | Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    try:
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
        existing = pd.read_sql_query("PRAGMA table_info(pattern_crops)", conn)
        existing_columns = set(existing["name"].tolist())
        for column, column_type in CROP_REVIEW_COLUMNS.items():
            if column not in existing_columns:
                conn.execute(f"ALTER TABLE pattern_crops ADD COLUMN {column} {column_type}")
        conn.commit()
    finally:
        conn.close()


def _resolve_path(path_value: Any) -> Path | None:
    if path_value is None or pd.isna(path_value):
        return None
    path = Path(str(path_value))
    if not path.is_absolute():
        path = ROOT / path
    return path if path.exists() and path.is_file() else None


def _candidate_box(image: Image.Image) -> tuple[int, int, int, int]:
    width, height = image.size
    min_side = min(width, height)
    crop_size = max(128, int(min_side * 0.55))
    crop_size = min(crop_size, width, height)

    gray = ImageOps.grayscale(image)
    edges = gray.filter(ImageFilter.FIND_EDGES)
    candidates: list[tuple[float, int, int]] = []
    for xr in [0.2, 0.35, 0.5, 0.65, 0.8]:
        for yr in [0.25, 0.4, 0.55, 0.7]:
            x = int(width * xr - crop_size / 2)
            y = int(height * yr - crop_size / 2)
            x = max(0, min(x, width - crop_size))
            y = max(0, min(y, height - crop_size))
            patch = edges.crop((x, y, x + crop_size, y + crop_size))
            score = float(sum(patch.getdata())) / float(crop_size * crop_size)
            candidates.append((score, x, y))
    _, x, y = max(candidates, key=lambda item: item[0])
    return x, y, crop_size, crop_size


def generate_crop_candidates(
    db_path: str | Path = DB_PATH,
    max_candidates: int | None = None,
    overwrite: bool = False,
) -> dict[str, int]:
    """Generate review candidates from real original images.

    Candidates are never marked as verified automatically. They are stored so a
    human can review and confirm the crop later.
    """
    ensure_crop_review_schema(db_path)
    CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(db_path)
    try:
        images = _read_table(conn, "artifact_images")
        existing = _read_table(conn, "pattern_crops")
        if images.empty:
            return {"candidate_count": 0, "created_count": 0, "skipped_count": 0}

        existing_ids = set(existing.get("crop_id", pd.Series(dtype=str)).dropna().astype(str))
        rows: list[dict[str, Any]] = []
        created = 0
        skipped = 0
        for _, row in images.iterrows():
            if max_candidates is not None and created >= max_candidates:
                break
            artifact_id = str(row.get("artifact_id"))
            image_id = str(row.get("image_id"))
            crop_id = f"CAND_{artifact_id}_01"
            if crop_id in existing_ids and not overwrite:
                skipped += 1
                continue
            image_path = _resolve_path(row.get("image_path"))
            if not image_path:
                skipped += 1
                continue
            try:
                with Image.open(image_path) as image:
                    image = image.convert("RGB")
                    x, y, w, h = _candidate_box(image)
                    crop = image.crop((x, y, x + w, y + h))
                    crop_path = CANDIDATE_DIR / f"{crop_id}.jpg"
                    crop.save(crop_path, quality=92)
                    crop_width, crop_height = crop.size
            except Exception:
                skipped += 1
                continue

            rows.append(
                {
                    "crop_id": crop_id,
                    "image_id": image_id,
                    "artifact_id": artifact_id,
                    "crop_path": _normal_path(crop_path),
                    "motif_family": row.get("motif_family"),
                    "crop_sha256": _sha256_file(crop_path),
                    "width": crop_width,
                    "height": crop_height,
                    "is_manual_crop": 0,
                    "audit_status": "候选",
                    "audit_note": "由真实原文物图像自动生成的待复核裁剪候选，不参与建模。",
                    "x": x,
                    "y": y,
                    "w": w,
                    "h": h,
                    "verified": 0,
                    "review_status": "待人工复核",
                    "reviewer": None,
                    "review_time": None,
                    "source_url": row.get("source_url"),
                    "source_image_url": row.get("source_image_url"),
                    "museum_name": row.get("museum_name"),
                    "artifact_name": row.get("artifact_name"),
                    "dynasty_group": row.get("dynasty_group"),
                    "copyright_note": row.get("copyright_note"),
                    "created_time": now,
                    "candidate_method": "edge-density-grid-v1",
                    "is_candidate": 1,
                }
            )
            created += 1

        if rows:
            new_frame = pd.DataFrame(rows)
            if overwrite and not existing.empty:
                keep = existing.loc[~existing["crop_id"].isin(new_frame["crop_id"])].copy()
                final = pd.concat([keep, new_frame], ignore_index=True)
            elif not existing.empty:
                final = pd.concat([existing, new_frame], ignore_index=True)
            else:
                final = new_frame
            final = final.drop_duplicates("crop_id", keep="last")
            final.to_sql("pattern_crops", conn, if_exists="replace", index=False)
            conn.commit()

        total = int(pd.read_sql_query("SELECT COUNT(*) AS n FROM pattern_crops", conn)["n"].iloc[0])
        return {"candidate_count": total, "created_count": created, "skipped_count": skipped}
    finally:
        conn.close()


def update_crop_review(
    crop_id: str,
    *,
    verified: bool,
    reviewer: str = "course-review",
    review_status: str | None = None,
    db_path: str | Path = DB_PATH,
) -> None:
    ensure_crop_review_schema(db_path)
    status = review_status or ("已复核" if verified else "待人工复核")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            UPDATE pattern_crops
            SET verified = ?, review_status = ?, reviewer = ?, review_time = ?, is_manual_crop = ?
            WHERE crop_id = ?
            """,
            (
                1 if verified else 0,
                status,
                reviewer,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                1 if verified else 0,
                crop_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()
