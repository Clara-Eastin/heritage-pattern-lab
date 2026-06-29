# 纹样文本分析数据库迁移报告

> 日期：2026-06-28

## 迁移前后状态

| 指标 | 迁移前 | 第一次迁移 | 第二次(幂等) |
|------|--------|----------|------------|
| 表数量 | 17 | 18 | 18 |
| artifacts | 1,241 | 1,241 | 1,241 |
| artifact_images | 63 | 63 | 63 |
| artifact_motif_links | 36 | 36 | 36 |
| motif_annotations | 155 | 155 | 155 |
| artifact_motif_evidence | — | **0** | **0** |
| integrity_check | ok | ok | ok |
| foreign_key violations | 0 | 0 | 0 |

## 备份

| 备份 | 路径 | 大小 |
|------|------|------|
| 第一次 | `database/backups/heritage_patterns_before_motif_text_20260628_050320.db` | 2,868 KB |
| 第二次(幂等) | `database/backups/heritage_patterns_before_motif_text_20260628_051007.db` | 2,868 KB |

## SHA-256

| 阶段 | SHA-256 |
|------|---------|
| 迁移前 | `622dd033b7167d2b26f7f80e466aa35f`... |
| 迁移后 | `9f5aae9f3e7cbc25478e2faca535ac91dbda926708b85b1339214708fb33b4f8` |

## 新表 artifact_motif_evidence

- 字段数：30
- 初始记录数：0
- 人工索引：7
- 自动UNIQUE索引：1 (evidence_hash)
- CHECK约束：14

### 关键字段

| 字段 | 说明 |
|------|------|
| fine_motif_label | 文本精细纹样标签（MAR/MVDI使用） |
| canonical_motif_label | 标准标签（与Qwen视觉融合） |
| clause_text | 证据所在局部子句 |
| clause_start / clause_end | 子句在原文中的位置 |
| evidence_hash | JSON规范序列化SHA-256（UNIQUE） |

## 测试结果

```
Ran 44 tests in 28.517s
OK
```

44/44全部通过。

## 设计说明

1. **未建立FOREIGN KEY** — 这是兼容现有数据库结构（artifacts和artifact_images均无PK/UNIQUE约束）的临时措施
2. **应用层参照验证** — 新表写入前必须通过应用函数验证artifact_id和image_id的参照完整性
3. **本次仅完成数据结构迁移** — artifact_motif_evidence表为空，尚未写入任何纹样证据
4. **尚未调用Qwen API**
5. **尚未扩大故宫采集**
6. **尚未写入国博20条文本证据**
