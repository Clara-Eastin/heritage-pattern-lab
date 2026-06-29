"""历史演化分析 — 朝代趋势、纹样流向与跨朝代变化。"""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from src.models.indices import compute_custom_indices
from src.models.networks import build_dynasty_motif_network, network_to_frames
from src.visualization.charts import dynasty_motif_sankey, network_figure, waterfall_chart
from src.visualization.components import cached_frames, load_css, page_intro, sidebar_filters
from src.visualization.labels import FIELD_LABELS
from src.visualization.theme import MOTIF_COLORS, plotly_layout

st.set_page_config(page_title="历史演化分析", page_icon=":material/timeline:", layout="wide")
load_css()

frames = cached_frames()
merged = frames["merged"].merge(compute_custom_indices(frames["merged"]), on="artifact_id", how="left")
filtered = sidebar_filters(merged, "history")

page_intro("历史演化分析", "通过趋势线、桑基流向、瀑布变化和关系网络，观察纹样在历史中的演变规律。")

if filtered.empty:
    st.warning("当前筛选条件下没有数据。", icon=":material/warning:")
    st.stop()

# ── 折线图：跨朝代延续度趋势 ──
st.markdown("### 朝代趋势")
trend = filtered.groupby("dynasty_group", as_index=False)["cross_dynasty_continuity_index"].mean()
if not trend.empty:
    fig = px.line(trend, x="dynasty_group", y="cross_dynasty_continuity_index",
                  markers=True, labels=FIELD_LABELS, color_discrete_sequence=[MOTIF_COLORS.get("动物纹", "#304B4A")])
    fig.update_layout(**plotly_layout("跨朝代延续度变化趋势"))
    st.plotly_chart(fig, width="stretch")

# ── 桑基图 + 瀑布图 ──
col1, col2 = st.columns([1, 1])
with col1:
    st.plotly_chart(dynasty_motif_sankey(filtered), width="stretch")
with col2:
    st.plotly_chart(waterfall_chart(filtered, "跨朝代纹样数量变化（瀑布图）"), width="stretch")

# ── 网络图 ──
st.markdown("### 朝代与纹样关系网络")
graph = build_dynasty_motif_network(filtered)
nodes, edges = network_to_frames(graph)

if "history_network_selected" not in st.session_state:
    st.session_state.history_network_selected = None

col_sel, col_clr = st.columns([3, 1])
with col_sel:
    opts = ["（点击选择高亮节点）"] + sorted(nodes["node"].tolist())
    sel = st.selectbox("高亮节点", opts, key="history_network_selector", label_visibility="collapsed")
with col_clr:
    if st.button("清除高亮", key="history_clear"):
        st.session_state.history_network_selected = None
        st.rerun()

if sel and sel != opts[0]:
    st.session_state.history_network_selected = sel

sn = st.session_state.history_network_selected
fig_net = network_figure(nodes, edges, "朝代与纹样关系网络", selected_node=sn)
if sn:
    st.caption(f"已高亮：{sn} 及其直接关联节点")
else:
    st.caption("选择节点以高亮其关联关系")
st.plotly_chart(fig_net, width="stretch")
