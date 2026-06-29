from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.bootstrap import DB_PATH, ensure_database
from src.data.image_provenance import sync_image_provenance


def main() -> None:
    ensure_database()
    audit = sync_image_provenance(DB_PATH, force=True)
    print("Image provenance audit")
    for key, value in audit["stats"].items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    main()
