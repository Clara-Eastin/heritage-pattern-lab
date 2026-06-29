"""数据库迁移: 新增 artifact_motif_evidence 表。

用途: 存储文本纹样证据、覆盖比例推断和主导度计算结果。

注意:
  - artifacts.artifact_id 和 artifact_images.image_id 均无正式 PK/UNIQUE 约束，
    无法创建 SQLite FOREIGN KEY。这是兼容现有数据库的临时措施。
  - 应用层负责参照完整性：插入前验证 artifact_id 存在于 artifacts 表，
    image_id 非空时验证其存在于 artifact_images 表。
  - 迁移使用事务，失败时自动回滚。
  - 支持安全重复执行（幂等）。
  - 不修改现有 17 张表中的数据。

运行:
  .venv/Scripts/python.exe scripts/migrate_motif_text_analysis.py
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
BACKUP_DIR = ROOT / "database" / "backups"

TABLE_NAME = "artifact_motif_evidence"

CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
    evidence_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    artifact_id           TEXT NOT NULL,
    image_id              TEXT,
    fine_motif_label      TEXT NOT NULL,
    canonical_motif_label TEXT NOT NULL,
    matched_keyword       TEXT,
    evidence_text         TEXT NOT NULL,
    evidence_start        INTEGER,
    evidence_end          INTEGER,
    clause_text           TEXT NOT NULL,
    clause_start          INTEGER NOT NULL,
    clause_end            INTEGER NOT NULL,
    evidence_source       TEXT NOT NULL,
    evidence_level        TEXT NOT NULL,
    evidence_hash         TEXT NOT NULL,
    visual_confidence     REAL,
    text_confidence       REAL,
    fusion_confidence     REAL,
    area_ratio_min        REAL,
    area_ratio_max        REAL,
    estimated_area_ratio  REAL,
    area_ratio_level      TEXT,
    area_ratio_method     TEXT NOT NULL DEFAULT 'unavailable',
    area_ratio_evidence   TEXT,
    motif_dominance_score REAL,
    dominance_level       TEXT,
    model_version         TEXT,
    rule_version          TEXT NOT NULL,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,

    -- 证据指纹唯一约束 (避免重复插入)
    UNIQUE(evidence_hash),

    -- 值域约束
    CHECK(visual_confidence IS NULL OR (visual_confidence >= 0 AND visual_confidence <= 1)),
    CHECK(text_confidence IS NULL OR (text_confidence >= 0 AND text_confidence <= 1)),
    CHECK(fusion_confidence IS NULL OR (fusion_confidence >= 0 AND fusion_confidence <= 1)),
    CHECK(area_ratio_min IS NULL OR (area_ratio_min >= 0 AND area_ratio_min <= 1)),
    CHECK(area_ratio_max IS NULL OR (area_ratio_max >= 0 AND area_ratio_max <= 1)),
    CHECK(estimated_area_ratio IS NULL OR (estimated_area_ratio >= 0 AND estimated_area_ratio <= 1)),
    CHECK(motif_dominance_score IS NULL OR (motif_dominance_score >= 0 AND motif_dominance_score <= 1)),
    -- 子句位置约束: 0 <= evidence_start <= evidence_end <= clause_end
    CHECK(clause_start >= 0),
    CHECK(clause_end >= clause_start),
    CHECK(evidence_start IS NULL OR evidence_start >= clause_start),
    CHECK(evidence_end IS NULL OR evidence_end <= clause_end),
    CHECK(evidence_start IS NULL OR evidence_end IS NULL OR evidence_end >= evidence_start),
    CHECK(area_ratio_min IS NULL OR area_ratio_max IS NULL OR area_ratio_min <= area_ratio_max),
    CHECK(area_ratio_method IN (
        'text_explicit','text_inferred','qwen_estimated',
        'bounding_box','segmentation','unavailable'
    ))
)
"""

