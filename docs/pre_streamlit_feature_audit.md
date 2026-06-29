# 验收前功能审查报告

> 日期：2026-06-28

## 一、编译与测试

| 检查项 | 结果 |
|--------|------|
| compileall app.py pages src | ✅ 无错误 |
| unittest discover (44 tests) | ✅ 44/44 OK |
| app.py 导入 | ✅ OK |
| 6个页面导入 | ✅ 全部OK |
| 11个核心模块导入 | ✅ 全部OK |

## 二、数据口径审查

| 数据层级 | 数量 | 说明 |
|----------|------|------|
| artifacts总数 | 1,260 | HP112 + WD43 + PM39 + NM1062 + A4 |
| 有本地图片 | 102 | NM20 + PM39 + WD43 |
| 有evidence | 31 | PM19 + NM8 |
| **核心(图+evidence)** | **27** | 仅PM+NM |
| image_features | 43 | 仅WD（无可用于PM/NM） |
| ai_motif_predictions | 20 | Qwen缓存 |
| artifact_motif_links | 36 | 融合结果 |

### ⚠️ 数据口径问题

| 问题 | 详情 |
|------|------|
| **112条HP种子混入merged** | `cached_frames()`加载全部数据含种子 |
| **43条WD无来源核验** | 标记为Wikidata但未区分verified/unverified |
| **NM有图记录仅20条** | 其余1042条NM缺图 |
| **PM 20条缺evidence** | 39张图中仅19有文字纹样证据 |
| **image_features仅覆盖WD** | PM/NM图片均未计算客观特征 |

## 三、页面审查矩阵

| 页面 | 状态 | 真实数据 | 主要问题 |
|------|------|---------|---------|
| app.py(首页) | 完整 | 读取SQLite | 显示112种子在总记录中；15家博物馆均展示 |
| 01_文物纹样数据图谱 | 完整 | 读取SQLite | sample取前6条；无NM/PM来源区分 |
| 02_纹样特征分析 | 完整 | 读取SQLite | 雷达图仅用image_features(WD)；NM/PM无特征 |
| 03_历史演化分析 | 完整 | 读取SQLite | 使用全部数据含HP种子；统计口径未区分 |
| 04_相似纹样检索 | 完整 | 读取SQLite | 依赖modelable_features_only(需verified crop) |
| 05_文创适配实验室 | 完整 | 读取SQLite | 权重滑块可用；依赖indices(含种子记录) |
| 06_模型与数据说明 | 完整 | 读取SQLite | 显示generated_placeholder标记 |

## 四、优秀功能保留清单

| 功能 | 文件 | 状态 | 建议 |
|------|------|------|------|
| `cached_frames()` | components.py | ✅ 可用 | 保留，需增加source_type过滤 |
| `sidebar_filters()` | components.py | ✅ 可用 | 保留，需限制为有效博物馆 |
| `metric_card()` | components.py | ✅ 可用 | 保留 |
| `artifact_card()` | components.py | ✅ 可用 | 保留，需显示真实图片 |
| `page_intro()` | components.py | ✅ 可用 | 保留 |
| `ai_result_panel()` | components.py | ✅ 可用 | 保留，需接入Qwen API |
| `compute_custom_indices()` | indices.py | ✅ 可用 | 保留，需排除HP种子 |
| `score_adaptation()` | adaptation.py | ✅ 可用 | 保留 |
| `feature_radar()` | charts.py | ✅ 可用 | 保留，需接入image_features |
| `motif_by_dynasty()` | charts.py | ✅ 可用 | 保留 |
| `network_figure()` | charts.py | ✅ 可用 | 保留 |
| `find_similar_patterns()` | similarity.py | ✅ 可用 | 保留，需真实特征 |
| `extract_motifs_from_text()` | motif_text_extractor.py | ✅ 可用 | 保留 |
| `infer_area_ratio()` | motif_area_ratio.py | ✅ 可用 | 保留 |
| `compute_mvdi()` | motif_dominance.py | ✅ 可用 | 保留 |
| 全局CSS | assets/styles.css | ✅ 可用 | 保留 |

## 五、待修复问题（分级）

### P0 — 阻止查看

| 问题 | 详情 |
|------|------|
| 首页统计含112条HP种子 | `cached_frames()`无source_type过滤，种子计入总数 |
| 15家博物馆全部显示 | 仅故宫和国博有真实数据，其余13家仅种子/Wikidata |
| sidebar_filters展示所有博物馆 | 应只显示有真实数据的博物馆 |

### P1 — 影响功能

| 问题 | 详情 |
|------|------|
| image_features仅43条WD | PM/NM 59张图片均无客观特征；雷达图不可用 |
| 无动态选馆 | 无session_state管理；不支持单选/多选博物馆 |
| 国博20图已入库但页面未接入 | 新NM图片未在artifact_card中正确显示 |
| 证据表31条但模型未使用 | MAR/MVDI未在页面图表中展示 |
| 文创适配依赖indices(含种子) | 种子记录的随机指标影响适配评分 |

### P2 — 展示质量

- 首页"已配置博物馆"显示15家但仅2家有真实数据
- 代表性馆藏sample取前6条含种子
- Wikidata图片无来源说明

## 六、结论

✅ **当前项目可以先运行 Streamlit 查看现有页面，但存在P0数据口径问题。**

启动命令：
```
cd "C:\Users\Lenovo\Desktop\Data Viz\Final Project_Data Visualization\end-of-term\heritage-pattern-lab"
.venv\Scripts\python.exe -m streamlit run app.py
```
浏览器访问：`http://127.0.0.1:8501`

### 下一轮最小修改（P0修复，预计30min）
1. 首页统计排除HP种子；只显示有真实数据的博物馆
2. sidebar_filters只列出故宫+国博
3. 区分official_museum / wikidata / seed 来源
4. 空数据保护（选馆后0记录不报错）
