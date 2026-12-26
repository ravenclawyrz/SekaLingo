"""活用形扩展（FR-2）：规则表生成 + 词尾口语缩约形。

优先使用形态素分析器（UniDic 活用型字段）；分析器缺失时对词典形输入做启发式分类兜底。
"""
from __future__ import annotations

from .interfaces import IMorphoAnalyzer

# ---------------- 活用规则表 ----------------
# 五段动词：按词尾分组 → (ます, て, た, ない, ば, 命令, 意向, 可能, 受身, 使役)
_GODAN = {
    "う": ("い", "って", "った", "わない", "えば", "え", "おう", "える", "われる", "わせる"),
    "つ": ("ち", "って", "った", "たない", "てば", "て", "とう", "てる", "たれる", "たせる"),
    "る": ("り", "って", "った", "らない", "れば", "れ", "ろう", "れる", "られる", "らせる"),
    "く": ("き", "いて", "いた", "かない", "けば", "け", "こう", "ける", "かれる", "かせる"),
    "ぐ": ("ぎ", "いで", "いだ", "がない", "げば", "げ", "ごう", "げる", "がれる", "がせる"),
    "す": ("し", "して", "した", "さない", "せば", "せ", "そう", "せる", "される", "させる"),
    "む": ("み", "んで", "んだ", "まない", "めば", "め", "もう", "める", "まれる", "ませる"),
    "ぶ": ("び", "んで", "んだ", "ばない", "べば", "べ", "ぼう", "べる", "ばれる", "ばせる"),
    "ぬ": ("に", "んで", "んだ", "なない", "ねば", "ね", "のう", "ねる", "なれる", "なせる"),
}

# 一段动词：词干 + 后缀
_ICHIDAN = ("", "て", "た", "ない", "れば", "ろ", "よう", "られる", "られる", "させる")

_SAHEN = ("し", "して", "した", "しない", "すれば", "しろ", "しよう", "できる", "される", "させる")
_KAHEN_KANA = ("き", "きて", "きた", "こない", "くれば", "こい", "こよう", "こられる", "こられる", "こさせる")
_KAHEN_KANJI = ("", "て", "た", "ない", "れば", "い", "よう", "られる", "られる", "させる")

# 形容词（高い → 高+）：く, くて, かった, くない, ければ, さ（名词化派生）
_ADJ = ("く", "くて", "かった", "くない", "ければ", "さ")

# 形容动词（词干 + ）：だ, な, に, で, だった, ではない
_NA = ("だ", "な", "に", "で", "だった", "ではない")

# 词尾音便缩约（FR-2 的口语缩约部分）；跨词/表达级缩约（とく、ちゃう、なきゃ、
# じゃ 等）统一由 FR-16 的 contractions.json 处理，避免命中类型冲突
_COLLOQUIAL = (
    ("ている", "てる"),
    ("ていく", "てく"),
)


def _is_hira(ch: str) -> bool:
    return 0x3041 <= ord(ch) <= 0x309F


_I_DAN = "いきしちにひみりぎじぢびぴ"
_E_DAN = "えけせてねへめれげぜでべぺ"


