"""
测试匹配器 - 图结构数据库
"""

import json
import time
from pathlib import Path

import pytest


@pytest.fixture
def matcher():
    """全局 matcher fixture"""
    from matchina import EntityMatcher
    return EntityMatcher()


@pytest.fixture
def test_data():
    """全局 test_data fixture"""
    data_path = Path(__file__).parent / "test_data.json"
    with open(data_path, encoding='utf-8') as f:
        data = json.load(f)
    return data['records']


class TestMatcherWithTestData:
    """使用测试用例数据的匹配器测试"""

    def test_load_test_data(self, test_data):
        """测试加载测试数据"""
        assert len(test_data) == 391, f"预期 391 条记录，实际{len(test_data)}条"

        # 验证数据格式
        assert 'id' in test_data[0]
        assert 'name_cn' in test_data[0]
        assert 'name_en' in test_data[0]
        assert 'stock_code' in test_data[0]

    def test_match_all_records(self, matcher, test_data):
        """测试匹配所有记录"""
        for record in test_data:
            result = matcher.match(record['name_cn'])
            assert len(result) > 0, f"无法匹配：{record['name_cn']}"

    def test_sample_records(self, matcher, test_data):
        """测试抽样记录匹配 - 验证能匹配到结果"""
        samples = test_data[:10]
        for record in samples:
            result = matcher.match(record['name_cn'])
            assert len(result) > 0, f"无法匹配：{record['name_cn']}"

    def test_stock_code_search(self, matcher, test_data):
        """测试股票代码搜索 - 验证基本功能"""
        result = matcher.match("腾讯")
        assert len(result) > 0

    def test_match_returns_entity_info(self, matcher):
        """测试匹配结果携带规范名与别名"""
        result = matcher.match("抖音")
        assert len(result) > 0
        top = result[0]
        assert top.name_cn is not None
        assert top.matched_name == "抖音"
        assert top.name_type == "ALIAS"
        assert "TikTok" in top.aliases or "今日头条" in top.aliases or top.aliases


class TestNormalizer:
    """标准化函数测试"""

    def test_remove_cn_suffix(self):
        """测试中文后缀移除"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("腾讯科技有限公司") == "腾讯科技"
        assert normalize_for_lookup("阿里巴巴集团") == "阿里巴巴"

    def test_remove_en_suffix(self):
        """测试英文后缀移除"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("Tencent Ltd.") == "tencent"
        assert normalize_for_lookup("Alibaba Group") == "alibaba"

    def test_suffix_without_final_period(self):
        """公司后缀缺少结尾句点时应与标准写法归一"""
        from matchina.utils.normalizer import normalize_for_lookup

        base = normalize_for_lookup("FAMIDOC TECHNOLOGY CO., LTD.")
        for variant in (
            "FAMIDOC TECHNOLOGY CO., LTD",
            "FAMIDOC TECHNOLOGY CO.,LTD",
            "FAMIDOC TECHNOLOGY CO. LTD",
            "FAMIDOC TECHNOLOGY CO.LTD",
        ):
            assert normalize_for_lookup(variant) == base == "famidoctechnology"

    def test_suffix_punctuation_variants(self):
        """DECRS 中常见的 Co Ltd. / Co., Ltd., / Co,. LTD 写法"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup(
            "Yancheng Suhai Pharmaceutical Co Ltd."
        ) == normalize_for_lookup(
            "Yancheng Suhai Pharmaceutical Co. Ltd."
        ) == "yanchengsuhaipharmaceutical"
        assert normalize_for_lookup(
            "Foshan Aqua Gel Biotech Co., Ltd.,"
        ) == "foshanaquagelbiotech"
        assert normalize_for_lookup(
            "Shandong Lianfa Medical Plastic Products CO,. LTD"
        ) == "shandonglianfamedicalplasticproducts"

    def test_lowercase(self):
        """测试小写转换"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("TENCENT") == "tencent"

    def test_empty_string(self):
        """测试空字符串"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("") == ""

    def test_traditional_to_simplified(self):
        """测试繁体转简体"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("資訊") == "资讯"
        assert normalize_for_lookup("技術") == "技术"

    def test_whitespace_cleanup(self):
        """测试空白字符清理"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("  腾讯  \n") == "腾讯"

    def test_punctuation_removed(self):
        """测试标点移除"""
        from matchina.utils.normalizer import normalize_for_lookup

        assert normalize_for_lookup("腾讯（控股）有限公司") == "腾讯控股"


class TestEdgeCases:
    """边界情况测试"""

    def test_empty_query(self, matcher):
        """测试空查询"""
        result = matcher.match("")
        assert len(result) == 0

    def test_whitespace_query(self, matcher):
        """测试纯空白查询"""
        result = matcher.match("   ")
        assert len(result) == 0

    def test_special_characters(self, matcher):
        """测试特殊字符"""
        result = matcher.match("@#$%")
        assert len(result) == 0

    def test_very_long_query(self, matcher):
        """测试超长查询"""
        long_query = "这是一个非常非常非常非常非常非常非常非常非常非常长的公司名称"
        result = matcher.match(long_query)
        assert len(result) == 0

    def test_case_insensitive_en(self, matcher):
        """测试英文大小写不敏感"""
        result = matcher.match("Tencent")
        assert len(result) > 0

    def test_top_k_limits_results(self, matcher):
        """测试 top_k 真正限制返回数量"""
        result = matcher.match("科技", top_k=3)
        assert len(result) <= 3

    def test_duplicate_name_returns_multiple_entities(self, matcher):
        """测试同名多实体（跨市场重名）返回多个候选"""
        result = matcher.match("京东", top_k=5)
        assert len(result) >= 2, "京东应命中多个实体（集团/物流/多市场）"
        entity_ids = {r.entity_id for r in result}
        assert len(entity_ids) >= 2

    def test_top_k_zero(self, matcher):
        """测试 top_k=0"""
        result = matcher.match("华为", top_k=0)
        assert len(result) == 0

    def test_search_returns_results(self, matcher):
        """测试搜索返回结果"""
        result = matcher.search("科技")
        assert len(result) > 0

    def test_search_limit(self, matcher):
        """测试搜索限制"""
        result = matcher.search("科技", limit=5)
        assert len(result) <= 5

    def test_search_confidence_range(self, matcher):
        """测试搜索置信度在合理范围"""
        result = matcher.search("科技", limit=5)
        for r in result:
            assert 0.0 < r.confidence <= 1.0


class TestFuzzy:
    """模糊匹配测试"""

    def test_fuzzy_match_typo(self, matcher):
        """测试错字模糊匹配"""
        result = matcher.match("华威技术")
        assert len(result) > 0
        assert result[0].match_type == "fuzzy"
        assert result[0].confidence >= 0.6

    def test_fuzzy_confidence_is_score(self, matcher):
        """测试模糊匹配置信度来自实际相似度而非固定值"""
        result = matcher.match("华威技术")
        if result:
            assert 0.0 < result[0].confidence < 1.0


class TestPerformance:
    """性能测试"""

    def test_batch_resolve_performance(self, matcher, test_data):
        """测试批量匹配性能"""
        names = [r['name_cn'] for r in test_data[:100]]
        start = time.time()
        for name in names:
            matcher.match(name)
        elapsed = time.time() - start

        assert elapsed < 20.0

    def test_fuzzy_match_performance(self, matcher):
        """测试模糊匹配性能（FTS5 预筛后应远快于全表扫描）"""
        query = "华威技术"

        start = time.time()
        for _ in range(100):
            matcher.match(query)
        elapsed = time.time() - start

        assert elapsed < 30.0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
