"""文物纹样数据图谱 — 朝代×纹样×器物类型分布。"""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from src.visualization.charts import sunburst_chart
from src.visualization.components import (
    cached_frames, load_css, page_intro, sidebar_filters, standardize_motif_label,
)
from src.visualization.theme import plotly_layout

st.set_page_config(page_title="文物纹样数据图谱", page_icon=":material/table_chart:", layout="wide")
load_css()

frames = cached_frames()
merged = frames["merged"]
merged = merged[~merged["artifact_id"].str.startswith("HP")]
filtered = sidebar_filters(merged, "atlas")
filtered = standardize_motif_label(filtered)
filtered["artifact_category"] = filtered["artifact_category"].fillna("未知类型")

page_intro("文物纹样数据图谱", "通过分组柱状图与旭日图，展示朝代、纹样类别与器物类型的分布结构。")

if filtered.empty:
    st.warning("当前筛选条件下没有数据。", icon=":material/warning:")
    st.stop()

# ── 分组柱状图：朝代×纹样 ──
dm = filtered.groupby(["dynasty_group", "display_motif"]).size().reset_index(name="数量")
if not dm.empty:
    fig = px.bar(
        dm, x="dynasty_group", y="数量", color="display_motif",
        labels={"dynasty_group": "历史阶段", "display_motif": "纹样类别"},
        barmode="group",
    )
    fig.update_layout(**plotly_layout("朝代×纹样类型分组分布"))
    st.plotly_chart(fig, width="stretch")

# ── 旭日图：朝代→器物类型→纹样 ──
sun_data = filtered[["dynasty_group", "artifact_category", "display_motif"]].copy()
sun_data.columns = ["历史阶段", "器物类型", "纹样类别"]
sun_data = sun_data[sun_data["纹样类别"] != "无图像数据"]
if not sun_data.empty:
    st.plotly_chart(sunburst_chart(sun_data, ["历史阶段", "器物类型", "纹样类别"], "朝代→器物→纹样层级结构"), width="stretch")
else:
    st.info("暂无足够的层级数据。", icon=":material/info:")
