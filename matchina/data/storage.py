"""
数据存储模块（图结构）

基于 nodes/edges 双表 property graph（SQLite）：
- nodes: ENTITY（实体）、NAME（名称节点）
- edges: HAS_NAME（实体↔名称）、SAME_ENTITY（跨市场同一实体）
- name_fts: FTS5 trigram 索引，用于模糊候选预筛

NAME 节点按 (lang, normalized) 唯一，一个名称可被多个实体连接，
因此按名查实体天然返回多个候选。
"""

import json
import sqlite3
from pathlib import Path

from ..models.entity import Entity, EntityName
from ..utils.normalizer import normalize_for_lookup

DB_FILENAME = "graph.db"


class DataStorage:
    """SQLite 图结构数据存储"""

    def __init__(self, db_path: str | None = None):
        """
        初始化数据存储

        Args:
            db_path: 数据库路径，默认使用包内数据
        """
        if db_path is None:
            db_path = str(Path(__file__).parent / DB_FILENAME)

        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        """获取数据库连接（懒加载）"""
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    # ------------------------------------------------------------------
    # 名称查询
    # ------------------------------------------------------------------

    def get_name_node(self, name: str, lang: str | None = None) -> sqlite3.Row | None:
        """按原始名或规范化名查找 NAME 节点"""
        normalized = normalize_for_lookup(name)
        if not normalized:
            return None
        if lang:
            return self.conn.execute(
                "SELECT * FROM nodes WHERE node_type='NAME' AND lang=? AND normalized=?",
                (lang, normalized),
            ).fetchone()
        return self.conn.execute(
            "SELECT * FROM nodes WHERE node_type='NAME' AND normalized=?",
            (normalized,),
        ).fetchone()

    def get_entities_by_name(
        self, name: str, limit: int = 5
    ) -> list[tuple[Entity, EntityName]]:
        """
        按名称查实体，返回 (实体, 命中的名称信息) 列表。

        同名多实体（如 A+H 双重上市）会返回多条。
        """
        name_node = self.get_name_node(name)
        if name_node is None:
            return []

        rows = self.conn.execute(
            """
            SELECT e.*, n.name AS matched_name, n.lang AS matched_lang,
                   n.name_type AS matched_type, n.confidence AS name_confidence
            FROM edges edge
            JOIN nodes e ON e.node_id = edge.src_id AND e.node_type = 'ENTITY'
            JOIN nodes n ON n.node_id = edge.dst_id
            WHERE edge.rel_type = 'HAS_NAME'
              AND n.node_type = 'NAME'
              AND n.normalized = ?
            ORDER BY n.confidence DESC, e.node_id
            LIMIT ?
            """,
            (name_node["normalized"], limit),
        ).fetchall()
        return [(self._entity_row_to_entity(r), self._name_info(r)) for r in rows]

    def get_entity_names(self, entity_id: str) -> list[EntityName]:
        """获取实体的全部名称（含中英文、简称、别名），按 confidence 降序"""
        rows = self.conn.execute(
            """
            SELECT n.name, n.lang, n.name_type, n.confidence, edge.properties,
                   json_extract(edge.properties, '$.is_canonical') AS is_canonical
            FROM edges edge
            JOIN nodes n ON n.node_id = edge.dst_id
            WHERE edge.src_id = ? AND edge.rel_type = 'HAS_NAME' AND n.node_type = 'NAME'
            ORDER BY n.confidence DESC, n.name
            """,
            (entity_id,),
        ).fetchall()
        return [
            EntityName(
                name=r["name"],
                lang=r["lang"],
                name_type=r["name_type"],
                confidence=r["confidence"],
                is_canonical=bool(r["is_canonical"]),
                properties=json.loads(r["properties"]) if r["properties"] else {},
            )
            for r in rows
        ]

    def get_related_entities(self, entity_id: str, rel_type: str) -> list[str]:
        """查询实体关系（SAME_ENTITY 等），返回对端实体 ID"""
        rows = self.conn.execute(
            """
            SELECT CASE WHEN src_id = ? THEN dst_id ELSE src_id END AS other_id
            FROM edges
            WHERE rel_type = ? AND (src_id = ? OR dst_id = ?)
            """,
            (entity_id, rel_type, entity_id, entity_id),
        ).fetchall()
        return [r["other_id"] for r in rows]

    # ------------------------------------------------------------------
    # 实体查询
    # ------------------------------------------------------------------

    def get_entity(self, entity_id: str) -> Entity | None:
        """按 ID 获取实体"""
        row = self.conn.execute(
            "SELECT * FROM nodes WHERE node_id = ? AND node_type = 'ENTITY'",
            (entity_id,),
        ).fetchone()
        if row is None:
            return None
        entity = self._entity_row_to_entity(row)
        entity.names = self.get_entity_names(entity_id)
        return entity

    # ------------------------------------------------------------------
    # 模糊搜索
    # ------------------------------------------------------------------

    def fuzzy_candidates(self, query: str, limit: int = 200) -> list[sqlite3.Row]:
        """
        FTS5 trigram 预筛模糊候选。

        整串短语匹配找不到错拼变体（如"华威技术" vs "华为技术"），
        因此把查询切成 3-gram 片段做 OR 匹配——错误片段会漏掉，
        但正确片段（"技术"邻接对）仍能召回候选，再由 Levenshtein 精排。

        返回 NAME 节点行（含 normalized），供精排使用。
        """
        normalized = normalize_for_lookup(query)
        if len(normalized) < 3:
            # 短查询退化为前缀 LIKE（可走 idx_node_normalized 索引）
            rows = self.conn.execute(
                "SELECT * FROM nodes WHERE node_type='NAME' AND normalized LIKE ? "
                "LIMIT ?",
                (normalized + "%", limit),
            ).fetchall()
            return rows

        # 切 3-gram 片段做 OR 召回。注意：单字替换会让覆盖该字的所有
        # trigram 失效（"华威技术"与"华为技术"无共享 gram），因此 trigram
        # 无命中时降级用 2-gram 切片——错误片段漏掉，但正确相邻对仍能召回
        # 候选，再由 Levenshtein 精排。
        grams = [normalized[i:i + 3] for i in range(len(normalized) - 2)]
        match_expr = " OR ".join(f'"{g}"' for g in grams)
        # 先用 trigram 查询
        try:
            rows = self.conn.execute(
                """
                SELECT DISTINCT n.* FROM name_fts f
                JOIN nodes n ON n.rowid = f.rowid
                WHERE name_fts MATCH ?
                ORDER BY bm25(name_fts)
                LIMIT ?
                """,
                (match_expr, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            return rows

        # trigram 无命中 → 降级 LIKE 召回（错拼召回）。
        # trigram tokenizer 无法匹配短于 3 字符的短语，因此 2-gram 片段
        # 不能走 FTS；改用 2-gram LIKE 子串查询（idx_node_normalized 索引）。
        bigrams = sorted({normalized[i:i + 2] for i in range(len(normalized) - 1)})
        if len(bigrams) > 6:
            step = len(bigrams) / 6
            bigrams = [bigrams[int(i * step)] for i in range(6)]
        clauses = " OR ".join(["normalized LIKE ?"] * len(bigrams))
        params = [f"%{g}%" for g in bigrams] + [limit]
        rows = self.conn.execute(
            f"""
            SELECT * FROM nodes
            WHERE node_type='NAME' AND ({clauses})
            LIMIT ?
            """,
            params,
        ).fetchall()
        return rows

        try:
            rows = self.conn.execute(
                """
                SELECT DISTINCT n.* FROM name_fts f
                JOIN nodes n ON n.rowid = f.rowid
                WHERE name_fts MATCH ?
                ORDER BY bm25(name_fts)
                LIMIT ?
                """,
                (match_expr, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        return rows

    def search_entities(self, query: str, limit: int = 10) -> list[Entity]:
        """子串搜索（FTS5 不可用时的 LIKE 兜底），返回实体列表"""
        pattern = f"%{query.strip()}%"
        rows = self.conn.execute(
            """
            SELECT DISTINCT e.* FROM nodes e
            JOIN edges edge ON edge.src_id = e.node_id AND edge.rel_type = 'HAS_NAME'
            JOIN nodes n ON n.node_id = edge.dst_id
            WHERE e.node_type = 'ENTITY' AND n.node_type = 'NAME'
              AND (n.name LIKE ? OR n.normalized LIKE ?)
            LIMIT ?
            """,
            (pattern, pattern, limit),
        ).fetchall()
        return [self._entity_row_to_entity(r) for r in rows]

    def count_names(self) -> int:
        """NAME 节点总数"""
        return self.conn.execute(
            "SELECT COUNT(*) FROM nodes WHERE node_type='NAME'"
        ).fetchone()[0]

    def count_entities(self) -> int:
        """ENTITY 节点总数"""
        return self.conn.execute(
            "SELECT COUNT(*) FROM nodes WHERE node_type='ENTITY'"
        ).fetchone()[0]

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _entity_row_to_entity(self, row: sqlite3.Row) -> Entity:
        """ENTITY 节点行转实体对象"""
        props = {}
        if "properties" in row.keys() and row["properties"]:
            try:
                props = json.loads(row["properties"])
            except (json.JSONDecodeError, TypeError):
                props = {}
        return Entity(
            id=row["node_id"],
            source=row["source"] if "source" in row.keys() else None,
            status=row["status"] if "status" in row.keys() else None,
            properties=props,
        )

    def _name_info(self, row: sqlite3.Row) -> EntityName:
        """查询结果行中的名称信息"""
        return EntityName(
            name=row["matched_name"],
            lang=row["matched_lang"],
            name_type=row["matched_type"],
            confidence=row["name_confidence"],
            is_canonical=None,
            properties={},
        )

    def close(self) -> None:
        """关闭连接"""
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "DataStorage":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
