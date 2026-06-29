from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.data.seed_data import DYNASTIES
from src.visualization.labels import FEATURE_LABELS, FIELD_LABELS, INDEX_LABELS, label_for
from src.visualization.theme import CHART_COLORS, MOTIF_COLORS, PALETTE, plotly_layout


def bar_count(frame: pd.DataFrame, x: str, title: str):
    data = frame[x].value_counts().reset_index()
    data.columns = [x, "数量"]
    fig = px.bar(
        data,
        x=x,
        y="数量",
        color=x,
        labels=FIELD_LABELS | {"数量": "数量"},
        color_discrete_sequence=list(MOTIF_COLORS.values()),
    )
    fig.update_traces(marker_line_width=0, opacity=0.92)
    fig.update_layout(**plotly_layout(title), showlegend=False)
    return fig


def motif_by_dynasty(frame: pd.DataFrame):
    data = frame.groupby(["dynasty_group", "motif_family"]).size().reset_index(name="数量")
    fig = px.area(
        data,
        x="dynasty_group",
        y="数量",
        color="motif_family",
        labels=FIELD_LABELS | {"数量": "馆藏记录数"},
        color_discrete_map=MOTIF_COLORS,
        category_orders={"dynasty_group": DYNASTIES},
    )
    fig.update_traces(line_width=1.3, opacity=0.78)
    fig.update_layout(**plotly_layout("纹样类型的历史阶段分布"))
    return fig


def dynasty_motif_sankey(frame: pd.DataFrame):
    counts = frame.groupby(["dynasty_group", "motif_family"]).size().reset_index(name="数量")
    dynasties = [d for d in DYNASTIES if d in set(counts["dynasty_group"])]
    motifs = sorted(counts["motif_family"].unique())
    labels = dynasties + motifs
    index = {label: i for i, label in enumerate(labels)}
    fig = go.Figure(
        data=[
            go.Sankey(
                arrangement="snap",
                node={
                    "label": labels,
                    "pad": 14,
                    "thickness": 14,
                    "line": {"color": "rgba(37,37,34,0.24)", "width": 0.5},
                    "color": [PALETTE["gold"]] * len(dynasties)
                    + [MOTIF_COLORS.get(motif, PALETTE["qing"]) for motif in motifs],
                },
                link={
                    "source": [index[row["dynasty_group"]] for _, row in counts.iterrows()],
                    "target": [index[row["motif_family"]] for _, row in counts.iterrows()],
                    "value": counts["数量"].tolist(),
                    "color": "rgba(48,75,74,0.20)",
                },
            )
        ]
    )
    fig.update_layout(**plotly_layout("历史阶段到纹样类型的流向关系"), height=430)
    return fig


def dynasty_color_band(frame: pd.DataFrame):
    rows = []
    for dynasty, group in frame.groupby("dynasty_group"):
        for color_col in ["dominant_color_1", "dominant_color_2", "dominant_color_3"]:
            if color_col in group.columns:
                rows.extend({"历史阶段": dynasty, "色彩": color} for color in group[color_col].dropna().head(12))
    if not rows:
        return go.Figure().update_layout(**plotly_layout("纹样色彩带"))
    band = pd.DataFrame(rows)
    order = [d for d in DYNASTIES if d in band["历史阶段"].unique()]
    fig = go.Figure()
    for y, dynasty in enumerate(order):
        colors = band.loc[band["历史阶段"] == dynasty, "色彩"].tolist()
        for x, color in enumerate(colors):
            fig.add_shape(type="rect", x0=x, x1=x + 0.92, y0=y - 0.36, y1=y + 0.36, line={"width": 0}, fillcolor=color)
    fig.update_xaxes(visible=False, range=[-0.2, 12.2])
    fig.update_yaxes(tickvals=list(range(len(order))), ticktext=order, title="历史阶段")
    fig.update_layout(**plotly_layout("主色提取形成的历史阶段色彩带"), height=360)
    return fig


