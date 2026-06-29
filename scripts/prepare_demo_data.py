from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data.seed_data import build_seed_frames, write_seed_csvs
from src.database.connection import initialize_database


def main() -> None:
    database_path = ROOT / "database" / "heritage_patterns.db"
    initialize_database(database_path, build_seed_frames())
    write_seed_csvs(ROOT / "data" / "processed")
    print(f"Demo database prepared: {database_path}")


if __name__ == "__main__":
    main()
