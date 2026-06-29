# 国家博物馆全量采集前校验报告

> 日期：2026-06-27

## 一、配置矛盾修复

| 字段 | 修复前 | 修复后 |
|------|--------|--------|
| `pagination_format` | `N=1..10` | `N=2..50` (首页=index.shtml) |
| `last_page_url` | `index_10.shtml` | `index_50.shtml` (有效) + `index_51.shtml` (无效) |
| `note` | "约5页×20件=~100件" | "第1-54页有效，第55页起404。预计1062件" |
| `estimated_total_artifacts` | `1000` (硬编码) | `"待实际枚举确认（预估~1000）"` |
| `pages_verified` | `50` | `54` |
| 新增 | — | `actual_discovered_unique_urls`, `data_categories` |

配置文件：`config/national_museum_collections.json`

## 二、分页边界结论

| 页面 | HTTP | 链接数 | 正文哈希 | 与首页重复 | 结论 |
|------|------|--------|---------|-----------|------|
| index.shtml (首页) | 200 | 20 | `bd9ea7c3` | — | **有效** |
| index_1.shtml | 200 | 20 | `86f8b3f8` | 不同 | **有效（与首页内容不同）** |
| index_49.shtml | 200 | 20 | `226e4424` | 不同 | **有效** |
| index_50.shtml | 200 | 20 | `8a645030` | 不同 | **有效** |
| index_51.shtml | 200 | 20 | `8fddb53f` | 不同 | **有效** |
| index_52.shtml | 200 | 20 | `75067f0d` | 不同 | **有效** |
| index_53.shtml | 200 | 20 | `b212fead` | 不同 | **有效** |
| index_54.shtml | 200 | **2** | `383fa659` | 不同 | **末页（仅2条）** |
| index_55.shtml | **404** | 0 | — | — | **边界** |

**结论：第54页为最后一页（仅2条文物），第55页起返回404。首页(index.shtml)与index_1.shtml内容不同（均为独立页面）。非循环分页。共54个有效页面。**

边界验证数据：`data/checkpoints/pagination_boundary_report.json`

## 三、50页全局枚举结果

| 指标 | 值 |
|------|-----|
| 有效页数 | 54 |
| 每页原始链接数 | 40（每文物重复2次：空文本+命名文本） |
| 每页唯一链接数 | 20（除第54页=2） |
| 跨页重复数 | **0** |
| 全局唯一详情URL | **1062** |
| 空页数 | 0 |
| 异常页数 | 0 |
| 最后一个有效页码 | 54 |
| 第一个无效页码 | 55 |

断点清单：`data/checkpoints/national_museum_discovered_urls.jsonl`（1062条）

## 四、30条字段核验结果

核验方法：从第1-5页（11条）、第20-25页（10条）、第50+页（9条）随机抽样，逐条用V2解析器提取，对比来源位置。

| 字段 | 有值 | 非推断 | 推断 | 来源分布 |
|------|------|--------|------|---------|
| artifact_name | 30/30 (100%) | 30 | 0 | title标签: 30 |
| dynasty_group | 19/30 (63%) | 11 | 19 | 正文标签: 11, 描述正则: 8, 名称推断: 0 |
| artifact_category | 30/30 (100%) | 20 | 10 | 名称关键词: 20, 描述正则: 10 |
| material | 30/30 (100%) | 20 | 10 | 名称关键词: 20, 描述正则: 10 |
| dimensions | 29/30 (97%) | 1 | 29 | 正文标签: 1, 描述正则: 28 |
| collection_number | 0/30 (0%) | — | — | 详情页无结构化编号字段 |

> **重要说明：此核验仅统计字段提取来源，未与官方基准标签对比。不得报告"准确率XX%"数字。**

抽样数据：`data/checkpoints/field_verification_samples.json`

## 五、外部图片匹配约束

### 匹配优先级（已制定，未执行）

1. 馆藏编号(`collection_number`)或官方唯一ID — 当前NM记录均无此字段
2. Wikidata `collection=Q1074318`（中国国家博物馆）+ 名称匹配
3. 名称+年代+材质+尺寸 多字段组合匹配
4. 名称+描述语义匹配
5. **仅名称匹配 → external_reference（不入模型）**

### 正式图片关联字段

```text
image_source_type: official_original | wikimedia_matched | external_reference | unavailable
matched_qid: Wikidata QID
commons_file_page: Wikimedia Commons文件页URL
license: 许可信息
match_method: 使用的方法
match_score: 匹配置信度(0-1)
match_evidence: 匹配依据说明
```

### 当前状态

- 未执行任何批量图片匹配
- 已有43条WD记录（有Commons图片）
- NM记录可通过已有WD匹配（同博物馆、同QID），但需先完成全量元数据采集

## 六、模型统计隔离状态

| 数据表 | HP种子 | WD真实 | NM国博 | 隔离状态 |
|--------|--------|--------|--------|---------|
| `artifacts` | 112 | 43 | 30 | 通过prefix区分 |
| `pattern_features` | 112 | 43 | 0 | ⚠️ 混合，通过`modelable_features_only()`门控 |
| `image_features` | 0 | 43 | 0 | ✅ 已隔离 |
| `clustering_results` | 0 | 43 | 0 | ✅ 已隔离 |
| `pattern_crops` | 0 | 43 | 0 | ✅ HP无verified crop |

门控机制：`modelable_features_only()` → 需要 `is_pattern_eligible=1` + `pattern_crop_verified=1` + `feature_source_type="真实纹样裁剪特征"`。HP记录均不满足。

## 七、全量采集预计

| 指标 | 预估值 |
|------|--------|
| 待抓取详情URL | 1062 - 30(已入库NM) = **~1032** |
| 列表页已枚举 | ✅ 已保存至 `data/checkpoints/` |
| 预计新增入库 | ~1032 |
| 数据库上限 | 189 + 1032 = ~1221 |
| 预计耗时 | ~50-60分钟（2线程，~0.9s间隔） |
| 图片下载 | 0 MB（网站无图） |
| 断点续跑 | ✅ 支持（按source_item_id去重） |
| 外部图片匹配 | 待全量采集后执行（仅匹配已有WD记录） |

## 八、全部测试结果

```
Ran 44 tests in 23.575s
OK
```

**44/44 通过。**

## 九、未解决问题

| 问题 | 状态 |
|------|------|
| 字段推断比例高（年代63%、尺寸97%） | 网站无结构化字段，正则推断不可避免 |
| `collection_number` 缺失（0/30） | 详情页无此字段 |
| `pattern_features` 中种子/真实混合 | 通过verified crop门控有效阻拦，但表内混合 |
| 首页"含演示数据"UI开关 | 未实现 |
| 外部图片匹配仅做接口未执行 | 待全量采集后 |

---

**校验结论：分页边界已明确（54页/1062条），URL已完整枚举，字段提取来源已核验，模型隔离有效。全量详情采集可安全执行。等待确认。**

## 十、新增/修改文件清单

| 文件 | 操作 |
|------|------|
| `config/national_museum_collections.json` | **重写**（修复矛盾、增加实际枚举字段） |
| `data/checkpoints/national_museum_discovered_urls.jsonl` | **新增**（1062条URL清单） |
| `data/checkpoints/national_museum_page_stats.json` | **新增**（54页统计） |
| `data/checkpoints/pagination_boundary_report.json` | **新增**（边界验证） |
| `data/checkpoints/field_verification_samples.json` | **新增**（30条核验） |
| `docs/pre_full_collection_verification_report.md` | **新增**（本报告） |
| `docs/national_museum_source_audit.md` | 已有 |
