"""用户上传图片 → Qwen API 纹样识别 → 写入数据库。

在纹样特征分析页和文创适配实验室中复用。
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


def run_upload_and_analyze() -> dict[str, Any] | None:
    """上传图片 → 命名+选朝代 → Qwen分析 → 入库 → 返回AI报告。

    在 st.form 中使用，避免重复触发。
    """
    from src.ai.qwen_vl_client import QwenVLClient
    from src.ai.motif_classifier import (
        build_prompt, normalize_prediction, parse_qwen_json_response,
        save_prediction, ensure_ai_tables,
    )
    from src.models.fusion_classifier import upsert_image_features, run_feature_clustering, fuse_existing_predictions

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    with st.form("upload_artifact_form"):
        uploaded_file = st.file_uploader("选择文物图片", type=["png", "jpg", "jpeg", "webp"])
        col_n, col_d = st.columns([2, 1])
        with col_n:
            artifact_name = st.text_input("文物名称", placeholder="请输入文物名称")
        with col_d:
            dynasty_group = st.selectbox("朝代", ["先秦", "秦汉", "魏晋南北朝", "隋唐五代", "宋辽金", "元", "明", "清", "未知"])
        submitted = st.form_submit_button("上传并分析", type="primary")

    if not submitted or uploaded_file is None or not artifact_name.strip():
        if submitted:
            st.warning("请填写文物名称并选择图片。")
        return None

    # 保存图片
    file_bytes = uploaded_file.getvalue()
    file_hash = hashlib.sha256(file_bytes).hexdigest()[:16]
    artifact_id = f"UP{file_hash}"
    local_rel = f"assets/crawled/用户上传/{artifact_id}.jpg"
    local_abs = ROOT / local_rel
    local_abs.write_bytes(file_bytes)

    # 写入 artifacts 表
    ensure_ai_tables(DB_PATH)
    conn = sqlite3.connect(str(DB_PATH))
    now = _now()

    # 检查是否已存在
    ex = conn.execute("SELECT 1 FROM artifacts WHERE artifact_id = ?", (artifact_id,)).fetchone()
    if ex:
        conn.execute("UPDATE artifacts SET artifact_name=?, dynasty_group=?, image_path=?, crawl_time=? WHERE artifact_id=?",
                     (artifact_name, dynasty_group, local_rel, now, artifact_id))
    else:
        conn.execute(
            """INSERT INTO artifacts (artifact_id, museum_name, artifact_name, dynasty_group, dynasty_raw,
               image_path, image_url, crawl_time, record_source, data_quality_score, region, museum_focus,
               artifact_category, material, copyright_note)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (artifact_id, "用户上传", artifact_name, dynasty_group, dynasty_group,
             local_rel, "", now, "user_upload", 0.75, "用户上传", "用户上传图片",
             "综合器物", "综合", "用户上传，课程研究展示使用"),
        )

    # 创建 artifact_images 记录
    img_id = f"IMG_{artifact_id}"
    conn.execute(
        "INSERT OR IGNORE INTO artifact_images (image_id, artifact_id, image_path, source_url, copyright_note) VALUES (?,?,?,?,?)",
        (img_id, artifact_id, local_rel, "", "用户上传"),
    )
    conn.commit()

    # 调用 Qwen API
    try:
        client = QwenVLClient.from_env()
        metadata = {"artifact_name": artifact_name, "dynasty_group": dynasty_group,
                    "material": "综合", "artifact_category": "综合器物", "description": "用户上传图片"}
        prompt = build_prompt(metadata)
        result = client.classify_image(local_abs, prompt)
        raw = parse_qwen_json_response(result.content)
        prediction = normalize_prediction(raw, metadata=metadata)
        save_prediction(DB_PATH, artifact_id=artifact_id, image_id=img_id,
                        prediction=prediction, raw_response=result.content,
                        status="success", usage=result.usage, elapsed_seconds=result.elapsed_seconds)
        upsert_image_features(DB_PATH, artifact_id=artifact_id, image_id=img_id, image_path=local_abs)
        run_feature_clustering(DB_PATH)
        fuse_existing_predictions(DB_PATH)

        conn.close()
        # 清除 Streamlit 缓存
        st.cache_data.clear()

        return {
            "artifact_id": artifact_id,
            "artifact_name": artifact_name,
            "dynasty_group": dynasty_group,
            "image_path": local_rel,
            "prediction": prediction,
            "status": "success",
            "tokens": result.usage.get("total_tokens", 0),
            "elapsed": result.elapsed_seconds,
        }
    except Exception as exc:
        conn.close()
        return {
            "artifact_id": artifact_id,
            "artifact_name": artifact_name,
            "dynasty_group": dynasty_group,
            "image_path": local_rel,
            "status": "failed",
            "error": str(exc)[:200],
        }


def display_ai_report(report: dict[str, Any]) -> None:
    """展示 AI 分析报告。"""
    if report is None:
        return

    if report["status"] == "failed":
        st.error(f"AI 分析失败：{report.get('error', '未知错误')}")
        st.warning("图片已保存，可稍后通过批量脚本重新分析。")
        return

    st.success(f"✅ 数据库已更新 — {report['artifact_name']} ({report['dynasty_group']})")
    st.caption(f"Token 消耗：{report.get('tokens', '?')} · 耗时：{report.get('elapsed', 0):.1f}s")

    pred = report["prediction"]
    with st.container(border=True):
        st.markdown("#### AI 纹样分析报告")
        st.markdown(f"**器物造型**：{'、'.join(pred.get('artifact_form', [])) or '未识别'}")
        st.markdown(f"**画面题材**：{'、'.join(pred.get('subject_themes', [])) or '未识别'}")

        st.markdown("**纹样标签**：")
        for item in pred.get("motif_labels", []):
            conf = item["confidence"]
            color = "#304B4A" if conf >= 0.8 else "#AE8A55" if conf >= 0.6 else "#A33A2B"
            st.markdown(
                f'<span style="color:{color};font-weight:600">{item["label"]}</span> '
                f'（置信度 {conf:.0%}）<br/><small>{item.get("visual_evidence","")}</small>',
                unsafe_allow_html=True,
            )

        st.markdown(f"**主色调**：{'、'.join(pred.get('dominant_colors', [])) or '未识别'}")
        st.markdown(f"**对称性**：{pred.get('symmetry_level', 0):.0%} · "
                    f"**复杂度**：{pred.get('visual_complexity', 0):.0%} · "
                    f"**纹理丰富度**：{pred.get('texture_richness', 0):.0%}")
