"""口语缩约等价（FR-16）与查询解析（FR-1/FR-4）单元测试。"""
import json
from pathlib import Path

from domain.query import CHANNEL_RAW, HIT_CONTRACTION, HIT_EXACT
from domain.query_parser import InputError, ParseSettings, QueryParser
from infra.dictionaries import ContractionDictionary

_RULES = Path(__file__).resolve().parent.parent.parent / "resources" / "contractions.json"


def _load():
    data = json.loads(_RULES.read_text(encoding="utf-8"))
    rules = [(r["contracted"], r["full"]) for r in data["rules"]]
    rules.sort(key=lambda ab: -max(len(ab[0]), len(ab[1])))
    return rules


def test_bidirectional():
    d = ContractionDictionary(_RULES)
    assert "ではない" in d.lookup("じゃない")
    assert "じゃない" in d.lookup("ではない")
    assert "ては" in d.lookup("ちゃ")


def test_long_rule_first():
    d = ContractionDictionary(_RULES)
    # じゃない 规则应完整替换，而不是先被 じゃ 替换
    out = d.lookup("じゃない")
    assert "ではない" in out


def test_yakuon_rules():
    """口语约音：すりゃ↔すれば 等双向，命中类型为缩约（排相关度后位）。"""
    d = ContractionDictionary(_RULES)
    assert "すれば" in d.lookup("すりゃ")
    assert "すりゃ" in d.lookup("すれば")
    assert "くれば" in d.lookup("くりゃ")


def test_parser_contraction_hit_type():
    parser = QueryParser(morpho=None, contractions=ContractionDictionary(_RULES))
    plan = parser.parse("ではない", ParseSettings())
    # 纯假名词形会双通道检索（FR-3），断言按 (词形, 通道) 取最优类型
    forms = {(f.text, f.channel): f.hit_type for f in plan.tokens[0].forms}
    assert forms[("ではない", CHANNEL_RAW)] == HIT_EXACT
    assert forms[("ではない", 2)] == 3            # 读音通道
    assert forms[("じゃない", CHANNEL_RAW)] == HIT_CONTRACTION
    # 双向验证：输入缩约形同样得到完整形
    plan2 = parser.parse("じゃない", ParseSettings())
    forms2 = {(f.text, f.channel): f.hit_type for f in plan2.tokens[0].forms}
    assert forms2[("ではない", CHANNEL_RAW)] == HIT_CONTRACTION


def test_parser_wildcard_split():
    parser = QueryParser(morpho=None, contractions=None)
    plan = parser.parse("〜を〜にして", ParseSettings())
    assert len(plan.tokens) == 2          # 「を」「にして」
    assert plan.gaps == [-1]              # 通配符 → 不限间距


def test_parser_invalid_input():
    parser = QueryParser(morpho=None, contractions=None)
    for bad in ("", "   ", "〜〜〜", "〜 〜"):
        try:
            parser.parse(bad, ParseSettings())
            assert False, f"应拒绝：{bad!r}"
        except InputError:
            pass


def test_parser_too_long():
    parser = QueryParser(morpho=None, contractions=None)
    try:
        parser.parse("あ" * 101, ParseSettings())
        assert False
    except InputError:
        pass
