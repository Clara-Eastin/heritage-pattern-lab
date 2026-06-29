from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests
from PIL import Image, ImageFilter


ROOT = Path(__file__).resolve().parents[2]
SPARQL_ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "HeritagePatternLab/0.2 course research; contact: local classroom project"
COMMONS_THUMB_WIDTH = 900


@dataclass(frozen=True)
class MuseumTarget:
    museum_name: str
    wikidata_qid: str
    region: str
    museum_focus: str
    default_dynasty: str
    official_url: str


DATA_BACKED_MUSEUMS: list[MuseumTarget] = [
    MuseumTarget("中国国家博物馆", "Q1074318", "华北", "通史馆藏与国家叙事样本", "先秦", "https://www.chnmuseum.cn/"),
    MuseumTarget("故宫博物院", "Q2047427", "华北", "明清宫廷器物与装饰纹样", "明", "https://www.dpm.org.cn/"),
    MuseumTarget("上海博物馆", "Q1051293", "华东", "青铜、陶瓷与江南审美脉络", "宋辽金", "https://www.shanghaimuseum.net/"),
    MuseumTarget("南京博物院", "Q1815891", "华东", "江南地区综合馆藏与地方纹样", "明", "https://www.njmuseum.com/"),
    MuseumTarget("河南博物院", "Q857752", "中原", "中原文明、青铜器与早期礼制纹样", "先秦", "https://www.chnmus.net/"),
    MuseumTarget("湖北省博物馆", "Q4391403", "华中", "楚文化、漆器与凤鸟云气纹", "先秦", "https://www.hbww.org.cn/"),
    MuseumTarget("陕西历史博物馆", "Q1151210", "西北", "周秦汉唐连续谱系与丝路纹样", "隋唐五代", "https://www.sxhm.com/"),
    MuseumTarget("秦始皇帝陵博物院", "Q122931722", "西北", "秦代陶俑、车马器与制度化造型", "秦汉", "https://www.bmy.com.cn/"),
    MuseumTarget("湖南博物院", "Q5942029", "华中", "马王堆汉墓、帛画、漆器和凤鸟云气纹", "秦汉", "https://www.hnmuseum.com/"),
    MuseumTarget("宝鸡青铜器博物院", "Q48162947", "西北", "西周青铜器、铭文和礼制纹样", "先秦", "https://www.bjqtm.com/"),
    MuseumTarget("洛阳博物馆", "Q3431632", "中原", "汉魏洛阳、唐三彩与都城文化器物", "隋唐五代", "https://www.lymuseum.com/"),
    MuseumTarget("浙江省博物馆", "Q1278762", "华东", "良渚玉器、江南书画与早期纹样", "先秦", "https://www.zhejiangmuseum.com/"),
    MuseumTarget("广东省博物馆", "Q5613636", "华南", "岭南陶瓷、端砚与海上交流纹样", "清", "https://www.gdmuseum.com/"),
    MuseumTarget("三星堆博物馆", "Q7420771", "西南", "古蜀青铜神像、神树与复合纹样", "先秦", "https://www.sxd.cn/"),
    MuseumTarget("新疆维吾尔自治区博物馆", "Q4306190", "西北", "丝路多元纹样、织物与地域交流", "秦汉", "https://www.xjmuseum.com/"),
]


def query_museum_items(target: MuseumTarget, limit: int = 16) -> list[dict[str, str]]:
    query = f"""
    SELECT ?item ?itemLabel ?image ?inception ?materialLabel WHERE {{
      ?item wdt:P195 wd:{target.wikidata_qid}.
      ?item wdt:P18 ?image.
      OPTIONAL {{ ?item wdt:P571 ?inception. }}
      OPTIONAL {{ ?item wdt:P186 ?material. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "zh,en". }}
    }}
    LIMIT {int(limit)}
    """
    response = requests.get(
        SPARQL_ENDPOINT,
        params={"query": query, "format": "json"},
        headers={"User-Agent": USER_AGENT},
        timeout=45,
    )
    response.raise_for_status()
    rows: list[dict[str, str]] = []
    for item in response.json()["results"]["bindings"]:
        rows.append(
            {
                "item_url": item["item"]["value"],
                "artifact_name": item.get("itemLabel", {}).get("value", "未命名文物"),
                "image_url": item["image"]["value"],
                "inception": item.get("inception", {}).get("value", ""),
                "material_label": item.get("materialLabel", {}).get("value", ""),
            }
        )
    return rows


