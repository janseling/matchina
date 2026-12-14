"""
数据模型定义（图结构）

- Entity: 企业实体（ENTITY 节点），不再直接持有名称字段，
  名称通过 names 属性携带（来自 HAS_NAME 边）。
- EntityName: 名称信息（NAME 节点 + HAS_NAME 边属性）。
- MatchResult: 匹配结果，携带命中的原始名称与名称类型。
"""

from dataclasses import dataclass, field


@dataclass
class EntityName:
    """实体的一条名称（NAME 节点）"""

    name: str
    lang: str = "und"                # zh | en | und
    name_type: str = "SHORT"         # LEGAL | SHORT | ALIAS | FORMER | STOCK_CODE | TYPO
    confidence: float = 1.0
    is_canonical: bool = False       # 是否为实体的规范名称
    properties: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "lang": self.lang,
            "name_type": self.name_type,
            "confidence": self.confidence,
            "is_canonical": self.is_canonical,
        }


@dataclass
class Entity:
    """企业实体（ENTITY 节点）"""

    id: str                          # ENTITY 节点 ID，如 A600000 / ENT-AC74CF
    source: str | None = None        # ashare | hk_stock | us_stock | manual
    status: str | None = None
    properties: dict = field(default_factory=dict)  # website/industry/stock_code 等
    names: list[EntityName] = field(default_factory=list)

    # --- 便捷访问：规范中英文名 ---
    @property
    def canonical_name_cn(self) -> str | None:
        for n in self.names:
            if n.lang == "zh" and n.is_canonical:
                return n.name
        for n in self.names:
            if n.lang == "zh":
                return n.name
        return None

    @property
    def canonical_name_en(self) -> str | None:
        for n in self.names:
            if n.lang == "en" and n.is_canonical:
                return n.name
        for n in self.names:
            if n.lang == "en":
                return n.name
        return None

    # --- 兼容旧字段名（已废弃，保留到 0.4）---
    @property
    def name_cn(self) -> str | None:
        return self.canonical_name_cn

    @property
    def name_en(self) -> str | None:
        return self.canonical_name_en

    @property
    def aliases(self) -> list[str]:
        """全部非规范名称的字符串列表"""
        return [n.name for n in self.names if not n.is_canonical]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name_cn": self.canonical_name_cn,
            "name_en": self.canonical_name_en,
            "source": self.source,
            "status": self.status,
            "properties": self.properties,
            "names": [n.to_dict() for n in self.names],
        }


# 匹配类型 → 置信度权重（name_type 基础上加成）
MATCH_TYPE_WEIGHTS = {
    "exact": 1.0,          # 原始名精确命中
    "normalized": 0.98,    # 规范化后命中
    "suffix_removed": 0.85,  # 去后缀后命中
    "abbreviation": 0.80,  # 缩写展开命中
    "fuzzy": None,         # 使用实际相似度分数
}


@dataclass
class MatchResult:
    """匹配结果"""

    entity_id: str
    name_cn: str | None                # 实体规范中文名
    name_en: str | None                # 实体规范英文名
    confidence: float                  # 0.0 - 1.0
    aliases: list[str] = field(default_factory=list)   # 实体的其他名称
    match_type: str = "unknown"        # exact | normalized | suffix_removed | abbreviation | fuzzy | search
    matched_name: str | None = None    # 命中的原始名称
    name_type: str | None = None       # 命中的名称类型（LEGAL/SHORT/ALIAS/...）

    def to_dict(self) -> dict:
        return {
            "entity_id": self.entity_id,
            "name_cn": self.name_cn,
            "name_en": self.name_en,
            "confidence": self.confidence,
            "aliases": self.aliases,
            "match_type": self.match_type,
            "matched_name": self.matched_name,
            "name_type": self.name_type,
        }

    def __repr__(self) -> str:
        return (
            f"MatchResult({self.name_cn}, conf={self.confidence:.2f}, "
            f"type={self.match_type})"
        )
