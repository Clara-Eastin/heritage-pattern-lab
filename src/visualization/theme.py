"""中国文物主题色板 + Tufte 原则 Plotly 布局。

色板命名源自中国传统器物与书画：
- paper  宣纸白 — 页面底色
- ink    墨色   — 正文
- cinnabar 朱砂 — 重点强调
- qing   黛青   — 青铜/陶瓷沉着色
- bronze 青铜绿 — 生态/青铜器
- gold   金褐   — 暖调装饰
- indigo 靛蓝   — 深度对比
"""

from __future__ import annotations

PALETTE = {
    "paper": "#F4EFE6",
    "paper_soft": "#FFFDF8",
    "rice": "#E7DED0",
    "ink": "#252522",
    "muted": "#6F6A60",
    "line": "#DDD1BF",
    "cinnabar": "#A33A2B",
    "qing": "#304B4A",
    "bronze": "#687B68",
    "gold": "#AE8A55",
    "indigo": "#40536A",
}

# 图表专用色序（7色，足够区分且不刺眼）
CHART_COLORS = [
    PALETTE["cinnabar"],   # 朱砂 — 第一强调
    PALETTE["qing"],       # 黛青 — 沉着对比
    PALETTE["bronze"],     # 青铜绿 — 第三色
    PALETTE["gold"],       # 金褐 — 暖调
    PALETTE["indigo"],     # 靛蓝 — 深色
    "#7B4B3A",             # 赭石 — 稳重
    "#6B4E71",             # 紫檀 — 层次
]

# 纹样类别专属色（语义化）
MOTIF_COLORS = {
    "动物纹": PALETTE["cinnabar"],
    "植物纹": PALETTE["bronze"],
    "几何纹": PALETTE["gold"],
    "人物故事纹": PALETTE["indigo"],
    "文字吉祥纹": "#7B4B3A",
    "山水自然纹": PALETTE["qing"],
    "复合纹样": "#6B4E71",
    "缠枝纹": PALETTE["bronze"],
    "云雷纹": PALETTE["indigo"],
    "龙凤纹": PALETTE["cinnabar"],
    "莲花纹": PALETTE["qing"],
    "海水江崖纹": PALETTE["indigo"],
    "兽面纹": "#7B4B3A",
}


def plotly_layout(title: str = "") -> dict:
    """Tufte 原则 Plotly 布局：最小非数据墨水，直接标注，左对齐标题。"""
    return {
        "title": {
            "text": f"<b>{title}</b>" if title else "",
            "font": {"family": "Microsoft YaHei, SimHei, sans-serif", "size": 15, "color": PALETTE["ink"]},
            "x": 0.01,
            "xanchor": "left",
        },
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": "Microsoft YaHei, SimHei, sans-serif", "size": 11, "color": PALETTE["ink"]},
        "margin": {"l": 50, "r": 24, "t": 48, "b": 36},
        "legend": {
            "orientation": "h",
            "y": -0.22,
            "x": 0.5,
            "xanchor": "center",
            "title": {"text": ""},
            "font": {"size": 10},
            "bgcolor": "rgba(0,0,0,0)",
        },
        "hoverlabel": {"bgcolor": PALETTE["paper_soft"], "font_size": 11, "bordercolor": PALETTE["line"]},
        "coloraxis_colorbar": {"outlinewidth": 0, "thickness": 12},
        # Tufte: 仅保留 Y 轴淡色网格线，去除 X 轴网格和所有轴线边框
        "xaxis": {
            "showgrid": False,
            "zeroline": False,
            "showline": False,
            "ticks": "",
        },
        "yaxis": {
            "showgrid": True,
            "gridcolor": "rgba(37,37,34,0.06)",
            "gridwidth": 0.5,
            "zeroline": False,
            "showline": False,
            "ticks": "",
        },
    }