def feature_radar(row: pd.Series):
    metric_columns = {
        "复杂度": "complexity_score",
        "对称性": "symmetry_score",
        "边缘密度": "edge_density",
        "色彩熵": "color_entropy",
        "纹理对比": "texture_contrast",
        "重复性": "repetition_score",
        "纹理丰富度": "texture_richness",
    }
    metrics = {}
    for label, column in metric_columns.items():
        value = row.get(column)
        if pd.notna(value):
            metrics[label] = max(0.0, min(1.0, float(value)))
    if not metrics:
        return go.Figure().update_layout(**plotly_layout("暂无可计算的真实图像特征"))
    first_value = next(iter(metrics.values()))
    first_key = next(iter(metrics.keys()))
    fig = go.Figure()
    fig.add_trace(
        go.Scatterpolar(
            r=list(metrics.values()) + [first_value],
            theta=list(metrics.keys()) + [first_key],
            fill="toself",
            line_color=PALETTE["cinnabar"],
            fillcolor="rgba(163,58,43,0.20)",
            name="视觉特征",
        )
    )
    fig.update_layout(
        polar={"radialaxis": {"visible": True, "range": [0, 1], "gridcolor": "rgba(37,37,34,0.12)"}},
        showlegend=False,
        **plotly_layout("纹样视觉特征雷达图"),
    )
    return fig


def heatmap(matrix: pd.DataFrame, title: str):
    display = matrix.rename(index=FIELD_LABELS | FEATURE_LABELS, columns=FIELD_LABELS | FEATURE_LABELS)
    fig = px.imshow(display, text_auto=".2f", color_continuous_scale=["#F4EFE6", "#AE8A55", "#304B4A"])
    fig.update_layout(**plotly_layout(title))
    return fig


def index_distribution(frame: pd.DataFrame):
    index_cols = [column for column in INDEX_LABELS if column in frame.columns]
    long = frame[["artifact_id", "motif_family"] + index_cols].melt(["artifact_id", "motif_family"], var_name="指标", value_name="数值")
    long["指标"] = long["指标"].map(INDEX_LABELS)
    fig = px.box(
        long,
        x="指标",
        y="数值",
        color="motif_family",
        labels={"指标": "指标", "数值": "归一化得分", "motif_family": "纹样类型"},
        color_discrete_map=MOTIF_COLORS,
        points="outliers",
    )
    fig.update_layout(**plotly_layout("自定义指标分布对比"))
    return fig


