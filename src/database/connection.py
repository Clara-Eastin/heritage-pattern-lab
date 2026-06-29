from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd


TABLE_ALIASES = {
    "features": "pattern_features",
    "products": "cultural_products",
}


def initialize_database(db_path: str | Path, frames: dict[str, pd.DataFrame]) -> Path:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        for name, frame in frames.items():
            table_name = TABLE_ALIASES.get(name, name)
            if name in TABLE_ALIASES:
                continue
            frame.to_sql(table_name, conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    return path


def load_table(db_path: str | Path, table_name: str) -> pd.DataFrame:
    table = TABLE_ALIASES.get(table_name, table_name)
    conn = sqlite3.connect(db_path)
    try:
        frame = pd.read_sql_query(f"SELECT * FROM {table}", conn)
    finally:
        conn.close()
    return frame.copy()


def query_database(db_path: str | Path, sql: str, params: tuple | None = None) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    try:
        frame = pd.read_sql_query(sql, conn, params=params or ())
    finally:
        conn.close()
    return frame.copy()
