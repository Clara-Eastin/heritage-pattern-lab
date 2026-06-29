from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys

import requests
from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.motif_sources import REAL_MOTIF_REFERENCES


def crop_by_ratio(image: Image.Image, box: tuple[float, float, float, float]) -> Image.Image:
    width, height = image.size
    left, top, right, bottom = box
    pixels = (
        int(left * width),
        int(top * height),
        int(right * width),
        int(bottom * height),
    )
    cropped = image.crop(pixels)
    cropped = ImageOps.exif_transpose(cropped).convert("RGB")
    cropped.thumbnail((960, 720), Image.Resampling.LANCZOS)
    return cropped


def main() -> None:
    for item in REAL_MOTIF_REFERENCES:
        source_path = ROOT / str(item["source_image_path"])
        crop_path = ROOT / str(item["crop_path"])
        source_path.parent.mkdir(parents=True, exist_ok=True)
        crop_path.parent.mkdir(parents=True, exist_ok=True)

        if source_path.exists():
            image = Image.open(source_path)
        else:
            response = requests.get(str(item["image_url"]), timeout=30)
            response.raise_for_status()
            image = Image.open(BytesIO(response.content))
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.save(source_path, quality=92)

        cropped = crop_by_ratio(image, tuple(item["crop_box"]))
        cropped.save(crop_path, quality=92)
        print(f"prepared {item['reference_id']} -> {crop_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