INDEXES = [
    f"CREATE INDEX IF NOT EXISTS idx_me_artifact ON {TABLE_NAME}(artifact_id)",
    f"CREATE INDEX IF NOT EXISTS idx_me_fine_label ON {TABLE_NAME}(fine_motif_label)",
    f"CREATE INDEX IF NOT EXISTS idx_me_canon_label ON {TABLE_NAME}(canonical_motif_label)",
    f"CREATE INDEX IF NOT EXISTS idx_me_artifact_fine ON {TABLE_NAME}(artifact_id, fine_motif_label)",
    f"CREATE INDEX IF NOT EXISTS idx_me_source ON {TABLE_NAME}(evidence_source)",
    f"CREATE INDEX IF NOT EXISTS idx_me_dominance ON {TABLE_NAME}(dominance_level, motif_dominance_score)",
    f"CREATE INDEX IF NOT EXISTS idx_me_area_level ON {TABLE_NAME}(area_ratio_level)",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def backup_database() -> Path:
    """创建带时间戳的数据库备份。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"heritage_patterns_before_motif_text_{ts}.db"
    shutil.copy2(str(DB_PATH), str(backup_path))
    size_mb = backup_path.stat().st_size / (1024 * 1024)
    print(f"  备份已创建: {backup_path} ({size_mb:.1f} MB)")
    return backup_path


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def run_migration() -> bool:
    """执行迁移。成功返回 True，失败回滚返回 False。"""
    if not DB_PATH.exists():
        print(f"错误: 数据库文件不存在: {DB_PATH}")
        return False

    print(f"数据库: {DB_PATH}")
    print(f"表名: {TABLE_NAME}")

    # 备份
    backup_path = backup_database()

    conn = sqlite3.connect(str(DB_PATH))
    success = False

    try:
        # 启用外键
        conn.execute("PRAGMA foreign_keys = ON")

        # 迁移前结构
        if table_exists(conn, TABLE_NAME):
            col_before = conn.execute(
                f"PRAGMA table_info({TABLE_NAME})"
            ).fetchall()
            print(f"\n  表 {TABLE_NAME} 已存在 ({len(col_before)} 列)")
        else:
            print(f"\n  表 {TABLE_NAME} 不存在，将新建")

        # 事务开始
        conn.execute("BEGIN")

        # 建表
        conn.execute(CREATE_TABLE_SQL)

        # 建索引
        for idx_sql in INDEXES:
            conn.execute(idx_sql)

        conn.execute("COMMIT")
        success = True

    except Exception as exc:
        conn.execute("ROLLBACK")
        print(f"\n  迁移失败，已回滚: {exc}")
        print(f"  备份文件可用于恢复: {backup_path}")
        return False

    finally:
        if not success:
            conn.close()
            return False

    # 迁移后验证
    print("\n  迁移后验证...")

    # 检查表结构
    cols = conn.execute(f"PRAGMA table_info({TABLE_NAME})").fetchall()
    print(f"  字段数: {len(cols)}")
    for c in cols:
        print(f"    {c[1]}  {c[2]}  pk={c[5]}")

    # 检查索引
    idxs = conn.execute(f"PRAGMA index_list({TABLE_NAME})").fetchall()
    print(f"  索引数: {len(idxs)}")
    for idx in idxs:
        info = conn.execute(f"PRAGMA index_info({idx[1]})").fetchall()
        cols_idx = [str(i[2]) for i in info]
        print(f"    {idx[1]}  unique={idx[2]}  cols={cols_idx}")

    # 完整性检查
    ic = conn.execute("PRAGMA integrity_check").fetchone()[0]
    print(f"\n  integrity_check: {ic}")

    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    print(f"  foreign_key violations: {len(fk)}")
    for v in fk:
        print(f"    {v}")

    conn.close()

    print(f"\n  迁移完成。")
    print(f"  备份: {backup_path}")
    return True


def main() -> int:
    print(f"=== 数据库迁移: {TABLE_NAME} ===")
    print(f"时间: {now_utc()}")
    print()

    if run_migration():
        print("\n成功。")
        return 0
    else:
        print("\n失败，数据库未修改。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
