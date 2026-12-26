"""Matcher 单元测试：n-gram 位置验证与段间约束。"""
from domain.matcher import Matcher
from domain.query import (CHANNEL_RAW, HIT_EXACT, QueryForm, QueryPlan,
                          QueryToken)
from domain.query_parser import ParseSettings, QueryParser


class FakeIndex:
    """内存索引：{gram: {line_id: [positions]}}（单通道，含 gram 统计）。"""

    def __init__(self, lines: dict[int, str]):
        self.posts: dict[str, dict[int, list[int]]] = {}
        for lid, text in lines.items():
            for p, ch in enumerate(text):
                self.posts.setdefault(ch, {}).setdefault(lid, []).append(p)
                if p + 1 < len(text):
                    self.posts.setdefault(text[p:p + 2], {}).setdefault(lid, []).append(p)

    def postings(self, gram: str, channel: int, cap: int | None = None) -> dict[int, list[int]]:
        d = {lid: list(pos) for lid, pos in self.posts.get(gram, {}).items()}
        if cap and len(d) > cap:
            d = dict(list(d.items())[:cap])
        return d

    def line_ids(self, gram: str, channel: int, cap: int | None = None) -> list[int]:
        ids = list(self.posts.get(gram, {}).keys())
        return ids[:cap] if cap else ids

    def postings_for_lines(self, gram: str, channel: int,
                           line_ids: list[int]) -> dict[int, list[int]]:
        d = self.posts.get(gram, {})
        return {lid: list(d[lid]) for lid in line_ids if lid in d}

    def gram_counts(self, grams: list[str], channel: int) -> dict[str, int]:
        return {g: len(self.posts.get(g, {})) for g in grams}

    def channel_empty(self, channel: int) -> bool:
        return channel != 1


LINES = {
    1: "じゃない、そう思う",
    2: "それは本当ではない",
    3: "高くない",
    4: "世界を変える",
    5: "を越えて、変える",   # 「を」与「変える」间隔 3 字
}


def test_substring_bigram_match():
    m = Matcher(FakeIndex(LINES))
    plan = QueryPlan(
        tokens=[QueryToken(forms=[QueryForm("じゃない", CHANNEL_RAW, HIT_EXACT)])],
        gaps=[])
    hits = {h.line_id: h for h in m.match(plan)}
    assert 1 in hits
    assert hits[1].spans == [(0, 4)]


def test_position_verification_rejects_gap():
    # 「じゃない」的 bigram 序列必须相邻：line4 无命中
    m = Matcher(FakeIndex(LINES))
    plan = QueryPlan(tokens=[QueryToken(forms=[QueryForm("じゃない", CHANNEL_RAW, 0)])],
                     gaps=[])
    hits = m.match(plan)
    assert all(h.line_id != 4 for h in hits)


def test_wildcard_gap_constraint():
    # 「を」「変える」同句：line4 紧邻（gap=0 与不限均命中）；line5 间隔 3 字（仅不限命中）
    m = Matcher(FakeIndex(LINES))
    tok = [QueryToken(forms=[QueryForm("を", CHANNEL_RAW, 0)]),
           QueryToken(forms=[QueryForm("変える", CHANNEL_RAW, 0)])]
    hits_free = m.match(QueryPlan(tokens=tok, gaps=[-1]))
    assert any(h.line_id == 4 for h in hits_free)
    assert any(h.line_id == 5 for h in hits_free)
    hits_adj = m.match(QueryPlan(tokens=tok, gaps=[0]))
    assert any(h.line_id == 4 for h in hits_adj)
    assert not any(h.line_id == 5 for h in hits_adj)


def test_parser_pipeline_substring():
    parser = QueryParser(morpho=None, contractions=None)
    plan = parser.parse("本当で", ParseSettings())
    m = Matcher(FakeIndex(LINES))
    hits = m.match(plan)
    assert any(h.line_id == 2 for h in hits)
