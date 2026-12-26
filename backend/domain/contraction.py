"""口语缩约等价扩展（FR-16）：双向子串替换，数据驱动规则表。"""
from __future__ import annotations

from .interfaces import IContractionDictionary


class ContractionExpander:
    """缩约等价扩展器（对应设计 6.2 contraction.py）。"""

    def __init__(self, dictionary: IContractionDictionary | None):
        self.dictionary = dictionary

    def expand(self, form: str) -> set[str]:
        """返回 form 的所有缩约等价变体（不含自身）。"""
        if self.dictionary is None:
            return set()
        return set(self.dictionary.lookup(form))

    def expand_all(self, forms: set[str]) -> set[str]:
        out: set[str] = set()
        for f in forms:
            out |= self.expand(f)
        return out - forms
