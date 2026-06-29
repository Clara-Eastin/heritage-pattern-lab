"""纹样特征分析 — 搜索文物 + 上传图片 + Feature Radar + AI报告。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.models.global_artifact_state import (
    get_artifact_image, get_current_artifact, has_uploaded_artifact,
    init_global_state, run_full_upload_pipeline,
)
from src.models.indices import compute_custom_indices
from src.models.motif_recommend import get_recommendable_pool, recommend_similar_artifacts
from src.visualization.charts import heatmap, violin_plot
from src.visualization.components import (
    ai_result_panel,
    cached_frames,
    load_css,
    page_intro,
    sidebar_filters,
    uploaded_ai_interpretation_panel,
)
from src.visualization.theme import PALETTE, plotly_layout

st.set_page_config(page_title="纹样特征分析", page_icon=":material/query_stats:", layout="wide")
load_css()
init_global_state()

frames = cached_frames()
merged = frames["merged"]
base = merged.merge(compute_custom_indices(merged), on="artifact_id", how="left")
filtered = sidebar_filters(base, "feature")

page_intro("纹样特征分析", "搜索数据库文物 或 上传新图片进行AI全流程分析。")

# ── 上传新文物（折叠区） ──
with st.expander("上传新文物图片进行AI全流程分析", expanded=False):
    uploaded = run_full_upload_pipeline()
    if uploaded:
        st.rerun()

# ── 上传优先展示 ──
ca = get_current_artifact()

if has_uploaded_artifact():
    st.success(
        f"当前分析文物（上传）："
        f"{ca['artifact_name']}（{ca['dynasty_group']}）"
    )

    left, right = st.columns([0.6, 1.4])

    with left:
        img = get_artifact_image()

        if img:
            st.image(img, use_container_width=True)

    with right:
        fr = ca.get("feature_result", {})

        dims = [
            "纹样复杂度",
            "对称性",
            "纹样密度",
            "色彩丰富度",
            "结构规律性",
        ]

        vals = [
            fr.get("complexity_score", 0.5),
            fr.get("symmetry_score", 0.5),
            fr.get("pattern_density", 0.5),
            fr.get("color_entropy", 0.5),
            fr.get("texture_richness", 0.5),
        ]

        fig_fr = go.Figure(
            go.Scatterpolar(
                r=vals + [vals[0]],
                theta=dims + [dims[0]],
                fill="toself",
                fillcolor="rgba(48,75,74,0.18)",
                line=dict(
                    color=PALETTE["cinnabar"],
                    width=2.5,
                ),
                marker=dict(
                    size=6,
                    color=PALETTE["cinnabar"],
                ),
                hovertemplate=(
                    "%{theta}：%{r:.3f}<extra></extra>"
                ),
            )
        )

        fig_fr.update_layout(
            **plotly_layout(
                "纹样视觉特征（Feature Radar）"
            ),
            polar=dict(
                radialaxis=dict(
                    range=[0, 1],
                    showticklabels=False,
                )
            ),
            showlegend=False,
        )

        st.plotly_chart(
            fig_fr,
            width="stretch",
        )

    uploaded_ai_interpretation_panel(
        ca,
        title="AI 纹样识别与视觉解读",
        mode="feature",
    )

    st.divider()

# ── 数据库搜索与选择 ──
st.markdown("### 搜索数据库文物")
search_kw = st.text_input("文物名称关键词", key="feature_search", placeholder="例如：鼎、瓷、龙纹…", label_visibility="collapsed").strip()

case_pool = filtered[~filtered["artifact_id"].astype(str).str.startswith("HP")].copy()
if search_kw:
    name_mask = case_pool["artifact_name"].fillna("").astype(str).str.contains(search_kw, case=False, na=False)
    id_mask = case_pool["artifact_id"].astype(str).str.contains(search_kw, case=False, na=False)
    motif_mask = pd.Series(False, index=case_pool.index)
    if "ai_primary_motif" in case_pool.columns:
        motif_mask = case_pool["ai_primary_motif"].fillna("").astype(str).str.contains(search_kw, case=False, na=False)
    case_pool = case_pool[name_mask | id_mask | motif_mask].copy()
st.caption(f"匹配 {len(case_pool)} 件文物")

if case_pool.empty:
    st.stop()

max_show = min(20, len(case_pool))
match_list = case_pool.head(max_show)
choices: dict[str, str] = {}
for _, r in match_list.iterrows():
    aid = str(r["artifact_id"])
    name = str(r.get("artifact_name", "?"))[:40]
    dynasty = str(r.get("dynasty_group", "?"))
    motif = str(r.get("ai_primary_motif", ""))
    motif_info = f" | {motif}" if motif and motif not in ("nan", "") else ""
    choices[aid] = f"{name}  ·  {dynasty}{motif_info}"

ck = "feature_selected_artifact"
if ck not in st.session_state:
    st.session_state[ck] = list(choices.keys())[0] if choices else ""
if st.session_state[ck] not in choices:
    st.session_state[ck] = list(choices.keys())[0]
selected_id = st.radio("匹配结果", options=list(choices.keys()),
                       format_func=lambda a: choices.get(a, a), key=ck, label_visibility="collapsed")

sel = case_pool[case_pool["artifact_id"].astype(str) == str(selected_id)]
if sel.empty:
    st.stop()
row = sel.iloc[0]

# ── 数据库文物详情 ──
left, right = st.columns([0.6, 1.4])
with left:
    st.markdown(f'<div class="artifact-title">{row.get("artifact_name", "未命名文物")}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="artifact-meta"><span>{row.get("dynasty_group","?")}</span><span>{row.get("material","")}</span></div>', unsafe_allow_html=True)
    img_path = row.get("image_path") or row.get("image_path_x") or row.get("local_image_path") or ""
    img_shown = False
    if img_path:
        from pathlib import Path
        p = Path(img_path)
        if not p.is_absolute():
            p = Path.cwd() / p
        if p.exists():
            from PIL import Image
            st.image(Image.open(p), use_container_width=True)
            img_shown = True
    if not img_shown:
        st.markdown('<div class="note-box">暂无对应文物图片</div>', unsafe_allow_html=True)

with right:
    ai_result_panel(frames, str(selected_id), str(row.get("image_id", "")) if row.get("image_id") else None)

    # ── 数据库文物的 Feature Radar ──
    st.markdown("#### 纹样视觉特征雷达图")
    feats = frames.get("image_features", pd.DataFrame())
    feat_row = feats[feats["artifact_id"].astype(str) == str(selected_id)] if not feats.empty else pd.DataFrame()
    if not feat_row.empty:
        r = feat_row.iloc[0]
        fdims = ["纹样复杂度", "对称性", "纹样密度", "色彩丰富度", "结构规律性"]
        fvals = [
            float(r.get("complexity_score", 0.5)), float(r.get("symmetry_score", 0.5)),
            float(r.get("pattern_density", 0.5)), float(r.get("color_entropy", 0.5)),
            float(r.get("texture_richness", 0.5)),
        ]
    else:
        # 从 row 中现场估算
        fdims = ["纹样复杂度", "对称性", "纹样密度", "色彩丰富度", "结构规律性"]
        fvals = [
            float(row.get("complexity_score", 0.5) or 0.5),
            float(row.get("symmetry_score", 0.5) or 0.5),
            float(row.get("pattern_density", 0.5) or 0.5),
            float(row.get("color_entropy", 0.5) or 0.5),
            float(row.get("texture_richness", 0.5) or float(row.get("texture_contrast", 0.5) or 0.5)),
        ]
    fig_db_radar = go.Figure(go.Scatterpolar(
        r=fvals + [fvals[0]], theta=fdims + [fdims[0]],
        fill="toself", fillcolor="rgba(48,75,74,0.18)",
        line=dict(color=PALETTE["qing"], width=2.5),
        marker=dict(size=6, color=PALETTE["qing"]),
        hovertemplate="%{theta}：%{r:.3f}<extra></extra>",
    ))
    fig_db_radar.update_layout(**plotly_layout("纹样视觉特征（Feature Radar）"),
                               polar=dict(radialaxis=dict(range=[0, 1], showticklabels=False)), showlegend=False)
    st.plotly_chart(fig_db_radar, width="stretch")

# ── 数据集特征分布 ──
st.markdown("### 特征分布与相关性")
feats = frames.get("image_features", pd.DataFrame())
if not feats.empty:
    num_cols = [c for c in feats.columns if c not in ("artifact_id", "image_id") and feats[c].dtype in ("float64", "int64")][:5]
    if num_cols and len(feats) >= 3:
        col_a, col_b = st.columns([1, 1])
        with col_a:
            st.plotly_chart(violin_plot(feats, num_cols, "视觉特征分布（小提琴图）"), width="stretch")
        with col_b:
            corr = feats[num_cols].corr(method="spearman")
            st.plotly_chart(heatmap(corr, "特征 Spearman 相关"), width="stretch")

# ── 相似文物推荐 ──
st.markdown("### 相似文物推荐")
pool = get_recommendable_pool(frames)
if not pool.empty:
    recs = recommend_similar_artifacts(row, pool, top_k=6)
    if not recs.empty:
        cols = st.columns(3)
        for i, (_, item) in enumerate(recs.iterrows()):
            with cols[i % 3]:
                st.markdown(f'<div class="artifact-title">{item.get("artifact_name","?")}</div>', unsafe_allow_html=True)
                st.caption(f'{item.get("dynasty_group","?")} · 匹配度 {item.get("similarity",0):.0%}')
                imp = item.get("image_path") or ""
                if imp:
                    from pathlib import Path
                    pp = Path(imp)
                    if not pp.is_absolute():
                        pp = Path.cwd() / pp
                    if pp.exists():
                        st.image(str(pp), use_container_width=True)
