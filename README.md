# 纹脉华章

基于 Python 的中国文物纹样演化与文创设计适配可视化分析。

本项目是一个面向数据可视化课程大作业的 Streamlit 多页面系统，定位为“文物纹样研究与文创设计辅助工作台”。系统围绕文物纹样数据的来源、年代、材质、纹样类型、图像特征和文创转化价值展开分析，包含数据图谱、纹样特征、历史演化、相似检索、文创适配实验室和模型说明等页面。

## 运行方式

```powershell
cd "C:\Users\Lenovo\Desktop\Data Viz\Final Project_Data Visualization\end-of-term\heritage-pattern-lab"
.\.venv\Scripts\python.exe scripts\prepare_demo_data.py
.\.venv\Scripts\streamlit.exe run app.py
```

浏览器访问：

```text
http://127.0.0.1:8501
```

## 项目结构

- `app.py`：Streamlit 首页与项目总览。
- `pages/`：六个子页面，包括数据图谱、特征分析、历史演化、相似检索、文创适配和模型说明。
- `src/data/`：课程演示数据、数据库启动和数据加载逻辑。
- `src/database/`：SQLite 初始化与查询。
- `src/models/`：特征指标、PCA、聚类、分类、相似检索、网络分析和文创适配评分。
- `src/visualization/`：图表组件、主题样式和页面公共组件。
- `assets/`：CSS 样式与纹样装饰素材。
- `tests/`：数据清洗、指标、数据库和网络逻辑的单元测试。

## 当前数据说明

当前版本内置结构完整的课程演示种子数据，用于支撑页面交互、建模流程和可视化展示。数据字段保留了真实接入时需要的追溯结构，包括：

- `museum_name`
- `source_url`
- `crawl_time`
- `copyright_note`
- `dynasty_group`
- `motif_family`
- `material`
- `region`

请注意：当前样本不冒充真实批量爬取结果。后续若接入博物馆公开网页数据，应遵守对应网站的公开信息使用规则，不绕过登录、验证码、付费权限或反爬限制。

## 数据源扩展方向

项目的数据源池按“朝代代表性、地域代表性、馆藏类型代表性”设计，优先考虑：

- 故宫博物院
- 上海博物馆
- 中国国家博物馆
- 陕西历史博物馆
- 秦始皇帝陵博物院
- 湖北省博物馆
- 南京博物院
- 河南博物院

MVP 阶段优先保证页面、指标、数据库和交互链路完整；正式扩展时可逐馆实现爬虫适配器，并对每条数据保存来源链接和版权说明。

## 核心指标

系统实现了多项自定义指标，用于把底层图像特征与文创设计价值连接起来：

- 纹样复杂度指数
- 纹样对称性指数
- 跨朝代延续度指数
- 纹样传播影响力指数
- 文创设计适配指数
- 文创创新潜力指数
- 同质化风险指数

这些指标用于支持页面中的聚类、相似检索、历史演化分析和文创推荐实验。

## 验证命令

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m compileall app.py src pages scripts
```

## 课程展示重点

- 多页面 Streamlit 系统
- SQLite 轻量级数据库读取与查询
- 全局筛选、多图联动和详情钻取
- PCA、KMeans、RandomForest、相似度检索
- Spearman 相关分析、Kruskal 差异检验
- NetworkX 关系网络
- 权重可调的文创适配实验室
- 现代克制的中国博物馆数字展陈风格
