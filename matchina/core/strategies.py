"""
匹配策略实现（图结构）

三层匹配：
1. NameLookupStrategy: 名称表查找（含原别名语义）
2. RuleStrategy: 规则匹配（缩写展开、去后缀后由 normalize 统一处理）
3. FuzzyStrategy: FTS5 预筛 + Levenshtein 精排

置信度 = NAME 节点的 confidence（写入时已按 name_type 赋值，体现名称类型
与数据可信度）× 匹配方式加成（MATCH_TYPE_WEIGHTS）。策略层不重复乘
name_type 基础分，避免双重降权。
"""

from abc import ABC, abstractmethod

from ..data.storage import DataStorage
from ..models.entity import MATCH_TYPE_WEIGHTS, EntityName, MatchResult
from ..utils.normalizer import normalize_for_lookup


class BaseStrategy(ABC):
    """匹配策略基类"""

    @abstractmethod
    def match(self, query: str, storage: DataStorage) -> list[MatchResult]:
        """
        执行匹配

        Args:
            query: 待匹配名称
            storage: 数据存储

        Returns:
            匹配结果列表（可能为空，可能包含同一实体的多条候选）
        """
        raise NotImplementedError


class NameLookupStrategy(BaseStrategy):
    """
    Layer 1: 名称表查找

    直接查 NAME 节点（normalized 等值匹配），一次覆盖：
    - 旧"精确匹配"（中英文全称/简称）
    - 旧"别名匹配"（别名/品牌名）
    - 曾用名、股票代码、已知错拼

    置信度 = name_type 基础值 × 匹配方式加成
    """

    def match(self, query: str, storage: DataStorage) -> list[MatchResult]:
        normalized = normalize_for_lookup(query)
        if not normalized:
            return []

        exact_name = storage.get_name_node(query)

        rows = storage.conn.execute(
            """
            SELECT e.node_id AS entity_id, n.name AS matched_name,
                   n.name_type AS matched_type, n.confidence AS name_confidence
            FROM edges edge
            JOIN nodes e ON e.node_id = edge.src_id AND e.node_type = 'ENTITY'
            JOIN nodes n ON n.node_id = edge.dst_id
            WHERE edge.rel_type = 'HAS_NAME'
              AND n.node_type = 'NAME' AND n.normalized = ?
            ORDER BY n.confidence DESC, e.node_id
            """,
            (normalized,),
        ).fetchall()
        if not rows:
            return []

        # 原始名完全相等 → exact；否则为规范化后命中
        match_weight = (
            MATCH_TYPE_WEIGHTS["exact"]
            if exact_name is not None
            else MATCH_TYPE_WEIGHTS["normalized"]
        )

        results = []
        for row in rows:
            confidence = min(match_weight * row["name_confidence"], 1.0)
            results.append(
                MatchResult(
                    entity_id=row["entity_id"],
                    name_cn=None,   # 由 matcher 填充规范名
                    name_en=None,
                    confidence=round(confidence, 4),
                    match_type="exact" if match_weight == 1.0 else "normalized",
                    matched_name=row["matched_name"],
                    name_type=row["matched_type"],
                )
            )
        return results


class RuleStrategy(BaseStrategy):
    """
    Layer 2: 规则匹配

    缩写展开后重查名称表。去后缀已由 normalize_for_lookup 统一处理，
    不再单独成层。
    """

    # 常见缩写映射
    ABBREVIATIONS = {
        "ali": "alibaba",
        "tenc": "tencent",
        "baidu": "baidu",
        "byted": "bytedance",
        "jd": "jd.com",
        "hw": "huawei",
        "xm": "xiaomi",
    }

    def match(self, query: str, storage: DataStorage) -> list[MatchResult]:
        query_lower = query.lower().strip()
        expanded = self.ABBREVIATIONS.get(query_lower)
        if not expanded:
            return []

        results = []
        for hit in storage.get_entities_by_name(expanded, limit=5):
            entity, name_info = hit
            confidence = min(
                MATCH_TYPE_WEIGHTS["abbreviation"] * name_info.confidence, 1.0
            )
            results.append(
                MatchResult(
                    entity_id=entity.id,
                    name_cn=entity.canonical_name_cn,
                    name_en=entity.canonical_name_en,
                    confidence=round(confidence, 4),
                    aliases=[n.name for n in entity.names if not n.is_canonical],
                    match_type="abbreviation",
                    matched_name=name_info.name,
                    name_type=name_info.name_type,
                )
            )
        return results


