"""查询模型（QueryExpression/WildcardPattern/QueryToken/QueryPlan，对应设计 6.2 query.py）。"""
from __future__ import annotations

from dataclasses import dataclass, field

# 命中形式层级（FR-7 五层规则，数值越小相关度越高）
HIT_EXACT = 0          # 书写形式完全命中
HIT_CONJUGATION = 1    # 活用变形/派生命中
HIT_CONTRACTION = 2    # 口语缩约等价命中
HIT_READING = 3        # 读音归一化命中
HIT_WILDCARD = 4       # 通配分隔命中（保留层级，当前实现由覆盖率体现）

CHANNEL_RAW = 1        # 通道1：规范化原文
CHANNEL_READING = 2    # 通道2：全假名读音
CHANNEL_TAG = 3        # 通道3：形态标记（[Vて][Vた][Vない][Vます][Vば][V基本][A1]）


@dataclass
class QueryExpression:
    raw: str
    normalized: str


@dataclass
class Segment:
    text: str
    fixed: bool          # False 表示通配段


@dataclass
class WildcardPattern:
    segments: list[Segment]
    symbol: str


@dataclass
class QueryForm:
    """单个检索词形：在哪条索引通道上检索、命中后记为何种形式。"""
    text: str
    channel: int
    hit_type: int


@dataclass
class QueryToken:
    forms: list[QueryForm] = field(default_factory=list)


@dataclass
class QueryPlan:
    tokens: list[QueryToken]
    gaps: list[int]      # 相邻 token 间最大间距：-1 不限（同句内），0 相邻紧接
