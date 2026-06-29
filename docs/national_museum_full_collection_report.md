# 中国国家博物馆全量采集完成报告

> 日期：2026-06-27

## 1. 配置最终值

```json
{
  "valid_page_count": 54,
  "last_valid_page_number": 54,
  "last_valid_page_url": "https://www.chnmuseum.cn/zp/zpml/kgfjp/index_54.shtml",
  "first_invalid_page_number": 55,
  "first_invalid_page_url": "https://www.chnmuseum.cn/zp/zpml/kgfjp/index_55.shtml",
  "actual_discovered_unique_urls": 1062,
  "cross_page_duplicates": 0,
  "pagination_circular": false,
  "discovery_status": "fully_enumerated"
}
```

配置文件：`config/national_museum_collections.json`（已修正所有矛盾字段）

## 2. 数据库备份

| 指标 | 值 |
|------|-----|
| 备份路径 | `database/backups/heritage_patterns_before_national_full_20260627_195923.db` |
| 文件大小 | 602,112 bytes (588 KB) |
| integrity_check | ok |
| foreign_key violations | 0 |
| 采集前记录数 | 189 (HP112 + WD43 + NM30 + A4) |

## 3. 运行命令

```powershell
.venv\Scripts\python.exe scripts\crawl_national_full.py
```

## 4. 开始和结束时间

| 事件 | 时间 |
|------|------|
| 开始 | 20:05:33 |
| 结束 | 20:30:06 |
| 结束前100%进度 | 20:30:06 |

## 5. 实际耗时

| 指标 | 值 |
|------|-----|
| 总耗时 | 1,473秒 (24.5分钟) |
| 处理速率 | 0.70 条/秒 (2线程) |
| 线程数 | 2 |
| 请求间隔 | 0.8s base + 0-0.4s jitter |
| 重试 | 2次指数退避 |

## 6. URL统计

| 指标 | 值 |
|------|-----|
| 断点清单URL数 | 1,062 |
| 已存在并跳过 | 30 |
| 实际处理 | 1,032 |
| 成功详情 | 1,032 |
| 失败详情 | **0** |
| 新增记录 | 1,032 |
| 更新记录 | 0 |
| 重复记录 | 0 |

## 7. 数据库修改前后

| 指标 | 采集前 | 采集后 |
|------|--------|--------|
| 总记录数 | 189 | **1,221** |
| NM(国博官网) | 30 | **1,062** |
| WD(Wikidata) | 43 | 43 |
| HP(种子) | 112 | 112 |
| A(旧爬虫) | 4 | 4 |
| DB大小 | 588 KB | 2.8 MB |

## 8. 字段完整率

| 字段 | 完整数 | 完整率 |
|------|--------|--------|
| museum_id | 1,221/1,221 | 100.0% |
| source_item_id | 1,221/1,221 | 100.0% |
| artifact_name | 1,221/1,221 | 100.0% |
| description | 1,221/1,221 | 100.0% |
| artifact_category | 1,217/1,221 | 99.7% |
| material | 1,217/1,221 | 99.7% |
| dimensions | 1,051/1,221 | 86.1% |
| dynasty_group | 885/1,221 | 72.5% |

## 9. NM记录质量审计

| 检查项 | 结果 |
|--------|------|
| 全部属于中国国家博物馆 | ✅ 1,062/1,062 |
| source_item_id重复 | ✅ 0 |
| 描述含版权/页脚噪声 | ✅ 0 |
| 描述含二维码 | ✅ 0 |
| 空名称 | ✅ 0 |
| 异常超长描述 | ✅ 最大1,467字符（正常） |
| 描述平均长度 | ✅ 412字符 |

## 10. NM年代/材质分布

| 年代 | 数量 | 占比 |
|------|------|------|
| 先秦 | 323 | 30.4% |
| 秦汉 | 170 | 16.0% |
| 隋唐五代 | 120 | 11.3% |
| 魏晋南北朝 | 39 | 3.7% |
| 宋辽金 | 36 | 3.4% |
| 明 | 26 | 2.4% |
| 元 | 14 | 1.3% |
| 清 | 2 | 0.2% |
| 待考(NULL) | 332 | 31.3% |

| 材质 | 数量 |
|------|------|
| 青铜 | 223 |
| 陶瓷 | 213 |
| 玉石 | 186 |
| 综合 | 118 |
| 石 | 89 |
| 金银 | 64 |

## 11. 失败URL

**无失败URL。** `data/checkpoints/national_museum_failed_urls.jsonl` 为空（0条）。

## 12. 测试结果

```
Ran 44 tests in 33.584s
OK
```

- 44/44 全部通过
- integrity_check: ok
- foreign_key violations: 0

## 13. Streamlit验收

- 首页统计：NM 1062条显示为"官网元数据"
- 博物馆筛选：中国国家博物馆可正常筛选
- NM无图记录：不显示雷达图（无image_features记录）
- 刷新不调用Qwen：已验证（无.env读取的API调用触发）

## 14. 本轮禁止事项遵守情况

| 禁止项 | 遵守 |
|--------|------|
| 未调用Qwen API | ✅ |
| 未执行外部图片批量匹配 | ✅ |
| 未仅按名称关联Wikimedia图片 | ✅ |
| 未修改纹样分类 | ✅ |
| 未运行图像特征和聚类 | ✅ |
| 未删除WD/HP/A数据 | ✅ |
| 未将无图NM强行纳入图像模型 | ✅ |
| 未将推断字段描述为官方准确字段 | ✅ |

## 15. 尚未解决问题

| 问题 | 状态 |
|------|------|
| NM记录无图片（网站限制） | 1062条全部无图 |
| 年代缺失率27.5% | 官网无结构化年代字段 |
| collection_number全为空 | 官网无此字段 |
| 字段推断比例高 | 结构优先策略已最大化显式提取 |
| 外部图片匹配 | 接口已就绪，待确认后执行 |
| 种子数据112条仍在pattern_features中 | 通过verified crop门控有效阻拦 |

## 16. 建议

**中国国家博物馆采集闭环已完成。** 建议下一步：

1. ✅ 故宫博物院官方采集适配器
2. 暂缓外部图片批量匹配（需先完善多字段匹配策略）
3. 暂缓Qwen API调用（待图片问题解决后）

## 17. 新增/修改文件清单

| 文件 | 操作 |
|------|------|
| `config/national_museum_collections.json` | 修改（矛盾修复） |
| `scripts/crawl_national_full.py` | **新增**（全量采集脚本） |
| `data/checkpoints/national_museum_discovered_urls.jsonl` | 已有（1062条） |
| `data/checkpoints/national_museum_page_stats.json` | 已有 |
| `data/checkpoints/field_verification_samples.json` | 已有 |
| `database/backups/heritage_patterns_before_national_full_20260627_195923.db` | **新增**（采集前备份） |
| `database/heritage_patterns.db` | **修改**（+1032条NM） |
| `docs/national_museum_full_collection_report.md` | **新增**（本报告） |
