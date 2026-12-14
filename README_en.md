# Matchina

English | [中文](README.md)

A Python library for matching Chinese enterprise names in both Chinese and English. Built on a graph data model (entity/name nodes + relationship edges). Supports exact matching, alias matching, and fuzzy search. Works offline with no network required.

## Features

- 🔍 **3-Layer Matching Strategy**: Name lookup → Abbreviation expansion → Fuzzy (FTS5 pre-filter + Levenshtein)
- 🕸️ **Graph Data Model**: ENTITY/NAME nodes + HAS_NAME/SAME_ENTITY edges; one name can point to multiple entities
- 🇨🇳 **Bilingual Support**: Both Chinese and English names, with traditional-to-simplified conversion
- 🔝 **Top-k Candidates**: Duplicate names across markets (e.g. A+H dual listings) return multiple ranked results
- 📦 **Offline Usage**: All data bundled, no network needed
- 🐍 **Python 3.11+**

## Installation

```bash
pip install matchina
```

## Quick Start

```python
from matchina import resolve, search, resolve_batch

# Exact match (short name)
result = resolve("华为")
print(result[0].name_cn)      # 华为技术有限公司
print(result[0].name_en)      # Huawei Technologies Co., Ltd.
print(result[0].confidence)   # 0.95
print(result[0].match_type)   # exact

# Legal full name match
result = resolve("华为技术有限公司")
print(result[0].confidence)   # 1.0 (LEGAL name)

# Alias match
result = resolve("抖音")
print(result[0].name_cn)       # 北京字节跳动科技有限公司
print(result[0].name_type)     # ALIAS

# Multiple entities sharing one name
results = resolve("京东", top_k=5)
for r in results:
    print(r.entity_id, r.name_cn, r.confidence)

# Batch match
names = ["腾讯", "百度", "小米", "比亚迪"]
results = resolve_batch(names)
for name, matches in results.items():
    if matches:
        print(f"{name} → {matches[0].name_cn}")

# Substring search
results = search("科技", limit=5)
for r in results:
    print(f"{r.name_cn} (confidence: {r.confidence:.2f})")
```

## Matching Strategy

| Match Type | Description | Confidence |
|------------|-------------|------------|
| `exact` | Name table hit (normalized equality) | By name type: LEGAL 1.0 / SHORT 0.9-0.95 / ALIAS 0.85 |
| `abbreviation` | Abbreviation expanded then hit | ≤ 0.8 |
| `fuzzy` | FTS5 pre-filter + Levenshtein ranking | ≤ 0.85 (similarity × 0.85) |

When multiple entities share a name, multiple `MatchResult`s are returned, ranked by confidence.

## Data Model

Data is stored as a SQLite property graph (`graph.db`):

- **nodes**: `ENTITY` (enterprise entity), `NAME` (name node: Chinese/English full names, short names, aliases, stock codes)
- **edges**: `HAS_NAME` (entity ↔ name, with canonical flag), `SAME_ENTITY` (same entity across markets)
- **name_fts**: FTS5 trigram index for fuzzy candidate pre-filtering

## Data Coverage

Current version includes:

- **13,167 enterprise entities**, 27,385 name nodes
- **9,287 entities have both Chinese and English names**
  - A-share: 3,195
  - HK: 2,681
  - FDA medical-device registrants: 3,354
  - Notable enterprises: 31, US-listed Chinese companies: 26
- **A-share listed companies**: 5,026
- **HK listed companies**: 2,742
- **FDA medical-device registrants**: 5,342
- **US-listed Chinese companies**: 26 (SEC EDGAR)
- **Notable enterprises**: 31 (manually verified)

> All 9,287 bilingual entities were fully validated: A-share/HK pairs against
> exchange F10 official names, FDA pairs against NMPA/registry/web evidence.
> The entity-to-name mismatch rate is below 0.1%.

## API Reference

### `resolve(name, top_k=5)`

Match enterprise name, returning up to `top_k` candidates ranked by confidence.

**Parameters**:
- `name` (str): Enterprise name (Chinese or English)
- `top_k` (int): Number of results to return, default 5

**Returns**: `List[MatchResult]`

### `search(query, limit=10)`

Substring search (no normalization-equality requirement; good for keyword search).

**Parameters**:
- `query` (str): Search keyword
- `limit` (int): Number of results to return, default 10

**Returns**: `List[MatchResult]`

### `resolve_batch(names, top_k=5)`

Batch match enterprise names.

**Returns**: `Dict[str, List[MatchResult]]`

### `MatchResult`

```python
@dataclass
class MatchResult:
    entity_id: str       # Entity ID
    name_cn: str | None  # Canonical Chinese name
    name_en: str | None  # Canonical English name
    confidence: float    # Confidence score (0.0-1.0)
    aliases: list[str]   # Other names of the entity
    match_type: str      # exact | abbreviation | fuzzy | search
    matched_name: str    # The name that matched
    name_type: str       # LEGAL | SHORT | ALIAS | STOCK_CODE | ...
```

## Development

```bash
# Clone repository
git clone https://github.com/janseling/matchina.git
cd matchina

# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Type check
mypy matchina

# Lint
ruff check matchina
```

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

[MIT License](LICENSE)

---

**Matchina** - Match China, Match Enterprise Names.