def crawl_wikidata_museums(limit_per_museum: int = 16, delay_seconds: float = 1.2) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for target in DATA_BACKED_MUSEUMS:
        try:
            rows = query_museum_items(target, limit=limit_per_museum)
        except Exception as exc:
            records.append(
                {
                    "museum_name": target.museum_name,
                    "error": str(exc),
                    "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
            time.sleep(delay_seconds)
            continue
        for row in rows:
            row.update(
                {
                    "museum_name": target.museum_name,
                    "region": target.region,
                    "museum_focus": target.museum_focus,
                    "default_dynasty": target.default_dynasty,
                    "official_url": target.official_url,
                    "collection_qid": target.wikidata_qid,
                    "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
            records.append(row)
        time.sleep(delay_seconds)
    return records


def stable_artifact_id(item_url: str, image_url: str) -> str:
    digest = hashlib.sha1(f"{item_url}|{image_url}".encode("utf-8")).hexdigest()[:12].upper()
    return f"WD{digest}"


def infer_material(name: str, material_hint: str = "") -> str:
    text = f"{name} {material_hint}"
    rules = [
        ("青铜器", ["青铜", "铜", "鼎", "尊", "簋", "盘", "铍"]),
        ("陶瓷器", ["陶", "瓷", "釉", "窑", "三彩", "瓷盘", "瓷碗", "瓷瓶"]),
        ("玉石器", ["玉", "琮", "璧", "龙"]),
        ("织绣", ["帛", "丝", "锦", "绣", "织"]),
        ("漆器", ["漆"]),
        ("书画", ["画", "图", "轴", "碑", "诏书"]),
        ("金银器", ["金", "银"]),
    ]
    for material, keywords in rules:
        if any(keyword in text for keyword in keywords):
            return material
    return material_hint or "综合器物"


def infer_dynasty(name: str, default: str) -> str:
    rules = [
        ("先秦", ["新石器", "良渚", "河姆渡", "红山", "商", "西周", "东周", "春秋", "战国", "先秦"]),
        ("秦汉", ["秦", "汉", "马王堆", "高昌", "吐鲁番"]),
        ("隋唐五代", ["隋", "唐", "五代"]),
        ("宋辽金", ["宋", "辽", "金", "龙泉"]),
        ("元", ["元"]),
        ("明", ["明"]),
        ("清", ["清", "乾隆", "雍正", "光绪", "宣统", "弘历", "颙琰"]),
    ]
    for dynasty, keywords in rules:
        if any(keyword in name for keyword in keywords):
            return dynasty
    return default


def infer_motif_family(name: str) -> tuple[str, str]:
    rules = [
        ("动物纹", ["龙", "凤", "鸟", "兽", "羊", "马", "虎", "鹿", "猴", "鹰", "鱼", "象"]),
        ("植物纹", ["莲", "花", "枝", "树", "草", "梅", "松", "竹"]),
        ("几何纹", ["云", "雷", "几何", "纹", "琮", "璧", "禁"]),
        ("人物故事纹", ["人物", "仕女", "御龙", "访友", "像", "神", "女娲", "伏羲"]),
        ("文字吉祥纹", ["书", "碑", "诏", "铭", "吉利", "文字"]),
        ("山水自然纹", ["山", "水", "景", "富春", "江", "河"]),
    ]
    for family, keywords in rules:
        hits = [keyword for keyword in keywords if keyword in name]
        if hits:
            return family, ";".join(hits)
    return "复合纹样", "馆藏图像;复合装饰"


def _dominant_colors(image: Image.Image) -> tuple[str, str, str]:
    small = image.convert("RGB").resize((80, 80))
    arr = np.asarray(small).reshape(-1, 3)
    if len(arr) == 0:
        return "#687B68", "#AE8A55", "#304B4A"
    # Lightweight deterministic quantization without adding a clustering dependency.
    bins = (arr // 32).astype(int)
    keys, counts = np.unique(bins, axis=0, return_counts=True)
    order = np.argsort(counts)[::-1][:3]
    colors = []
    for key in keys[order]:
        rgb = np.clip(key * 32 + 16, 0, 255).astype(int)
        colors.append("#%02X%02X%02X" % tuple(rgb))
    while len(colors) < 3:
        colors.append(colors[-1] if colors else "#687B68")
    return tuple(colors[:3])


def extract_features_from_image(image: Image.Image) -> dict[str, float | str]:
    image = image.convert("RGB").resize((192, 192))
    arr = np.asarray(image).astype(float) / 255.0
    hsv = image.convert("HSV")
    hsv_arr = np.asarray(hsv).astype(float) / 255.0
    gray = image.convert("L")
    gray_arr = np.asarray(gray).astype(float) / 255.0
    edges = np.asarray(gray.filter(ImageFilter.FIND_EDGES)).astype(float) / 255.0
    hist = np.histogram(gray_arr, bins=32, range=(0, 1), density=False)[0].astype(float)
    hist = hist / max(hist.sum(), 1e-9)
    entropy = float(-(hist * np.log2(hist + 1e-9)).sum() / 5)
    saturation = float(hsv_arr[:, :, 1].mean())
    brightness = float(gray_arr.mean())
    edge_density = float((edges > 0.18).mean())
    texture = float(gray_arr.std())
    complexity = float(np.clip(edge_density * 0.62 + entropy * 0.38, 0, 1))
    left = gray_arr[:, :96]
    right = np.fliplr(gray_arr[:, 96:])
    symmetry = float(np.clip(1 - np.abs(left - right).mean() * 2.2, 0, 1))
    c1, c2, c3 = _dominant_colors(image)
    return {
        "dominant_color_1": c1,
        "dominant_color_2": c2,
        "dominant_color_3": c3,
        "color_entropy": round(float(np.clip(entropy, 0, 1)), 4),
        "saturation_mean": round(float(np.clip(saturation, 0, 1)), 4),
        "brightness_mean": round(float(np.clip(brightness, 0, 1)), 4),
        "brightness": round(float(np.clip(brightness, 0, 1)), 4),
        "saturation": round(float(np.clip(saturation, 0, 1)), 4),
        "edge_density": round(float(np.clip(edge_density, 0, 1)), 4),
        "symmetry_score": round(symmetry, 4),
        "texture_contrast": round(float(np.clip(texture * 2.2, 0, 1)), 4),
        "texture_homogeneity": round(float(np.clip(1 - texture, 0, 1)), 4),
        "texture_energy": round(float(np.clip(0.25 + texture, 0, 1)), 4),
        "texture_score": round(float(np.clip(texture * 2.2, 0, 1)), 4),
        "lbp_entropy": round(float(np.clip(entropy * 0.72 + texture * 0.28, 0, 1)), 4),
        "contour_complexity": round(complexity, 4),
        "pattern_density": round(float(np.clip(edge_density * 0.7 + complexity * 0.3, 0, 1)), 4),
        "complexity_score": round(complexity, 4),
        "adaptability_base": round(float(np.clip(0.58 + symmetry * 0.16 - abs(complexity - 0.55) * 0.22, 0, 1)), 4),
    }


def commons_download_url(url: str, width: int = COMMONS_THUMB_WIDTH) -> str:
    """Prefer Wikimedia thumbnail delivery over original-file redirects.

    Commons explicitly rate-limits disruptive original-file downloads. Adding
    the width parameter to Special:FilePath/Redirect routes the request to a
    generated thumbnail, which is enough for classroom feature extraction and
    keeps the crawler polite.
    """
    parsed = urlparse(url)
    if "commons.wikimedia.org" not in parsed.netloc:
        return url
    separator = "&" if parsed.query else "?"
    if "width=" in parsed.query:
        return url
    return f"{url}{separator}width={int(width)}"


def download_image(url: str, output_path: Path) -> Image.Image | None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        try:
            return Image.open(output_path).convert("RGB")
        except Exception:
            output_path.unlink(missing_ok=True)
    response = requests.get(commons_download_url(url), headers={"User-Agent": USER_AGENT}, timeout=40)
    response.raise_for_status()
    image = Image.open(BytesIO(response.content)).convert("RGB")
    image.thumbnail((900, 900))
    image.save(output_path, quality=88)
    return image


def records_to_frames(records: Iterable[dict[str, str]], image_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    image_root = image_dir or (ROOT / "assets" / "crawled")
    artifact_rows: list[dict[str, object]] = []
    annotation_rows: list[dict[str, object]] = []
    feature_rows: list[dict[str, object]] = []

    for record in records:
        if record.get("error") or not record.get("image_url") or not record.get("item_url"):
            continue
        artifact_id = stable_artifact_id(record["item_url"], record["image_url"])
        local_rel = Path("assets") / "crawled" / record["museum_name"] / f"{artifact_id}.jpg"
        local_abs = ROOT / local_rel
        try:
            image = download_image(record["image_url"], local_abs)
        except Exception:
            continue
        if image is None:
            continue

        artifact_name = record.get("artifact_name", "未命名文物")
        material = infer_material(artifact_name, record.get("material_label", ""))
        dynasty = infer_dynasty(artifact_name, record.get("default_dynasty", "待考"))
        motif_family, motif_keywords = infer_motif_family(artifact_name)
        features = extract_features_from_image(image)
        source_item_id = record["item_url"].rstrip("/").rsplit("/", 1)[-1]

        artifact_rows.append(
            {
                "artifact_id": artifact_id,
                "museum_name": record["museum_name"],
                "source_url": record["item_url"],
                "source_item_id": source_item_id,
                "artifact_name": artifact_name,
                "dynasty_raw": dynasty,
                "dynasty_group": dynasty,
                "artifact_category": material,
                "material": material.replace("器", ""),
                "technique": "公开图像特征提取",
                "dimensions": "",
                "description": f"Wikidata/Commons 开放元数据补充样本；图片来源于 Commons，馆藏机构为{record['museum_name']}。",
                "image_url": record["image_url"],
                "image_path": str(local_rel).replace("\\", "/"),
                "local_image_path": str(local_rel).replace("\\", "/"),
                "copyright_note": "Wikidata/Commons 开放元数据与图片链接；课程研究展示使用，版权与许可请以 Commons 文件页为准。",
                "crawl_time": record.get("crawl_time", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                "data_quality_score": 0.88,
                "region": record.get("region", ""),
                "museum_focus": record.get("museum_focus", ""),
            }
        )
        annotation_rows.append(
            {
                "artifact_id": artifact_id,
                "motif_primary": motif_family,
                "motif_family": motif_family,
                "motif_keywords": motif_keywords,
                "pattern_position": "图像局部",
                "symmetry_type": "算法估计",
                "repetition_type": "待人工校验",
                "annotation_source": "wikidata_commons_rule",
                "annotation_confidence": 0.72,
                "crop_path": str(local_rel).replace("\\", "/"),
            }
        )
        feature_row = {"artifact_id": artifact_id}
        feature_row.update(features)
        feature_rows.append(feature_row)

    return {
        "artifacts": pd.DataFrame(artifact_rows),
        "motif_annotations": pd.DataFrame(annotation_rows),
        "pattern_features": pd.DataFrame(feature_rows),
    }
