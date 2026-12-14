"""
名称规范化工具

与 engine 端 graph_normalize.py 保持同一套逻辑：
写入（engine）与查询（matchina）必须使用相同的规范化口径，
保证 NAME 节点的 normalized 列可以被等值查询命中。
"""

import re
import unicodedata

# 公司后缀，长词优先匹配
CN_SUFFIXES = [
    "有限责任公司", "股份有限公司", "控股有限公司", "集团有限公司",
    "有限公司", "控股集团", "集团", "公司",
]

EN_SUFFIXES = [
    "Co., Ltd.", "Co.,Ltd.", "Co. Ltd.", "Co Ltd",
    "Co., Ltd", "Co.,Ltd", "Co. Ltd", "Co.Ltd",
    "Holdings Ltd.", "Holdings Limited", "Company Limited",
    "Limited", "Ltd.", "Ltd",
    "Incorporated", "Inc.", "Inc",
    "Corporation", "Corp.", "Corp",
    "LLC", "L.L.C.",
    "Holdings", "Group", "Holding",
    "Technologies", "Technology", "Tech",
    "International", "Intl",
]

# 繁简转换（常用字，覆盖现有数据中出现的繁体）
TRADITIONAL_TO_SIMPLIFIED = {
    "華": "华", "國": "国", "際": "际", "東": "东", "興": "兴",
    "業": "业", "發": "发", "電": "电", "藥": "药", "麼": "么",
    "後": "后", "鬱": "郁", "裡": "里", "麵": "面", "鬆": "松",
    "騰": "腾", "訊": "讯", "銀": "银", "會": "会", "師": "师",
    "資": "资", "導": "导", "航": "航", "車": "车",
    "實": "实", "萬": "万", "達": "达", "遠": "远",
    "聯": "联", "團": "团", "網": "网", "絡": "络",
    "務": "务", "統": "统", "證": "证", "券": "券",
    "環": "环", "保": "保", "醫": "医", "療": "疗",
    "技": "技", "術": "术", "資訊": "资讯",
}

# 法定后缀判定（用于 LEGAL vs SHORT）
_LEGAL_SUFFIX_RE = re.compile(r"(股份有限公司|有限责任公司|有限公司|集团|控股)$")

# "Co., Ltd" 的各种写法（含缺句点、缺空格、逗号位置不同、公司名末尾逗号）
_CO_LTD_RE = re.compile(r"\s*co\s*[.,\s]*ltd\.?$", re.I)
_CO_LIMITED_RE = re.compile(r"\s*co\s*[.,\s]*limited\.?$", re.I)


def convert_traditional(text: str) -> str:
    """繁体转简体（逐字映射，覆盖常用字）"""
    for trad, simp in TRADITIONAL_TO_SIMPLIFIED.items():
        if trad in text:
            text = text.replace(trad, simp)
    return text


def normalize(name: str, remove_suffix: bool = False) -> str:
    """
    标准化名称（保留大小写与标点）

    Args:
        name: 原始名称
        remove_suffix: 是否移除公司后缀

    Returns:
        标准化后的名称
    """
    if not name:
        return ""
    result = unicodedata.normalize("NFKC", name.strip())
    result = convert_traditional(result)
    result = " ".join(result.split())
    if remove_suffix:
        result = remove_suffixes(result)
    return result


def normalize_for_lookup(name: str) -> str:
    """
    查询键规范化：小写、去标点、去空格、去公司后缀

    这是 NAME 节点 normalized 列的取值口径。
    """
    if not name:
        return ""
    result = unicodedata.normalize("NFKC", name.strip())
    result = convert_traditional(result)
    result = remove_suffixes(result)
    result = result.lower()
    result = re.sub(r"[^\w一-鿿]+", "", result)
    return result


def remove_suffixes(name: str) -> str:
    """移除公司后缀（中英文，长词优先）"""
    result = name.strip()
    for suffix in sorted(CN_SUFFIXES, key=len, reverse=True):
        if result.endswith(suffix) and len(result) > len(suffix):
            result = result[: -len(suffix)]
            break
    # 统一去掉尾部标点，避免 "Co Ltd." / "Co., Ltd," 漏匹配
    result = result.rstrip(" \t\r\n.,;:")
    stripped_legal = False
    for pattern in (_CO_LTD_RE, _CO_LIMITED_RE):
        stripped = pattern.sub("", result)
        if stripped != result:
            result = stripped.rstrip()
            stripped_legal = True
            break
    if not stripped_legal:
        name_lower = result.lower()
        for suffix in sorted(EN_SUFFIXES, key=len, reverse=True):
            if name_lower.endswith(suffix.lower()) and len(result) > len(suffix):
                result = result[: -len(suffix)].rstrip(" \t\r\n.,;:")
                break
    return result.strip()


def detect_lang(name: str) -> str:
    """检测名称语言：含 CJK 字符为 zh，否则为 en"""
    if not name:
        return "und"
    if re.search(r"[一-鿿]", name):
        return "zh"
    return "en"


def has_legal_suffix(name: str) -> bool:
    """名称是否带工商法定后缀"""
    return bool(_LEGAL_SUFFIX_RE.search(name.strip()))
