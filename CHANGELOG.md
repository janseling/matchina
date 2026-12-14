# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.0] - 2026-12-13

### Changed
- 数据库更新至 **13,167 家企业实体 / 27,385 个名称节点**
- **9,287 家实体同时具备中英文名**：A 股 3,195、港股 2,681、FDA 3,354、知名企业 31、中概股 26
- 发布数据库剔除网页抓取证据与内部匹配过程字段（`web_*`、`name_zh_lookup`、`name_zh_correction` 等）

### Added
- 中英文双语实体全量校验：A/港股按交易所 F10 官方名称逐条比对，FDA 按 NMPA/工商/网页证据核验
- 清理 FDA 错挂中文名与截断/脏名称，实体↔名称错配率降至 0.1% 以下

### Fixed
- 修正 FDA 实体中英文名称串挂（如 Siken 3D / 立信三维、Embecta / Intradin、亿一生物 / Evereen 等）

## [0.3.0] - 2026-11-20

### Added
- 图结构数据模型：`nodes`（ENTITY/NAME 两类节点）+ `edges`（HAS_NAME/SAME_ENTITY 关系）+ FTS5 trigram 模糊索引
- `top_k` 真正生效：返回按置信度降序的多个候选
- 同名多实体支持：A+H 双重上市企业（如浦发银行）返回多个实体结果
- `MatchResult` 新增 `matched_name`、`name_type` 字段
- `Entity.names` 携带实体全部名称（修复旧版 `aliases` 恒为空的问题）

### Changed
- 匹配策略重构为三层：名称表查找 → 缩写展开 → 模糊匹配（FTS5 预筛 + Levenshtein 精排）
- 置信度由名称类型（LEGAL/SHORT/ALIAS/FORMER/STOCK_CODE/TYPO）加权计算，不再硬编码
- 数据文件从 `entities.db` 改名 `graph.db`
- `search()` 返回真实相似度分数，不再固定 0.6
- 规范化逻辑（繁简转换、去后缀）与数据写入端统一口径

### Removed
- 旧扁平表 `entities` 及 `ExactStrategy`/`AliasStrategy` 分层（功能并入 `NameLookupStrategy`）

## [0.2.4] - 2026-04-09

### Added
- 港股数据完善：2742 条港股数据补全简称 (100% 中文简称, 98% 英文简称)
- 数据库同步：matchina-engine → matchina 数据同步流程

### Changed
- 版本从 0.2.3 升级到 0.2.4

## [0.2.3] - 2026-03-21

### Changed
- 删除 GitHub Actions CI 配置
- 清理测试文件中的内部架构代码
- 简化测试文件结构

## [0.2.2] - 2026-03-21

### Fixed
- 恢复完整 README 文档结构 (特性/安装/API/示例)
- 修复文档链接 (xxx → janseling)
- 移除内部架构信息
- 清理敏感代码 (爬虫/清洗脚本)

### Changed
- 版本从 0.2.1 升级到 0.2.2

## [0.2.1] - 2026-03-21

### Fixed
- 修复文档链接 (xxx → janseling)
- 移除内部架构信息
- 清理敏感代码 (爬虫/清洗脚本)

### Changed
- 版本从 0.2.0 升级到 0.2.1

## [0.2.0] - 2026-03-21

### Added
- 7825 家企业实体数据库
- 模糊匹配算法 (Jaro-Winkler + 拼音)
- 股票代码搜索
- 繁简转换支持
- PyPI 发布 (pip install matchina)

### Changed
- 版本从 0.1.x 升级到 0.2.0
