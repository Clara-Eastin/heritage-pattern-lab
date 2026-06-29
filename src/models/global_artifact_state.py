"""全局文物状态管理 — session_state["current_artifact"] + 上传→AI全流程管线。

所有页面读取同一个 current_artifact，上传后全局同步刷新。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
UPLOAD_DIR = ROOT / "assets" / "crawled" / "用户上传"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_global_state() -> None:
    """初始化全局 session_state 结构。"""
    if "current_artifact" not in st.session_state:
        st.session_state.current_artifact = {
            "artifact_id": None,
            "artifact_name": "",
            "dynasty_group": "未知",
            "image": None,           # PIL Image 对象
            "image_path": "",        # 本地路径
            "ai_result": {},         # Qwen API 原始+标准化结果
            "motif_result": {},      # 纹样标签+置信度
            "feature_result": {},    # 图像特征
            "design_result": {},     # 文创适配评分
            "report": {},            # AI 分析报告文本
            "is_uploaded": False,
        }


def get_current_artifact() -> dict:
    """获取当前文物状态。"""
    init_global_state()
    return st.session_state.current_artifact


def has_uploaded_artifact() -> bool:
    """是否有已上传并分析完成的文物。"""
    return st.session_state.get("current_artifact", {}).get("is_uploaded", False)


def get_artifact_image():
    """获取当前文物图片（PIL Image 或 None）。"""
    ca = get_current_artifact()
    img = ca.get("image")
    if img is not None:
        return img
    # 回退到本地路径
    img_path = ca.get("image_path", "")
    if img_path:
        p = Path(img_path)
        if not p.is_absolute():
            p = ROOT / p
        if p.exists():
            from PIL import Image
            return Image.open(p)
    return None


def get_artifact_image_path() -> str | None:
    """获取当前文物图片的可用路径。"""
    ca = get_current_artifact()
    img_path = ca.get("image_path", "")
    if img_path:
        p = Path(img_path)
        if not p.is_absolute():
            p = ROOT / p
        if p.exists():
            return str(p)
    return None


# ═══════════════════════════════════════════════
# 上传 + AI 全流程管线
# ═══════════════════════════════════════════════

def run_full_upload_pipeline() -> bool:
    """上传→命名→AI分析→写入DB→更新全局状态→返回True表示有新数据。

    在页面的 st.form 中使用。
    """
    from src.ai.qwen_vl_client import QwenVLClient
    from src.ai.motif_classifier import (
        build_prompt, normalize_prediction, parse_qwen_json_response,
        save_prediction, ensure_ai_tables,
    )
    from src.models.fusion_classifier import upsert_image_features, run_feature_clustering, fuse_existing_predictions
    from src.models.image_features import compute_image_metrics

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    with st.form("upload_pipeline_form"):
        uploaded_file = st.file_uploader("选择文物图片", type=["png", "jpg", "jpeg", "webp"])
        col_n, col_d = st.columns([2, 1])
        with col_n:
            artifact_name = st.text_input("文物名称", placeholder="请输入文物名称")
        with col_d:
            dynasty_group = st.selectbox(
                "朝代", ["先秦", "秦汉", "魏晋南北朝", "隋唐五代", "宋辽金", "元", "明", "清", "未知"]
            )
        submitted = st.form_submit_button("开始AI全流程分析", type="primary", use_container_width=True)

    if not submitted:
        return False

    if uploaded_file is None or not artifact_name.strip():
        st.warning("请填写文物名称并选择图片。")
        return False

    file_bytes = uploaded_file.getvalue()
    file_hash = hashlib.sha256(file_bytes).hexdigest()[:16]
    artifact_id = f"UP{file_hash}"
    local_rel = f"assets/crawled/用户上传/{artifact_id}.jpg"
    local_abs = ROOT / local_rel
    local_abs.write_bytes(file_bytes)

    from PIL import Image
    pil_image = Image.open(local_abs)

    # ── 写入数据库 ──
    ensure_ai_tables(DB_PATH)
    conn = sqlite3.connect(str(DB_PATH))
    now = _now()
    img_id = f"IMG_{artifact_id}"

    ex = conn.execute("SELECT 1 FROM artifacts WHERE artifact_id = ?", (artifact_id,)).fetchone()
    if ex:
        conn.execute(
            "UPDATE artifacts SET artifact_name=?, dynasty_group=?, image_path=?, crawl_time=? WHERE artifact_id=?",
            (artifact_name, dynasty_group, local_rel, now, artifact_id),
        )
    else:
        conn.execute(
            """INSERT INTO artifacts (artifact_id, museum_name, artifact_name, dynasty_group, dynasty_raw,
               image_path, image_url, crawl_time, record_source, data_quality_score, region, museum_focus,
               artifact_category, material, copyright_note)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (artifact_id, "用户上传", artifact_name, dynasty_group, dynasty_group,
             local_rel, "", now, "user_upload", 0.80, "用户上传", "用户上传图片",
             "综合器物", "综合", "用户上传，课程研究展示使用"),
        )
    conn.execute(
        "INSERT OR IGNORE INTO artifact_images (image_id, artifact_id, image_path, source_url, copyright_note) VALUES (?,?,?,?,?)",
        (img_id, artifact_id, local_rel, "", "用户上传"),
    )
    conn.commit()

    # ── 调用 Qwen API ──
    st.info("正在调用 Qwen3-VL-Plus 进行纹样识别…")
    try:
        client = QwenVLClient.from_env()
        metadata = {
            "artifact_name": artifact_name, "dynasty_group": dynasty_group,
            "material": "综合", "artifact_category": "综合器物", "description": "用户上传图片",
        }
        prompt = build_prompt(metadata)
        result = client.classify_image(local_abs, prompt)
        raw = parse_qwen_json_response(result.content)
        prediction = normalize_prediction(raw, metadata=metadata)
        save_prediction(
            DB_PATH, artifact_id=artifact_id, image_id=img_id,
            prediction=prediction, raw_response=result.content,
            status="success", usage=result.usage, elapsed_seconds=result.elapsed_seconds,
        )

        # 图像特征
        metrics = compute_image_metrics(local_abs)
        upsert_image_features(DB_PATH, artifact_id=artifact_id, image_id=img_id, image_path=local_abs)
        run_feature_clustering(DB_PATH)
        fuse_existing_predictions(DB_PATH)

        conn.close()
        st.cache_data.clear()

        # ── 填充 session_state ──
        init_global_state()
        motif_labels = {}
        for item in prediction.get("motif_labels", []):
            motif_labels[item["label"]] = item["confidence"]

        # 设计评分（7品类简易计算）
        design_scores = _compute_design_scores(prediction, metrics)

        st.session_state.current_artifact = {
            "artifact_id": artifact_id,
            "artifact_name": artifact_name,
            "dynasty_group": dynasty_group,
            "image": pil_image,
            "image_path": local_rel,
            "ai_result": {
                "artifact_form": prediction.get("artifact_form", []),
                "subject_themes": prediction.get("subject_themes", []),
                "dominant_colors": prediction.get("dominant_colors", []),
                "symmetry_level": prediction.get("symmetry_level", 0),
                "visual_complexity": prediction.get("visual_complexity", 0),
                "texture_richness": prediction.get("texture_richness", 0),
                "overall_reasoning": prediction.get("overall_reasoning", ""),
                "model_name": prediction.get("model_name", "qwen3-vl-plus"),
                "tokens": result.usage.get("total_tokens", 0),
                "elapsed": result.elapsed_seconds,
                "status": "success",
            },
            "motif_result": {
                "labels": motif_labels,
                "primary_motif": prediction.get("motif_labels", [{}])[0].get("label", "未识别") if prediction.get("motif_labels") else "未识别",
                "has_surface_motif": prediction.get("has_surface_motif", False),
            },
            "feature_result": {
                "complexity_score": metrics.get("complexity_score", 0.5),
                "symmetry_score": metrics.get("symmetry_score", 0.5),
                "edge_density": metrics.get("edge_density", 0.5),
                "color_entropy": metrics.get("color_entropy", 0.5),
                "texture_contrast": metrics.get("texture_contrast", 0.5),
                "repetition_score": metrics.get("repetition_score", 0.5),
                "texture_richness": metrics.get("texture_richness", 0.5),
                "pattern_density": metrics.get("pattern_density", 0.5),
            },
            "design_result": design_scores,
            "report": _build_ai_report(artifact_name, dynasty_group, prediction, metrics),
            "is_uploaded": True,
        }
        return True

    except Exception as exc:
        conn.close()
        st.error(f"AI 分析失败：{exc}")
        # 仍保存基本状态
        init_global_state()
        st.session_state.current_artifact = {
            "artifact_id": artifact_id,
            "artifact_name": artifact_name,
            "dynasty_group": dynasty_group,
            "image": pil_image,
            "image_path": local_rel,
            "ai_result": {"status": "failed", "error": str(exc)[:200]},
            "motif_result": {},
            "feature_result": {},
            "design_result": {},
            "report": {},
            "is_uploaded": True,
        }
        return True


