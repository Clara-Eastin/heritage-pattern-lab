# P0数据口径修复 + 动态选馆 + Streamlit冒烟测试报告

> 日期：2026-06-28

## 修改文件

| 文件 | 操作 |
|------|------|
| `src/data/source_classifier.py` | **新增** — 统一来源分类+有效博物馆查询 |
| `app.py` | **修改** — 加入session_state选馆、排除HP、分层展示 |
| `src/visualization/components.py` | **修改** — sidebar_filters只显示有真实图片的博物馆 |

## 数据口径

| 层级 | 数量 | 页面显示 |
|------|------|---------|
| 原始记录总数 | 1,260 | 折叠区 |
| HP种子 | 112 | 排除于正式统计 |
| 官方元数据(PM+NM) | 1,101 | 正式统计 |
| 官方有图 | 59 | 展示 |
| 核心(图+evidence) | 27 | 核心模型 |
| 官方有图待分析 | 32 | 可浏览 |
| Wikidata | 43 | 待核验, 默认不进入 |
| 有效博物馆 | 2 (故宫/国博) | 动态显示 |

## 测试结果

- compileall: ✅ OK
- 44 tests: ✅ OK
- Streamlit启动: ✅ 成功 (localhost:8501)

## 已知限制

- 其余5个页面尚未完全接入source_classifier
- image_features仅43条WD，PM/NM图片无客观特征
- Wikidata 43条未做来源核验
- 无Qwen API批量分析
