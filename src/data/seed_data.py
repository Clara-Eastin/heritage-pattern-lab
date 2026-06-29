from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd


DYNASTIES = ["先秦", "秦汉", "隋唐五代", "宋辽金", "元", "明", "清"]
MOTIF_FAMILIES = ["动物纹", "植物纹", "几何纹", "人物故事纹", "文字吉祥纹", "山水自然纹", "复合纹样"]
MATERIALS = ["青铜器", "陶瓷器", "织绣", "漆器", "玉石器"]
POSITIONS = ["中心", "边饰", "满铺", "局部", "连续带状"]
SYMMETRIES = ["轴对称", "中心对称", "旋转对称", "非对称"]
TECHNIQUES = ["铸造", "釉彩", "织造", "髹漆", "琢刻"]

MUSEUMS = [
    {
        "name": "故宫博物院",
        "region": "华北",
        "focus": "明清宫廷器物与纹样体系",
        "url": "https://www.dpm.org.cn/",
        "bias": {"明": 0.12, "清": 0.18},
    },
    {
        "name": "上海博物馆",
        "region": "华东",
        "focus": "青铜器、陶瓷与江南审美脉络",
        "url": "https://www.shanghaimuseum.net/",
        "bias": {"先秦": 0.08, "宋辽金": 0.08},
    },
    {
        "name": "中国国家博物馆",
        "region": "华北",
        "focus": "通史型馆藏与国家叙事样本",
        "url": "https://www.chnmuseum.cn/",
        "bias": {"秦汉": 0.08, "清": 0.06},
    },
    {
        "name": "陕西历史博物馆",
        "region": "西北",
        "focus": "周秦汉唐与丝路纹样传播",
        "url": "https://www.sxhm.com/",
        "bias": {"先秦": 0.12, "秦汉": 0.14, "隋唐五代": 0.12},
    },
    {
        "name": "秦始皇帝陵博物院",
        "region": "西北",
        "focus": "秦文化、军阵符号与制度化图像",
        "url": "https://www.bmy.com.cn/",
        "bias": {"秦汉": 0.22},
    },
    {
        "name": "湖北省博物馆",
        "region": "华中",
        "focus": "楚文化、漆器与音乐礼制图像",
        "url": "https://www.hbww.org.cn/",
        "bias": {"先秦": 0.10, "秦汉": 0.08},
    },
    {
        "name": "南京博物院",
        "region": "华东",
        "focus": "六朝至明清的江南器物谱系",
        "url": "https://www.njmuseum.com/",
        "bias": {"宋辽金": 0.08, "明": 0.08, "清": 0.08},
    },
    {
        "name": "河南博物院",
        "region": "中原",
        "focus": "中原文明、礼器与早期纹样源流",
        "url": "https://www.chnmus.net/",
        "bias": {"先秦": 0.14, "秦汉": 0.08},
    },
]

PRODUCT_CATEGORIES = [
    "冰箱贴/徽章/杯垫",
    "丝巾/胶带/包装纸",
    "书签/手环/边饰",
    "盲盒/挂件/玩偶",
    "帆布包/服饰/笔记本",
    "数字壁纸/海报",
    "拼图/画册/教育卡片",
]


def _asset_path(index: int) -> str:
    return f"assets/motifs/motif_{(index % 6) + 1}.svg"


