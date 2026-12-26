"""相关度评分（FR-7 五层规则，对应设计 6.2 scoring.py）。

排序键：(命中形式层级, -覆盖率, -命中次数, 实装时间)。数值小者排前。
"""
from __future__ import annotations

from .matcher import MatchInfo


class RelevanceScorer:
    @staticmethod
    def score(m: MatchInfo, release_order: int) -> tuple[int, float, int, int]:
        return (m.hit_type, -m.coverage, -m.hit_count, release_order)