def network_figure(nodes: pd.DataFrame, edges: pd.DataFrame, title: str, selected_node: str | None = None):
    if nodes.empty:
        fig = go.Figure()
        fig.update_layout(**plotly_layout(title), height=460)
        return fig

    selected_neighbors: set[str] = set()
    if selected_node:
        selected_neighbors = set(
            edges.loc[(edges["source"] == selected_node) | (edges["target"] == selected_node), ["source", "target"]]
            .to_numpy()
            .ravel()
            .tolist()
        )
        selected_neighbors.add(selected_node)

    fig = go.Figure()

    # 边：未选中时全部淡化，选中后仅高亮关联边
    for _, edge in edges.iterrows():
        has_selection = selected_node is not None
        is_active = not has_selection or (edge["source"] in selected_neighbors and edge["target"] in selected_neighbors)
        # 未选中时所有边都很淡；选中后关联边高亮，其余隐藏
        edge_opacity = 0.06 if not has_selection else (0.55 if is_active else 0.0)
        edge_width = max(0.5, edge["weight"] * 2.5) if is_active else max(0.3, edge["weight"] * 0.5)
        if not has_selection:
            edge_width = 0.3
        fig.add_trace(
            go.Scatter(
                x=[edge["x0"], edge["x1"]],
                y=[edge["y0"], edge["y1"]],
                mode="lines",
                line={"width": edge_width, "color": f"rgba(48,75,74,{edge_opacity})"},
                hoverinfo="skip",
                showlegend=False,
            )
        )

    color_map = {
        "dynasty": PALETTE["gold"],
        "motif": PALETTE["cinnabar"],
        "artifact": PALETTE["qing"],
        "product": PALETTE["bronze"],
    }
    node_type = nodes.get("node_type", pd.Series(["artifact"] * len(nodes), index=nodes.index))
    node_active = nodes["node"].apply(lambda node: not selected_node or node in selected_neighbors)
    hover_columns = [c for c in ["museum_name", "dynasty_group", "motif_family"] if c in nodes.columns]
    customdata = nodes[hover_columns] if hover_columns else None
    hovertemplate = "%{text}"
    if hover_columns:
        hovertemplate += "<br>" + "<br>".join(f"{label_for(c)}：%{{customdata[{i}]}}" for i, c in enumerate(hover_columns))
    hovertemplate += "<extra></extra>"

    # 节点：未选中时全部一致；选中后非关联节点大幅淡化
    node_opacity = [0.92 if not selected_node else (0.96 if a else 0.12) for a in node_active]
    node_size = [24 if n == selected_node else 16 if a else 6 for n, a in zip(nodes["node"], node_active)]
    node_text_size = [14 if n == selected_node else 12 if a else 8 for n, a in zip(nodes["node"], node_active)]

    fig.add_trace(
        go.Scatter(
            x=nodes["x"],
            y=nodes["y"],
            mode="markers+text",
            text=nodes.get("label", nodes["node"]),
            textposition="top center",
            textfont={"size": node_text_size},
            marker={
                "size": node_size,
                "color": [color_map.get(t, PALETTE["qing"]) for t in node_type],
                "opacity": node_opacity,
                "line": {"width": [3 if n == selected_node else 1 for n in nodes["node"]], "color": "#F4EFE6"},
            },
            customdata=customdata,
            hovertemplate=hovertemplate,
            showlegend=False,
        )
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.update_layout(**plotly_layout(title), height=500, dragmode="pan", hovermode="closest", uirevision="network")
    return fig


# ══════════════════════════════════════════════════════
# 新增图表（重构用）
# ══════════════════════════════════════════════════════

def polar_bar(frame: pd.DataFrame, column: str, title: str):
    """极坐标柱状图 — 展示朝代分布结构。"""
    counts = frame[column].value_counts().reset_index()
    counts.columns = [column, "数量"]
    fig = go.Figure(go.Barpolar(
        r=counts["数量"], theta=counts[column],
        marker=dict(color=counts["数量"], colorscale=[[0, CHART_COLORS[3]], [0.5, CHART_COLORS[1]], [1.0, CHART_COLORS[0]]],
                     showscale=False),
        hovertemplate="%{theta}: %{r}件<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(title), polar=dict(radialaxis=dict(showticklabels=False)))
    return fig


def motif_treemap(frame: pd.DataFrame, title: str):
    """Treemap — 纹样类别层级结构。"""
    if "display_motif" not in frame.columns and "ai_primary_motif" in frame.columns:
        frame = frame.copy()
        frame["display_motif"] = frame["ai_primary_motif"].fillna("其他/未识别")
    col = "display_motif" if "display_motif" in frame.columns else "ai_primary_motif"
    counts = frame[col].value_counts().reset_index()
    counts.columns = ["纹样", "数量"]
    fig = px.treemap(counts, path=["纹样"], values="数量",
                     color="数量", color_continuous_scale=[[0, CHART_COLORS[3]], [0.5, CHART_COLORS[1]], [1.0, CHART_COLORS[0]]])
    fig.update_layout(**plotly_layout(title))
    return fig


def confidence_box(frame: pd.DataFrame, title: str):
    """箱线图 — AI识别置信度分布。"""
    conf_col = next((c for c in ["ai_final_confidence", "ai_qwen_confidence", "confidence"] if c in frame.columns), None)
    if conf_col is None:
        fig = go.Figure()
        fig.update_layout(**plotly_layout(title))
        return fig
    fig = px.box(frame, y=conf_col, color_discrete_sequence=[CHART_COLORS[0]])
    fig.update_layout(**plotly_layout(title))
    fig.update_yaxes(range=[0, 1.05], title="置信度")
    return fig


def violin_plot(frame: pd.DataFrame, columns: list[str], title: str):
    """小提琴图 — 特征分布。"""
    work = frame[columns].melt(var_name="特征", value_name="值")
    work["特征"] = work["特征"].map(FEATURE_LABELS).fillna(work["特征"])
    fig = px.violin(work, x="特征", y="值", box=True, color="特征",
                    color_discrete_sequence=CHART_COLORS)
    fig.update_layout(**plotly_layout(title), showlegend=False)
    return fig


def waterfall_chart(frame: pd.DataFrame, title: str):
    """瀑布图 — 跨朝代纹样数量变化。"""
    if "dynasty_group" not in frame.columns:
        fig = go.Figure()
        fig.update_layout(**plotly_layout(title))
        return fig
    counts = frame["dynasty_group"].value_counts().reset_index()
    counts.columns = ["朝代", "数量"]
    dynasty_order = ["先秦", "秦汉", "魏晋南北朝", "隋唐五代", "宋辽金", "元", "明", "清"]
    counts["朝代"] = pd.Categorical(counts["朝代"], categories=dynasty_order, ordered=True)
    counts = counts.sort_values("朝代")
    fig = go.Figure(go.Waterfall(
        x=counts["朝代"], y=counts["数量"],
        connector=dict(line=dict(color=PALETTE["muted"], width=1)),
        decreasing=dict(marker=dict(color=CHART_COLORS[1])),
        increasing=dict(marker=dict(color=CHART_COLORS[0])),
    ))
    fig.update_layout(**plotly_layout(title))
    return fig


def radar_chart(scores: pd.DataFrame, title: str):
    """雷达图 — 多维文创适配评分（7品类）。"""
    categories = scores["product_category"].tolist()
    values = scores["score"].tolist()
    fig = go.Figure(go.Scatterpolar(
        r=values + [values[0]], theta=categories + [categories[0]],
        fill="toself", marker=dict(color=PALETTE["qing"]),
        line=dict(color=PALETTE["cinnabar"], width=2),
        hovertemplate="%{theta}: %{r:.2f}<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(title), polar=dict(radialaxis=dict(range=[0, 1], showticklabels=False)))
    return fig


def unified_radar_chart(radar_result: dict, title: str = "统一模型空间雷达图"):
    """5维统一雷达图 — 含均值基线、维度数值标签、hover原始值+标准化值。

    radar_result 来自 src.models.radar_scoring.compute_radar_scores()。
    """
    from src.models.radar_scoring import RADAR_DIMENSIONS, DIMENSION_LABELS

    raw = radar_result["raw_values"]
    baseline = radar_result["baseline"]
    dims = [DIMENSION_LABELS[d] for d in RADAR_DIMENSIONS]
    values = [raw[d] for d in RADAR_DIMENSIONS]
    base_vals = [baseline.get(d, 0.5) for d in RADAR_DIMENSIONS]

    fig = go.Figure()

    # 均值基线（灰色虚线）
    fig.add_trace(go.Scatterpolar(
        r=base_vals + [base_vals[0]],
        theta=dims + [dims[0]],
        mode="lines",
        line=dict(color="rgba(111,106,96,0.6)", width=1.5, dash="dash"),
        name="数据集均值",
        hovertemplate="均值 %{theta}：%{r:.3f}<extra></extra>",
    ))

    # 当前文物（实心填充）
    fig.add_trace(go.Scatterpolar(
        r=values + [values[0]],
        theta=dims + [dims[0]],
        fill="toself",
        fillcolor="rgba(48,75,74,0.18)",
        line=dict(color=PALETTE["cinnabar"], width=2.5),
        marker=dict(size=7, color=PALETTE["cinnabar"]),
        name="当前文物",
        hovertemplate="%{theta}：%{r:.3f}<extra></extra>",
        text=[f"{v:.2f}" for v in values] + [f"{values[0]:.2f}"],
        textposition="top center",
        textfont=dict(size=10, color=PALETTE["ink"]),
    ))

    fig.update_layout(
        **plotly_layout(title),
        polar=dict(
            radialaxis=dict(range=[0, 1], showticklabels=False, gridcolor="rgba(37,37,34,0.12)"),
            angularaxis=dict(gridcolor="rgba(37,37,34,0.12)"),
        ),
        showlegend=True,
    )
    return fig


def sunburst_chart(frame: pd.DataFrame, path: list[str], title: str):
    """旭日图 — 层级结构展示。"""
    work = frame[path].dropna().copy()
    if work.empty:
        fig = go.Figure()
        fig.update_layout(**plotly_layout(title))
        return fig
    fig = px.sunburst(work, path=path, color_discrete_sequence=CHART_COLORS)
    fig.update_layout(**plotly_layout(title))
    return fig


def scatter_bubble(frame: pd.DataFrame, x: str, y: str, size_col: str, color_col: str, title: str):
    """气泡散点图 — 推荐空间分布。"""
    fig = px.scatter(frame, x=x, y=y, size=size_col, color=color_col,
                     hover_name=frame.get("artifact_name", None),
                     color_discrete_map=MOTIF_COLORS if color_col else None)
    fig.update_layout(**plotly_layout(title))
    return fig


# ══════════════════════════════════════════════════════
# Matplotlib 静态图（论文报告用）
# ══════════════════════════════════════════════════════

def static_feature_importance(feature_names: list[str], importances: list[float], title: str) -> "plt.Figure":
    """Matplotlib 横向柱状图 — 特征重要性（静态，论文用）。"""
    import matplotlib.pyplot as plt
    import matplotlib
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    fig, ax = plt.subplots(figsize=(6, 4))
    idx = sorted(range(len(importances)), key=lambda i: importances[i])
    names_zh = [FEATURE_LABELS.get(n, n) for n in feature_names]
    ax.barh([names_zh[i] for i in idx], [importances[i] for i in idx],
            color=["#687B68", "#304B4A", "#AE8A55", "#A33A2B", "#40536A"][:len(idx)])
    ax.set_title(title, fontsize=11)
    ax.set_xlabel("重要性", fontsize=9)
    fig.tight_layout()
    return fig


def static_missing_heatmap(frame: pd.DataFrame, title: str) -> "plt.Figure":
    """Matplotlib 缺失值热图（静态，论文用）。"""
    import matplotlib.pyplot as plt
    import numpy as np
    import matplotlib
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    cols = [c for c in ["artifact_name", "dynasty_group", "artifact_category", "material",
             "ai_primary_motif", "ai_final_confidence"] if c in frame.columns]
    missing = frame[cols].isnull().astype(int)
    fig, ax = plt.subplots(figsize=(8, 3))
    im = ax.imshow(missing.T.head(20) if len(missing) > 20 else missing.T,
                   aspect="auto", cmap="RdYlGn_r", vmin=0, vmax=1)
    ax.set_title(title, fontsize=11)
    fig.colorbar(im, ax=ax, label="缺失(1)/完整(0)")
    fig.tight_layout()
    return fig


def static_histogram(frame: pd.DataFrame, column: str, title: str, bins: int = 20) -> "plt.Figure":
    """Matplotlib 直方图（静态，论文用）。"""
    import matplotlib.pyplot as plt
    import matplotlib
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    data = frame[column].dropna()
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.hist(data, bins=bins, color=PALETTE["qing"], edgecolor="white", alpha=0.85)
    ax.set_title(title, fontsize=11)
    ax.set_xlabel(FEATURE_LABELS.get(column, column), fontsize=9)
    ax.set_ylabel("频次", fontsize=9)
    fig.tight_layout()
    return fig