def _museum_for_index(index: int) -> dict[str, object]:
    return MUSEUMS[(index * 3 + index // 9) % len(MUSEUMS)]


def build_seed_frames(sample_size: int = 112) -> dict[str, pd.DataFrame]:
    """Build replaceable course seed data for the Streamlit prototype.

    The records are not presented as real crawled collection items. They keep
    the exact fields required by the crawler/database pipeline so real museum
    records can replace them without changing the visualization pages.
    """
    rng = np.random.default_rng(20260622)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base_colors = ["#7B4B3A", "#2F5D62", "#A33A2B", "#AE8A55", "#40536A", "#687B68", "#6B4E71"]

    artifact_rows: list[dict[str, object]] = []
    annotation_rows: list[dict[str, object]] = []
    feature_rows: list[dict[str, object]] = []

    for i in range(sample_size):
        museum = _museum_for_index(i)
        dynasty = DYNASTIES[i % len(DYNASTIES)]
        motif = MOTIF_FAMILIES[(i * 2 + i // 6) % len(MOTIF_FAMILIES)]
        material = MATERIALS[(i + i // 4) % len(MATERIALS)]
        artifact_id = f"HP{i + 1:04d}"

        period_factor = DYNASTIES.index(dynasty) / (len(DYNASTIES) - 1)
        motif_factor = MOTIF_FAMILIES.index(motif) / (len(MOTIF_FAMILIES) - 1)
        museum_bias = float(museum["bias"].get(dynasty, 0.0))
        complexity = np.clip(0.36 + 0.30 * motif_factor + 0.10 * np.sin(i / 6) + museum_bias + rng.normal(0, 0.055), 0.08, 0.96)
        symmetry = np.clip(0.73 - 0.22 * motif_factor + 0.08 * np.cos(i / 9) + rng.normal(0, 0.045), 0.05, 0.98)
        edge_density = np.clip(0.16 + 0.50 * complexity + rng.normal(0, 0.035), 0.05, 0.92)
        texture = np.clip(0.26 + 0.46 * motif_factor + rng.normal(0, 0.055), 0.02, 0.95)
        color_entropy = np.clip(0.32 + 0.42 * period_factor + 0.06 * museum_bias + rng.normal(0, 0.075), 0.08, 0.98)
        saturation = np.clip(0.38 + 0.24 * np.sin(i / 8) + rng.normal(0, 0.055), 0.05, 0.95)
        brightness = np.clip(0.52 + 0.16 * np.cos(i / 10) + rng.normal(0, 0.04), 0.15, 0.92)
        quality = np.clip(0.70 + 0.24 * rng.random() - (0.08 if i % 17 == 0 else 0), 0.45, 0.98)

        artifact_rows.append(
            {
                "artifact_id": artifact_id,
                "museum_name": museum["name"],
                "source_url": museum["url"],
                "source_item_id": artifact_id,
                "artifact_name": f"{dynasty}{material}{motif}样本{i + 1}",
                "dynasty_raw": dynasty,
                "dynasty_group": dynasty,
                "artifact_category": material,
                "material": material.replace("器", ""),
                "technique": TECHNIQUES[i % len(TECHNIQUES)],
                "dimensions": f"{18 + i % 30} cm",
                "description": f"课程演示样本，用于观察{motif}在{dynasty}阶段的视觉特征、馆藏来源与文创转译潜力。",
                "image_url": "",
                "image_path": _asset_path(i),
                "local_image_path": _asset_path(i),
                "copyright_note": "课程演示种子数据；接入真实馆藏时须保留原始来源、版权声明与采集时间。",
                "crawl_time": now,
                "data_quality_score": round(float(quality), 3),
                "region": museum["region"],
                "museum_focus": museum["focus"],
            }
        )
        annotation_rows.append(
            {
                "artifact_id": artifact_id,
                "motif_primary": motif,
                "motif_family": motif,
                "motif_keywords": f"{motif.replace('纹', '')};传统纹样;{dynasty}",
                "pattern_position": POSITIONS[i % len(POSITIONS)],
                "symmetry_type": SYMMETRIES[i % len(SYMMETRIES)],
                "repetition_type": ["单体", "二方连续", "四方连续", "散点"][i % 4],
                "annotation_source": "demo_seed",
                "annotation_confidence": round(float(np.clip(0.72 + rng.random() * 0.24, 0, 1)), 3),
                "crop_path": _asset_path(i),
            }
        )
        feature_rows.append(
            {
                "artifact_id": artifact_id,
                "dominant_color_1": base_colors[i % len(base_colors)],
                "dominant_color_2": base_colors[(i + 2) % len(base_colors)],
                "dominant_color_3": base_colors[(i + 4) % len(base_colors)],
                "color_entropy": round(float(color_entropy), 4),
                "saturation_mean": round(float(saturation), 4),
                "brightness_mean": round(float(brightness), 4),
                "brightness": round(float(brightness), 4),
                "saturation": round(float(saturation), 4),
                "edge_density": round(float(edge_density), 4),
                "symmetry_score": round(float(symmetry), 4),
                "texture_contrast": round(float(texture), 4),
                "texture_homogeneity": round(float(1 - texture * 0.65), 4),
                "texture_energy": round(float(0.25 + texture * 0.55), 4),
                "texture_score": round(float(texture), 4),
                "lbp_entropy": round(float(np.clip(color_entropy * 0.75 + texture * 0.25, 0, 1)), 4),
                "contour_complexity": round(float(complexity), 4),
                "pattern_density": round(float(np.clip(edge_density * 0.7 + complexity / 3, 0, 1)), 4),
                "complexity_score": round(float(complexity), 4),
                "adaptability_base": round(float(np.clip(0.46 + 0.28 * (1 - motif_factor) + 0.18 * texture, 0, 1)), 4),
            }
        )

    product_rows = []
    for i, category in enumerate(PRODUCT_CATEGORIES):
        museum = MUSEUMS[i % len(MUSEUMS)]
        product_rows.append(
            {
                "product_id": f"CP{i + 1:03d}",
                "product_name": f"{category}设计案例",
                "museum_or_brand": museum["name"],
                "product_category": category,
                "related_motif": MOTIF_FAMILIES[i % len(MOTIF_FAMILIES)],
                "price": int(29 + i * 18),
                "product_shape": ["中心型", "连续型", "带状", "立体", "大面积", "数字", "叙事"][i],
                "design_layout": ["居中", "满铺", "边框", "造型抽象", "平铺", "动态壁纸", "章节叙事"][i],
                "image_url": "",
                "image_path": _asset_path(i),
                "local_image_path": _asset_path(i),
                "source_url": museum["url"],
                "adaptation_label": "demo_reference",
                "crawl_time": now,
            }
        )

    return {
        "artifacts": pd.DataFrame(artifact_rows),
        "motif_annotations": pd.DataFrame(annotation_rows),
        "pattern_features": pd.DataFrame(feature_rows),
        "features": pd.DataFrame(feature_rows),
        "cultural_products": pd.DataFrame(product_rows),
        "products": pd.DataFrame(product_rows),
    }


def write_seed_csvs(output_dir: str | Path) -> None:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, frame in build_seed_frames().items():
        if name in {"features", "products"}:
            continue
        frame.to_csv(output / f"{name}.csv", index=False, encoding="utf-8-sig")
