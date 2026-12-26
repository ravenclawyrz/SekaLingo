"""文本规范化（FR-3：全半角统一、平片假名互转、长音符容忍）。"""
from __future__ import annotations

import unicodedata

_HIRA_START = 0x3041  # ぁ
_KATA_START = 0x30A1  # ァ
_KATA_END = 0x30F6    # ヶ


def _kata_to_hira(text: str) -> str:
    out = []
    for ch in text:
        c = ord(ch)
        if _KATA_START <= c <= _KATA_END:
            out.append(chr(c - _KATA_START + _HIRA_START))
        else:
            out.append(ch)
    return "".join(out)


def _hira_to_kata(text: str) -> str:
    out = []
    for ch in text:
        c = ord(ch)
        if _HIRA_START <= c <= _HIRA_START + (_KATA_END - _KATA_START):
            out.append(chr(c - _HIRA_START + _KATA_START))
        else:
            out.append(ch)
    return "".join(out)


class TextNormalizer:
    """规范化工具（对应设计 6.2 normalizer.py）。

    注意：normalize 使用 NFKC（全角→半角等），对剧情文本几乎都是 1:1 字符映射，
    位置可保持；若某行长度变化，导入器会回退为原文（见 importer.py）。
    """

    @staticmethod
    def normalize(text: str) -> str:
        return unicodedata.normalize("NFKC", text)

    @staticmethod
    def to_hiragana(text: str) -> str:
        return _kata_to_hira(text)

    @staticmethod
    def to_katakana(text: str) -> str:
        return _hira_to_kata(text)

    @staticmethod
    def tolerate_choon(text: str) -> str:
        """长音符（ー）容忍变体：去掉长音符（FR-3 始终生效的容忍规则）。"""
        return text.replace("ー", "")