class FuzzyStrategy(BaseStrategy):
    """
    Layer 3: 模糊匹配

    FTS5 trigram 预筛候选 → Levenshtein 精排。
    不再全表扫描；短查询（<3 字符规范化后）退化为前缀匹配。

    置信度 = 实际相似度 × 0.85（模糊命中降权，封顶 0.85，
    保证任何 exact 名称表命中都排在 fuzzy 之前）
    """

    FUZZY_DISCOUNT = 0.85
    FUZZY_CAP = 0.85

    def __init__(self, threshold: float = 0.75):
        self.threshold = threshold

    def match(self, query: str, storage: DataStorage) -> list[MatchResult]:
        query_normalized = normalize_for_lookup(query)
        if not query_normalized:
            return []

        candidates = storage.fuzzy_candidates(query, limit=200)
        if not candidates:
            return []

        # 精排：取相似度最高的候选名称
        scored: list[tuple[float, sqlite3RowLike]] = []
        for cand in candidates:
            cand_normalized = cand["normalized"]
            if not cand_normalized:
                continue
            score = self._similarity(query_normalized, cand_normalized)
            if score >= self.threshold:
                scored.append((score, cand))
        scored.sort(key=lambda x: x[0], reverse=True)

        # 取 top 候选名称，各自展开为实体（同一名可对应多个实体）
        results: list[MatchResult] = []
        seen_entities: set[str] = set()
        for score, cand in scored[:20]:
            name_node_id = cand["node_id"]
            rows = storage.conn.execute(
                """
                SELECT e.node_id AS entity_id
                FROM edges edge
                JOIN nodes e ON e.node_id = edge.src_id AND e.node_type = 'ENTITY'
                WHERE edge.rel_type = 'HAS_NAME' AND edge.dst_id = ?
                """,
                (name_node_id,),
            ).fetchall()
            for row in rows:
                if row["entity_id"] in seen_entities:
                    continue
                seen_entities.add(row["entity_id"])
                results.append(
                    MatchResult(
                        entity_id=row["entity_id"],
                        name_cn=None,
                        name_en=None,
                        confidence=round(
                            min(score * self.FUZZY_DISCOUNT, self.FUZZY_CAP), 4
                        ),
                        match_type="fuzzy",
                        matched_name=cand["name"],
                        name_type=cand["name_type"],
                    )
                )
                if len(results) >= 20:
                    return results
        return results

    def _similarity(self, s1: str, s2: str) -> float:
        """编辑距离相似度 + 长度差异惩罚"""
        if not s1 or not s2:
            return 0.0
        if s1 == s2:
            return 1.0

        len_ratio = min(len(s1), len(s2)) / max(len(s1), len(s2))
        if len_ratio < 0.5:
            return 0.0

        distance = self._levenshtein_distance(s1, s2)
        max_len = max(len(s1), len(s2))
        if max_len == 0:
            return 1.0

        similarity = 1.0 - (distance / max_len)
        return similarity * len_ratio

    def _levenshtein_distance(self, s1: str, s2: str) -> int:
        """空间优化的编辑距离（两行滚动数组）"""
        if len(s1) < len(s2):
            s1, s2 = s2, s1
        if len(s2) == 0:
            return len(s1)

        previous_row: list[int] = list(range(len(s2) + 1))
        current_row: list[int] = [0] * (len(s2) + 1)

        for i, c1 in enumerate(s1):
            current_row[0] = i + 1
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row[j + 1] = min(insertions, deletions, substitutions)
            previous_row, current_row = current_row, previous_row

        return previous_row[-1]


# 类型别名占位（避免引入 sqlite3.Row 类型标注依赖）
sqlite3RowLike = object