class ConjugationExpander:
    """活用形扩展器（对应设计 6.2 conjugation.py）。"""

    def __init__(self, analyzer: IMorphoAnalyzer | None = None):
        self.analyzer = analyzer

    def expand_lemma(self, lemma: str, conj_type: str) -> set[str]:
        """按词元与活用型生成全部活用形（供解析器带前缀组合）。"""
        return self._expand_from_base(lemma, conj_type)

    def expand(self, form: str) -> set[str]:
        """对输入词形做活用形扩展，返回词形集合（不含输入本身）。"""
        out: set[str] = set()
        if self.analyzer is not None:
            for m in self.analyzer.analyze(form):
                if not m.conj_type:
                    continue
                base = m.lemma if m.lemma != "*" else m.surface
                out |= self._expand_from_base(base, m.conj_type)
        out |= self._expand_from_input(form)  # 词典形启发式兜底
        out.discard(form)
        return out

    # ---------- 基于活用型（UniDic）的生成 ----------

    def _expand_from_base(self, base: str, conj_type: str) -> set[str]:
        t = conj_type
        if t.startswith("五段"):
            return self._godan(base)
        if t.startswith(("上一段", "下一段")):
            return self._ichidan(base)
        if "サ行" in t or t.startswith("サ"):
            return self._sahen(base)
        if "カ行" in t or t.startswith("カ"):
            return self._kahen(base)
        if t.startswith("形容詞") or t.startswith("形容词"):
            return self._adjective(base)
        if t.startswith(("形状詞", "形容動詞", "形状词", "形容动词")):
            return self._na(base)
        return set()

    # ---------- 基于输入形式的启发式（分析器缺失兜底） ----------

    def _expand_from_input(self, form: str) -> set[str]:
        if not form or len(form) < 2:
            return set()
        if form in ("する",):
            return self._sahen("する")
        if form in ("くる", "来る"):
            return self._kahen(form)
        if form.endswith("する") and len(form) > 2:
            return {form[:-2] + s for s in self._sahen("する")}
        if form.endswith("る") and _is_hira(form[-2]):
            prev = form[-2]
            if prev in _I_DAN + _E_DAN:              # 一段：食べる/見る/起きる
                return self._ichidan(form)
            return self._godan(form)                 # 五段る：終わる/帰る
        if form[-1] in _GODAN and _is_hira(form[-1]):
            return self._godan(form)
        if form.endswith("い") and len(form) >= 2:
            return self._adjective(form)             # 形容词词典形：高い（含汉字词干）
        if form.endswith("だ"):
            return self._na(form)
        return set()

    # ---------- 各词类生成 ----------

    def _godan(self, base: str) -> set[str]:
        stem, end = base[:-1], base[-1]
        if end not in _GODAN:
            return set()
        m, te, ta, nai, ba, imp, vol, pot, pas, cau = _GODAN[end]
        if base == "行く":  # 促音便例外：行って/行った（其余仍按 く 行规则）
            te, ta = "って", "った"
        return {
            stem + m + "ます", stem + te, stem + ta, stem + nai, stem + ba,
            stem + imp, stem + vol, stem + pot, stem + pas, stem + cau,
            stem + cau + "られる",  # 使役受身
        }

    def _ichidan(self, base: str) -> set[str]:
        stem = base[:-1]
        m, te, ta, nai, ba, imp, vol, pot, pas, cau = _ICHIDAN
        return {
            stem + m + "ます", stem + te, stem + ta, stem + nai, stem + ba,
            stem + imp, stem + vol, stem + pot, stem + pas, stem + cau,
            stem + cau + "られる",
        }

    def _sahen(self, base: str) -> set[str]:
        stem = base[:-2]
        m, te, ta, nai, ba, imp, vol, pot, pas, cau = _SAHEN
        return {
            stem + m + "ます", stem + te, stem + ta, stem + nai, stem + ba,
            stem + imp, stem + vol, stem + pot, stem + pas, stem + cau,
            stem + cau + "られる",
        }

    def _kahen(self, base: str) -> set[str]:
        if base == "くる":
            stem, suf = "", _KAHEN_KANA
        else:
            stem, suf = base[:-1], _KAHEN_KANJI  # 来る → 词干「来」+ 汉字词干后缀
        m, te, ta, nai, ba, imp, vol, pot, pas, cau = suf
        return {
            stem + m + "ます", stem + te, stem + ta, stem + nai, stem + ba,
            stem + imp, stem + vol, stem + pot, stem + pas, stem + cau,
        }

    def _adjective(self, base: str) -> set[str]:
        stem = base[:-1]
        m, te, ta, nai, ba, sa = _ADJ
        return {
            stem + m, stem + m + "て", stem + ta, stem + nai, stem + ba,
            stem + sa,            # 名词化派生：高い→高さ（FR-2 边界规则）
            stem + m + "ない",    # 高くない（くない 已含，冗余无害）
        }

    def _na(self, base: str) -> set[str]:
        stem = base[:-1]
        return {stem + s for s in _NA}

    # ---------- 词尾口语缩约形 ----------

    def colloquial(self, forms: set[str]) -> set[str]:
        """词尾音便缩约：〜ている→〜てる 等（FR-2）。"""
        out: set[str] = set()
        for f in forms:
            for full, short in _COLLOQUIAL:
                if full in f:
                    out.add(f.replace(full, short))
        return out
