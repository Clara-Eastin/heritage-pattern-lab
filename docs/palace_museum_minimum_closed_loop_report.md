# 故宫博物院数据源调研与最小闭环 — 阶段报告

> 日期：2026-06-28

## 1. 国博全量结果复核

| 指标 | 预期 | 实际 | 状态 |
|------|------|------|------|
| artifacts总数 | 1221 | **1241** (+20故宫) | ✅ |
| NM记录 | 1062 | 1062 | ✅ |
| NM museum_id非空 | 100% | 100% | ✅ |
| NM source_item_id非空 | 100% | 100% | ✅ |
| NM artifact_name非空 | 100% | 100% | ✅ |
| NM image_features | 0 | 0 | ✅ |
| HP种子排除 | 112不入模型 | 已隔离 | ✅ |
| 44项测试 | 全部通过 | **OK** | ✅ |

## 2. 故宫公开数据入口

| 属性 | 值 |
|------|-----|
| 数据源 | 故宫博物院数字文物库 (digicol.dpm.org.cn) |
| API端点 | `POST /cultural/queryList` |
| Content-Type | `application/json;charset=utf-8` |
| 认证要求 | **无** |
| 验证码 | **无** |
| 登录要求 | **无** |
| 总记录数 | **153,474** |
| 总页数 | **4,797** |
| 每页数量 | 32 |
| 末页数量 | 2 |
| 分类数 | 25 |
| 年代数 | 21 |
| 图片CDN | COS (shuziwenwu-1259446244.cos.ap-beijing.myqcloud.com) |
| 图片认证 | **无（直接URL）** |

## 3. 分页和详情结构

- **列表API**: `POST /cultural/queryList` + `{"page": N}` → `{recordcount, pagecount, rows: [{uuid, name, categoryName, culturalRelicNo, dynastyName, hasImage, centerImage, ...}]}`
- **详情页**: `GET /cultural/detail?id=<uuid>`
- **分类**: `/categoryList` → 25个分类 (绘画、书法、陶瓷、铜器、玉石器、织绣...)
- **年代**: `/dynastyList` → 21个年代 (新石器时代→近现代)
- **分页**: 线性page参数，无偏移限制

## 4. 是否存在公开接口

**存在。** `/cultural/queryList` 是公开JSON API，无需认证、登录或签名。所有页面（1-4797）均可访问，图片通过COS直接URL可下载。

## 5. 图片来源和版权说明

- CDN: `https://shuziwenwu-1259446244.cos.ap-beijing.myqcloud.com/relic/{id}/{file}`
- 格式: JPEG（推测）
- 认证: 无
- `hasImage`: 布尔标志
- `centerImage`: 完整COS URL
- 版权: 故宫博物院数字文物库公开数据，课程研究展示使用

## 6. 20条测试采集结果

| 指标 | 值 |
|------|-----|
| API页数 | 1 |
| 列表获取数 | 20 |
| 处理成功 | **20** |
| 处理失败 | **0** |
| 数据库新增 | **20** |
| 重复跳过 | 0 |
| 图片下载成功 | **20** |
| 图片下载失败 | 0 |
| 总耗时 | **34秒** |
| 线程数 | 2 |

## 7. 字段完整率（PM 20条）

| 字段 | 有值 | 完整率 |
|------|------|--------|
| museum_id | 20 | 100% |
| source_item_id | 20 | 100% |
| artifact_name | 20 | 100% |
| collection_number（藏品编号） | **20** | **100%** |
| dynasty_group | 20 | 100% (0待考) |
| artifact_category | 20 | 100% |
| material | 20 | 100% |
| image | **20** | **100%** |

## 8. 图片成功率

| 指标 | 值 |
|------|-----|
| hasImage=1的记录 | 20 |
| 实际下载成功 | 20 |
| 下载失败 | 0 |
| 图片文件数 | 27 (20新+7已有) |
| 总大小 | 7,124 KB (~7 MB) |

## 9. 新增和修改文件

| 文件 | 操作 |
|------|------|
| `config/palace_museum_collections.json` | **新增** (从tmp核验后覆盖) |
| `config/palace_museum_collections.tmp.json` | 新增 (审计依据，保留) |
| `src/crawlers/palace_museum_spider.py` | **新增** (~350行) |
| `scripts/crawl_museum.py` | **修改** (增加palace分发) |
| `database/heritage_patterns.db` | **修改** (+20条PM) |
| `assets/crawled/故宫博物院/` | **新增** (20张jpg) |
| `docs/palace_museum_minimum_closed_loop_report.md` | **新增** (本报告) |

## 10. 全部测试结果

```
Ran 44 tests in 32.272s
OK
```

**44/44全部通过。**

## 11. 是否建议执行故宫全量采集

**否 — 建议分批执行。**

理由：
- 153,474条 / 32条每页 / 0.6s间隔 ≈ **~80小时** (2线程)
- 图片下载量巨大 (估计>100GB)
- 应先完成分类/年代筛选，分批采集代表性样本
- 建议策略：每分类采1-2页 → 验证数据质量 → 再扩大

## 12. 预计全量记录数、耗时和风险

| 指标 | 预估值 |
|------|--------|
| 总记录数 | 153,474 |
| 图片记录 | 估计50-70%（需进一步抽样） |
| 全量耗时 (2线程) | ~80小时 |
| 图片总量 | 估计100-200 GB |
| 风险 | COS流量可能触发限速；长时间运行需断点续爬 |

---

**故宫博物院最小闭环已完成。** 20条测试采集100%成功，图片全部下载，藏品编号100%完整。等待确认后续策略（分批采集/分类筛选/暂停图片下载）。
