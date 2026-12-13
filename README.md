# Matchina

[English](README_en.md) | 中文

中国企业中英文名称对齐匹配库。基于图结构数据模型（实体/名称节点 + 关系边），支持精确匹配、别名匹配、模糊搜索，离线使用，无需网络。

## 特性

- 🔍 **三层匹配策略**：名称表查找 → 缩写展开 → 模糊匹配（FTS5 预筛 + Levenshtein 精排）
- 🕸️ **图结构数据**：ENTITY/NAME 节点 + HAS_NAME/SAME_ENTITY 边，一个名称可指向多个实体
- 🇨🇳 **中英文支持**：同时支持中文和英文名称，繁简转换
- 🔝 **top-k 候选**：同名多实体（如 A+H 双重上市）返回按置信度排序的多个结果
- 📦 **离线使用**：所有数据打包在库内，无需网络
- 🐍 **Python 3.11+**

## 安装

```bash
pip install matchina
```

## 快速开始

```python
from matchina import resolve, search, resolve_batch

# 精确匹配（简称）
result = resolve("华为")
print(result[0].name_cn)      # 华为技术有限公司
print(result[0].name_en)      # Huawei Technologies Co., Ltd.
print(result[0].confidence)   # 0.95
print(result[0].match_type)   # exact

# 全称匹配
result = resolve("华为技术有限公司")
print(result[0].confidence)   # 1.0 (LEGAL 全称)

# 别名匹配
result = resolve("抖音")
print(result[0].name_cn)       # 北京字节跳动科技有限公司
print(result[0].name_type)     # ALIAS

# 同名多实体（跨市场重名）
results = resolve("京东", top_k=5)
for r in results:
    print(r.entity_id, r.name_cn, r.confidence)

# 批量匹配
names = ["腾讯", "百度", "小米", "比亚迪"]
results = resolve_batch(names)
for name, matches in results.items():
    if matches:
        print(f"{name} → {matches[0].name_cn}")

# 子串搜索
results = search("科技", limit=5)
for r in results:
    print(f"{r.name_cn} (置信度：{r.confidence:.2f})")
```

## 匹配策略

| 匹配类型 | 说明 | 置信度 |
|----------|------|--------|
| `exact` | 名称表命中（规范化等值） | 按名称类型：LEGAL 1.0 / SHORT 0.9-0.95 / ALIAS 0.85 |
| `abbreviation` | 缩写展开后命中 | ≤ 0.8 |
| `fuzzy` | FTS5 预筛 + Levenshtein 精排 | ≤ 0.85（实际相似度 × 0.85） |

同名多实体时返回多个 `MatchResult`，按置信度降序。

## 数据模型

数据存储为 SQLite 图结构（`graph.db`）：

- **nodes**：`ENTITY`（企业实体）、`NAME`（名称节点：中英文全称/简称/别名/股票代码）
- **edges**：`HAS_NAME`（实体↔名称，含 canonical 标记）、`SAME_ENTITY`（跨市场同一实体）
- **name_fts**：FTS5 trigram 索引，用于模糊候选预筛

## 数据覆盖

当前版本包含：

- **13,167 家企业实体**，27,385 个名称节点
- **其中 9,287 家同时具备中英文名**
  - A 股 3,195 家
  - 港股 2,681 家
  - FDA 医疗器械注册企业 3,354 家
  - 知名企业 31 家、中概股 26 家
- **A 股上市公司**: 5,026 家
- **港股上市公司**: 2,742 家
- **FDA 医疗器械注册企业**: 5,342 家
- **中概股**: 26 家（SEC EDGAR 数据）
- **知名企业**: 31 家（手动验证）

> 9,287 家双语实体已做全量校验：A/港股用交易所 F10 官方中英文名逐条比对，
> FDA 用 NMPA/工商/网页证据核验。实体↔名称错配率低于 0.1%。

## API 文档

### `resolve(name, top_k=5)`

匹配企业名称，返回按置信度降序的 top_k 个候选。

**参数**:
- `name` (str): 企业名称（中文或英文）
- `top_k` (int): 返回结果数量，默认 5

**返回**: `List[MatchResult]`

### `search(query, limit=10)`

子串搜索企业名称（不要求规范化等值，适合关键词检索）。

**参数**:
- `query` (str): 搜索关键词
- `limit` (int): 返回结果数量，默认 10

**返回**: `List[MatchResult]`

### `resolve_batch(names, top_k=5)`

批量匹配企业名称。

**返回**: `Dict[str, List[MatchResult]]`

### `MatchResult`

```python
@dataclass
class MatchResult:
    entity_id: str       # 实体 ID
    name_cn: str | None  # 规范中文名
    name_en: str | None  # 规范英文名
    confidence: float    # 置信度 (0.0-1.0)
    aliases: list[str]   # 实体的其他名称
    match_type: str      # exact | abbreviation | fuzzy | search
    matched_name: str    # 命中的原始名称
    name_type: str       # LEGAL | SHORT | ALIAS | STOCK_CODE | ...
```

## 开发

```bash
# 克隆仓库
git clone https://github.com/janseling/matchina.git
cd matchina

# 安装开发依赖
pip install -e ".[dev]"

# 运行测试
pytest

# 类型检查
mypy matchina

# 代码检查
ruff check matchina
```

## 贡献

欢迎贡献代码、报告问题或提出建议！

1. Fork 本仓库
2. 创建功能分支 (`git checkout -b feature/amazing-feature`)
3. 提交更改 (`git commit -m 'Add amazing feature'`)
4. 推送到分支 (`git push origin feature/amazing-feature`)
5. 创建 Pull Request

## 许可证

[MIT License](LICENSE)

---

**Matchina** - Match China, Match Enterprise Names.
