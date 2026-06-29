from __future__ import annotations

from pathlib import Path


REAL_MOTIF_ROOT = Path("assets/real_motifs")


REAL_MOTIF_REFERENCES = [
    {
        "reference_id": "taotie_fangding_met",
        "motif": "饕餮纹",
        "motif_family": "动物纹",
        "artifact_name": "Rectangular cauldron (Fangding)",
        "collection": "The Metropolitan Museum of Art",
        "period": "商代",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP140735.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/60594",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "taotie_fangding_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "taotie_fangding_met.jpg"),
        "crop_box": (0.18, 0.18, 0.82, 0.78),
    },
    {
        "reference_id": "yunlei_gu_met",
        "motif": "云雷纹 / 青铜几何底纹",
        "motif_family": "几何纹",
        "artifact_name": "Wine beaker (Gu)",
        "collection": "The Metropolitan Museum of Art",
        "period": "商代",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP702326.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/662310",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "yunlei_gu_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "yunlei_gu_met.jpg"),
        "crop_box": (0.20, 0.14, 0.80, 0.80),
    },
    {
        "reference_id": "lotus_carp_jar_met",
        "motif": "莲池纹",
        "motif_family": "植物纹",
        "artifact_name": "Jar with carp in lotus pond",
        "collection": "The Metropolitan Museum of Art",
        "period": "明代嘉靖",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP342697.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/42549",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "lotus_carp_jar_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "lotus_carp_jar_met.jpg"),
        "crop_box": (0.18, 0.20, 0.82, 0.78),
    },
    {
        "reference_id": "peony_scroll_bottle_met",
        "motif": "缠枝牡丹纹",
        "motif_family": "植物纹",
        "artifact_name": "Bottle with Peony Scroll",
        "collection": "The Metropolitan Museum of Art",
        "period": "元代",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP274702.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/49216",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "peony_scroll_bottle_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "peony_scroll_bottle_met.jpg"),
        "crop_box": (0.18, 0.16, 0.82, 0.82),
    },
    {
        "reference_id": "dragon_phoenix_dish_met",
        "motif": "龙凤纹",
        "motif_family": "复合纹样",
        "artifact_name": "Dish with Dragon and Phoenix",
        "collection": "The Metropolitan Museum of Art",
        "period": "明代万历",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP-14609-080.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/42543",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "dragon_phoenix_dish_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "dragon_phoenix_dish_met.jpg"),
        "crop_box": (0.18, 0.18, 0.82, 0.82),
    },
    {
        "reference_id": "wave_dragon_bowl_met",
        "motif": "海水龙纹",
        "motif_family": "山水自然纹",
        "artifact_name": "Bowl with dragons amid waves",
        "collection": "The Metropolitan Museum of Art",
        "period": "五代至北宋",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP356176.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/39649",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "wave_dragon_bowl_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "wave_dragon_bowl_met.jpg"),
        "crop_box": (0.12, 0.18, 0.88, 0.80),
    },
    {
        "reference_id": "phoenix_vase_met",
        "motif": "凤鸟纹",
        "motif_family": "动物纹",
        "artifact_name": "Vase with dragon and phoenix",
        "collection": "The Metropolitan Museum of Art",
        "period": "清代",
        "image_url": "https://images.metmuseum.org/CRDImages/as/web-large/DP-14153-056.jpg",
        "source_url": "https://www.metmuseum.org/art/collection/search/41919",
        "license_note": "The Met Open Access，公共领域图像",
        "source_image_path": str(REAL_MOTIF_ROOT / "source" / "phoenix_vase_met.jpg"),
        "crop_path": str(REAL_MOTIF_ROOT / "crops" / "phoenix_vase_met.jpg"),
        "crop_box": (0.18, 0.16, 0.82, 0.82),
    },
]


def references_by_family() -> dict[str, list[dict[str, object]]]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for item in REAL_MOTIF_REFERENCES:
        grouped.setdefault(str(item["motif_family"]), []).append(item)
    return grouped


def reference_for_family(motif_family: str | None) -> dict[str, object] | None:
    if not motif_family:
        return None
    items = references_by_family().get(str(motif_family), [])
    return items[0] if items else None


def local_crop_path(item: dict[str, object]) -> Path:
    return Path(str(item["crop_path"]))
