"""形态素分析适配（对应设计 6.3 analysis.py）。

fugashi（MeCab + UniDic）为可选依赖：安装后提供活用型/读音，支撑活用形扩展与读音通道；
未安装时自动降级（仅子串 + 缩约等价 + 通配仍可用），不抛异常。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.interfaces import IMorphoAnalyzer, Morpho  # noqa: E402


def _align_offsets(morphos: list[Morpho], text: str) -> list[Morpho]:
    """按原文顺序搜索对齐每个词的偏移。

    fugashi 的逐词偏移累加在个别字符上会漂移（曾导致形态标记整体错位一格，
    使 [Vない]ずにはいられない 等组合查询漏匹配），此处强制用 surface 在原文中
    顺序查找真实位置。
    """
    pos = 0
    for m in morphos:
        idx = text.find(m.surface, pos)
        if idx < 0:
            continue
        m.start = idx
        m.end = idx + len(m.surface)
        pos = m.end
    return morphos


class FugashiAnalyzer(IMorphoAnalyzer):
    def __init__(self):
        self.tagger = None
        try:
            import fugashi  # type: ignore
            self.tagger = fugashi.Tagger()
        except Exception:
            self.tagger = None

    @property
    def available(self) -> bool:
        return self.tagger is not None

    def analyze(self, text: str) -> list[Morpho]:
        if not self.tagger:
            return []
        out: list[Morpho] = []
        try:
            words = self.tagger(text)
        except Exception:
            return []
        offset = 0
        for w in words:
            f = w.feature
            lemma = (getattr(f, "lemma", None) or getattr(f, "gokei", None)
                     or getattr(f, "lemma_reading", None) or w.surface)
            reading = (getattr(f, "kana", None) or getattr(f, "pron", None)
                       or getattr(f, "lemma_reading", None) or w.surface)
            conj = getattr(f, "cType", None) or getattr(f, "conj_type", None) or ""
            conj_form = getattr(f, "cForm", None) or getattr(f, "conj_form", None) or ""
            pos = getattr(f, "pos1", None) or ""
            out.append(Morpho(surface=w.surface, lemma=lemma or w.surface,
                              reading=reading or w.surface, pos=pos,
                              conj_type=conj, conj_form=conj_form,
                              start=offset, end=offset + len(w.surface)))
            offset += len(w.surface)
        _align_offsets(out, text)
        return out

    # ---------- 批量解析（构建期提速） ----------

    BATCH_SEP = ""  # 私用区字符：MeCab 视为单字节点，作行分隔哨兵

    def analyze_batch(self, texts: list[str]) -> list[list[Morpho]]:
        """多行拼接后一次调用分析器（摊薄 Python↔C 往返开销），按哨兵切回各行。

        返回与 texts 等长的列表，每个 Morpho 的 start/end 为行内偏移。
        """
        if not self.tagger or not texts:
            return [[] for _ in texts]
        joined = self.BATCH_SEP.join(texts)
        try:
            nodes = self.tagger.parseToNodeList(joined)
        except Exception:
            return [[] for _ in texts]
        results: list[list[Morpho]] = [[] for _ in texts]
        li = 0
        offset = 0
        for node in nodes:
            s = node.surface
            if s == self.BATCH_SEP:
                li += 1
                offset = 0
                continue
            if not s or li >= len(results):
                continue
            f = node.feature
            lemma = (getattr(f, "lemma", None) or getattr(f, "gokei", None)
                     or getattr(f, "lemma_reading", None) or s)
            reading = (getattr(f, "kana", None) or getattr(f, "pron", None)
                       or getattr(f, "lemma_reading", None) or s)
            conj = getattr(f, "cType", None) or getattr(f, "conj_type", None) or ""
            conj_form = getattr(f, "cForm", None) or getattr(f, "conj_form", None) or ""
            pos = getattr(f, "pos1", None) or ""
            results[li].append(Morpho(surface=s, lemma=lemma or s, reading=reading or s,
                                      pos=pos, conj_type=conj, conj_form=conj_form,
                                      start=offset, end=offset + len(s)))
            offset += len(s)
        out = []
        for ms, t in zip(results, texts):
            if "".join(m.surface for m in ms) == t:
                out.append(_align_offsets(ms, t))
            else:
                # 哨兵被 MeCab 并入相邻词元导致错行：该行单独重析兜底
                out.append(_align_offsets(self.analyze(t), t))
        return out

    def reading_text(self, text: str) -> str:
        """整句读音串（通道2 文本；UniDic 读音为片假名，调用方需转平假名）。"""
        if not self.tagger:
            return ""
        parts = []
        for m in self.analyze(text):
            r = m.reading if m.reading and m.reading != "*" else m.surface
            parts.append(r)
        return "".join(parts)
