"""
数据完整性测试 - 图结构与双语覆盖

与 test_matcher.py 的 API 行为测试互补：这里校验打包数据库的结构约束、
双语覆盖规模，以及 0.4.0 全量校验中修正过的实体-名称对应关系。
"""

import sqlite3
from pathlib import Path

import pytest

DB_PATH = Path(__file__).parent.parent / "matchina" / "data" / "graph.db"


@pytest.fixture(scope="module")
def con():
    """只读连接，避免测试修改打包数据"""
    if not DB_PATH.exists():
        pytest.skip(f"数据库不存在：{DB_PATH}")
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    yield conn
    conn.close()


class TestGraphSchema:
    """图结构 schema 约束 - 防止数据更新悄悄改变结构"""

    def test_required_tables_exist(self, con):
        tables = {r[0] for r in con.execute(
            "select name from sqlite_master where type='table'"
        )}
        assert {"nodes", "edges"} <= tables
        # FTS5 虚表（名称可能带前缀，按存在性检查）
        assert any("name_fts" in t for t in tables)

    def test_required_columns_exist(self, con):
        node_cols = {r[1] for r in con.execute("pragma table_info(nodes)")}
        edge_cols = {r[1] for r in con.execute("pragma table_info(edges)")}
        assert {
            "node_id", "node_type", "name", "normalized",
            "lang", "name_type", "source", "properties",
        } <= node_cols
        assert {"src_id", "dst_id", "rel_type", "properties"} <= edge_cols

    def test_entity_and_name_node_types(self, con):
        types = {r[0] for r in con.execute(
            "select distinct node_type from nodes"
        )}
        assert types <= {"ENTITY", "NAME"}, f"意外的节点类型：{types}"
        assert {"ENTITY", "NAME"} <= types

    def test_has_name_edge_direction(self, con):
        """HAS_NAME 必须是 ENTITY -> NAME"""
        bad_src = con.execute("""
            select count(*) from edges e join nodes s on s.node_id=e.src_id
            where e.rel_type='HAS_NAME' and s.node_type!='ENTITY'
        """).fetchone()[0]
        bad_dst = con.execute("""
            select count(*) from edges e join nodes d on d.node_id=e.dst_id
            where e.rel_type='HAS_NAME' and d.node_type!='NAME'
        """).fetchone()[0]
        assert bad_src == 0, f"{bad_src} 条 HAS_NAME 起点不是 ENTITY"
        assert bad_dst == 0, f"{bad_dst} 条 HAS_NAME 终点不是 NAME"

    def test_no_dangling_edges(self, con):
        dangling = con.execute("""
            select count(*) from edges e
            left join nodes s on s.node_id=e.src_id
            left join nodes d on d.node_id=e.dst_id
            where s.node_id is null or d.node_id is null
        """).fetchone()[0]
        assert dangling == 0, f"{dangling} 条边指向不存在的节点"

    def test_fts_index_matches_name_nodes(self, con):
        fts_count = con.execute("select count(*) from name_fts").fetchone()[0]
        name_count = con.execute(
            "select count(*) from nodes where node_type='NAME'"
        ).fetchone()[0]
        assert fts_count == name_count, (
            f"FTS 行数 {fts_count} != NAME 节点数 {name_count}"
        )

    def test_sqlite_integrity(self, con):
        assert con.execute("pragma integrity_check").fetchone()[0] == "ok"


class TestBilingualCoverage:
    """双语覆盖规模 - 0.4.0 校验后的基线"""

    def test_bilingual_entity_count(self, con):
        """同时具备中英文名的实体不少于 9,000 家"""
        count = con.execute("""
            select count(*) from nodes e
            where e.node_type='ENTITY'
              and exists(
                select 1 from edges x join nodes n on n.node_id=x.dst_id
                where x.src_id=e.node_id and x.rel_type='HAS_NAME'
                  and n.lang='zh'
              )
              and exists(
                select 1 from edges x join nodes n on n.node_id=x.dst_id
                where x.src_id=e.node_id and x.rel_type='HAS_NAME'
                  and n.lang='en'
              )
        """).fetchone()[0]
        assert count >= 9000, f"双语实体仅 {count} 家"

    @pytest.mark.parametrize("name_cn,name_en", [
        ("华为", "Huawei"),
        ("腾讯", "Tencent"),
        ("阿里巴巴", "Alibaba"),
        ("比亚迪", "BYD"),
        ("小米", "Xiaomi"),
    ])
    def test_bilingual_resolve_both_directions(self, name_cn, name_en):
        """中文名与英文名都能解析出中英文双名称

        注意：个别集团（如阿里巴巴）在库中存在多个实体节点，
        因此这里校验“能解析且双语字段齐备”，不强制 entity_id 相同。
        """
        from matchina import resolve

        zh = resolve(name_cn)
        en = resolve(name_en)
        assert zh and zh[0].name_cn and zh[0].name_en, f"{name_cn} 缺少双语结果"
        assert en and en[0].name_cn and en[0].name_en, f"{name_en} 缺少双语结果"


class TestValidationRegressions:
    """0.4.0 全量校验修正的回归用例"""

    def test_siken_full_legal_name(self):
        """立信三维误挂已改为思肯三维，全称可精确解析"""
        from matchina import resolve

        result = resolve("深圳市思肯三维科技发展有限公司")
        assert result and result[0].match_type == "exact"
        assert "思肯三维" in result[0].name_cn
        assert "Siken 3D" in result[0].name_en

    @pytest.mark.parametrize("query", ["立信三维", "亿一生物", "Evereen"])
    def test_removed_wrong_names_are_gone(self, query):
        """清理掉的错挂中文名/英文名不再可解析"""
        from matchina import resolve

        assert resolve(query) == []
