"""领域层接口定义（依赖倒置：infra 实现这些接口）。"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


class Morpho:
    """形态素解析结果（对应《软件设计模型》3.1 domain 包类图 Morpho）。

    start/end 为该词在输入文本中的字符偏移（构建形态标记通道用）。
    """

    __slots__ = ("surface", "lemma", "reading", "pos", "conj_type", "conj_form",
                 "start", "end")

    def __init__(self, surface: str = "", lemma: str = "", reading: str = "",
                 pos: str = "", conj_type: str = "", conj_form: str = "",
                 start: int = 0, end: int = 0):
        self.surface = surface
        self.lemma = lemma or surface
        self.reading = reading or surface
        self.pos = pos
        self.conj_type = conj_type
        self.conj_form = conj_form
        self.start = start
        self.end = end


@runtime_checkable
class IMorphoAnalyzer(Protocol):
    """形态素分析器接口（FugashiAnalyzer 实现，缺失时可用空实现降级）。"""

    def analyze(self, text: str) -> list[Morpho]: ...

    def reading_text(self, text: str) -> str: ...


@runtime_checkable
class IContractionDictionary(Protocol):
    """口语缩约等价词典接口（ContractionDictionary 实现，规则表数据驱动）。"""

    def lookup(self, form: str) -> list[str]: ...
