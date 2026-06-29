"""纹脉华章 — 上传驱动首页。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.models.global_artifact_state import (
    get_artifact_image, get_current_artifact, has_uploaded_artifact, init_global_state,
)
from src.visualization.charts import confidence_box, motif_treemap, polar_bar
from src.visualization.components import (
    _global_filter_state, cached_frames, load_css, metric_card, page_intro, sidebar_filters,
)

st.set_page_config(page_title="纹脉华章", page_icon=":material/museum:", layout="wide")
load_css()
init_global_state()

frames = cached_frames()
merged = frames["merged"]
filtered = sidebar_filters(merged, "home")

ca = get_current_artifact()
filter_state = _global_filter_state()
sd, sm = filter_state["dynasties"], filter_state["motifs"]
dyn_str = "、".join(sd) if sd else "无"
motif_str = "、".join(sm) if sm else "无"

# ── 当前文物展示（上传后优先） ──
if has_uploaded_artifact():
    st.success(f"当前分析文物：{ca['artifact_name']}（{ca['dynasty_group']}）")
    img = get_artifact_image()
    if img:
        col_img, col_info = st.columns([0.35, 0.65])
        with col_img:
            st.image(img, use_container_width=True)
        with col_info:
            ai = ca.get("ai_result", {})
            st.markdown(f"**器物造型**：{'、'.join(ai.get('artifact_form', [])) or '未识别'}")
            st.markdown(f"**画面题材**：{'、'.join(ai.get('subject_themes', [])) or '未识别'}")
            mr = ca.get("motif_result", {})
            st.markdown(f"**主纹样**：{mr.get('primary_motif', '未识别')}")
            labels = mr.get("labels", {})
            if labels:
                label_text = " · ".join(f"{k} ({v:.0%})" for k, v in list(labels.items())[:5])
                st.markdown(f"**纹样标签**：{label_text}")
    st.divider()

page_intro(
    "中国文物纹样演化与文创设计适配可视化分析",
    "上传文物图片 → AI全流程分析 → 全局数据联动。按朝代与纹样类别探索文物纹样。",
)

st.markdown(
    f"""<div class="filter-status-bar">
      <div class="filter-block"><div class="filter-block-label">当前朝代</div><div class="filter-block-values">{dyn_str}</div></div>
      <div class="filter-block"><div class="filter-block-label">当前纹样</div><div class="filter-block-values">{motif_str}</div></div>
    </div>""",
    unsafe_allow_html=True,
)

# 指标
ai_links = frames.get("ai_motif_links", pd.DataFrame())
n_dynasty = merged["dynasty_group"].fillna("未知").replace("待考", "未知").nunique()
n_motif = ai_links["motif_label"].nunique() if not ai_links.empty and "motif_label" in ai_links.columns else 0
c1, c2, c3 = st.columns(3)
c1.metric("朝代覆盖", str(n_dynasty))
c2.metric("AI纹样类别", str(n_motif))
c3.metric("有图文物", str(len(merged[merged["image_path_x"].fillna("").str.strip() != ""])))

# 图表
chart_data = merged[merged["artifact_id"].astype(str).isin(set(filtered["artifact_id"].dropna().astype(str)))].copy()
chart_data["dynasty_group"] = chart_data["dynasty_group"].fillna("未知").replace("待考", "未知")
has_sel = bool(sd or sm)

if has_sel and len(chart_data) >= 2:
    l, r = st.columns([1, 1])
    with l:
        st.plotly_chart(polar_bar(chart_data, "dynasty_group", "朝代分布"), width="stretch")
    with r:
        chart_data["display_motif"] = chart_data.get("ai_primary_motif", pd.Series("")).fillna("其他/未识别")
        st.plotly_chart(motif_treemap(chart_data, "纹样类别结构"), width="stretch")
    st.plotly_chart(confidence_box(chart_data, "AI识别置信度分布（按筛选条件）"), width="stretch")
elif has_sel:
    st.info("当前筛选样本不足，请扩大范围。", icon=":material/info:")
else:
    st.info("请从左侧选择朝代或纹样，或上传文物图片开始分析。", icon=":material/info:")