def _compute_design_scores(prediction: dict, metrics: dict) -> dict[str, float]:
    """基于AI结果计算7品类适配评分。"""
    complexity = prediction.get("visual_complexity", 0.5)
    symmetry = prediction.get("symmetry_level", 0.5)
    repetition = metrics.get("repetition_score", 0.5)

    return {
        "丝巾适配度": round(0.6 * repetition + 0.4 * symmetry, 3),
        "文具适配度": round(0.5 * symmetry + 0.3 * repetition + 0.2 * complexity, 3),
        "包装设计适配度": round(0.4 * repetition + 0.4 * symmetry + 0.2 * complexity, 3),
        "数字媒体适配度": round(0.4 * complexity + 0.3 * repetition + 0.3 * symmetry, 3),
        "IP衍生适配度": round(0.5 * complexity + 0.3 * symmetry + 0.2 * repetition, 3),
        "创新潜力": round(0.5 * complexity + 0.5 * metrics.get("color_entropy", 0.5), 3),
        "商业化潜力": round(0.3 * repetition + 0.3 * symmetry + 0.2 * complexity + 0.2 * metrics.get("edge_density", 0.5), 3),
    }


def _build_ai_report(name: str, dynasty: str, prediction: dict, metrics: dict) -> dict[str, str]:
    """生成 AI 分析文本报告。"""
    forms = "、".join(prediction.get("artifact_form", [])[:3]) or "未识别"
    themes = "、".join(prediction.get("subject_themes", [])[:3]) or "未识别"
    motifs = prediction.get("motif_labels", [])
    primary = motifs[0]["label"] if motifs else "未识别"
    colors = "、".join(prediction.get("dominant_colors", [])[:3]) or "未识别"
    reasoning = prediction.get("overall_reasoning", "")

    # 文创建议
    complexity = prediction.get("visual_complexity", 0.5)
    symmetry = prediction.get("symmetry_level", 0.5)
    rep = metrics.get("repetition_score", 0.5)
    hints = []
    if symmetry > 0.6:
        hints.append("对称性强，适合徽章、杯垫、丝巾等对称型产品")
    if complexity > 0.6:
        hints.append("纹样复杂度较高，适合画册、拼图、数字展览等叙事型产品")
    if rep > 0.5:
        hints.append("重复性纹样结构，适合胶带、包装纸等连续型产品")

    return {
        "文物类别": forms,
        "画面题材": themes,
        "主纹样": primary,
        "主色调": colors,
        "朝代": dynasty,
        "艺术风格描述": f"该文物{name}来自{dynasty}时期，主要纹样为{primary}，色调以{colors}为主。{reasoning[:200]}" if reasoning else f"该文物{name}来自{dynasty}时期，主要纹样为{primary}，色调以{colors}为主。",
        "推荐文创方向": "；".join(hints) if hints else "综合各类文创产品均有适配潜力",
        "置信度说明": f"AI识别置信度为{prediction.get('symmetry_level', 0):.0%}，基于Qwen3-VL-Plus视觉模型自动分析。",
    }
