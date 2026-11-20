"""
企业实体匹配器（图结构）

整合三层匹配策略，合并所有候选并按置信度降序返回 top_k。
"""

from ..data.storage import DataStorage
from ..models.entity import MatchResult
from .strategies import FuzzyStrategy, NameLookupStrategy, RuleStrategy


class EntityMatcher:
    """
    企业实体匹配器

    三层匹配策略（候选合并，非短路）：
    1. NameLookupStrategy: 名称表查找（置信度按 name_type 加权）
    2. RuleStrategy: 缩写展开
    3. FuzzyStrategy: FTS5 预筛 + Levenshtein 精排

    Example:
        >>> matcher = EntityMatcher()
        >>> results = matcher.match("浦发银行", top_k=3)  # A+H 两个实体
        >>> print(results[0].name_cn)
        浦发银行
    """

    def __init__(self, db_path: str | None = None, fuzzy_threshold: float = 0.75):
        """
        初始化匹配器

        Args:
            db_path: 数据库路径，默认使用包内数据
            fuzzy_threshold: 模糊匹配阈值，默认 0.75
        """
        self.storage = DataStorage(db_path)

        self.strategies = [
            NameLookupStrategy(),
            RuleStrategy(),
            FuzzyStrategy(threshold=fuzzy_threshold),
        ]

    def match(self, query: str, top_k: int = 5) -> list[MatchResult]:
        """
        匹配企业名称，返回按置信度降序的 top_k 个候选

        Args:
            query: 企业名称（中文或英文）
            top_k: 返回结果数量，默认 5

        Returns:
            匹配结果列表（同名多实体会返回多个，如 A+H 双重上市）
        """
        if not query or not query.strip():
            return []

        query = query.strip()

        # 收集所有策略候选，按 (entity_id) 去重，保留最高分
        best: dict[str, MatchResult] = {}
        for strategy in self.strategies:
            for result in strategy.match(query, self.storage):
                existing = best.get(result.entity_id)
                if existing is None or result.confidence > existing.confidence:
                    best[result.entity_id] = result

        if not best:
            return []

        results = sorted(best.values(), key=lambda r: r.confidence, reverse=True)

        # 填充规范名与别名（前 top_k 条）
        for result in results[:top_k]:
            self._fill_entity_info(result)

        return results[:top_k]

    def search(self, query: str, limit: int = 10) -> list[MatchResult]:
        """
        子串搜索企业名称

        与 match 不同：不要求规范化等值，做 LIKE 子串匹配。

        Args:
            query: 搜索关键词
            limit: 返回结果数量，默认 10

        Returns:
            匹配结果列表
        """
        if not query or not query.strip():
            return []

        entities = self.storage.search_entities(query.strip(), limit)

        results = []
        for entity in entities:
            # 实体名称中相似度最高的作为命中名
            matched = self._best_substring(entity, query)
            results.append(
                MatchResult(
                    entity_id=entity.id,
                    name_cn=entity.canonical_name_cn,
                    name_en=entity.canonical_name_en,
                    confidence=matched[0] if matched else 0.6,
                    aliases=[n.name for n in entity.names if not n.is_canonical],
                    match_type="search",
                    matched_name=matched[1] if matched else None,
                    name_type=matched[2] if matched else None,
                )
            )
        return results

    def close(self) -> None:
        """关闭数据库连接"""
        self.storage.close()

    def __enter__(self) -> "EntityMatcher":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ------------------------------------------------------------------

    def _fill_entity_info(self, result: MatchResult) -> None:
        """填充结果的规范中英文名与别名"""
        entity = self.storage.get_entity(result.entity_id)
        if entity is None:
            return
        result.name_cn = entity.canonical_name_cn
        result.name_en = entity.canonical_name_en
        result.aliases = [n.name for n in entity.names if not n.is_canonical]

    def _best_substring(self, entity, query: str) -> tuple[float, str, str] | None:
        """在实体名称中找包含 query 的最佳名称"""
        query_lower = query.lower()
        best: tuple[float, str, str] | None = None
        for name in entity.names:
            if query_lower in name.name.lower():
                # 名称类型权重越高、长度越接近，分越高
                length_ratio = min(len(query), len(name.name)) / max(
                    len(query), len(name.name)
                )
                score = round(min(0.6 + 0.3 * length_ratio, 0.9), 2)
                if best is None or score > best[0]:
                    best = (score, name.name, name.name_type)
        return best
