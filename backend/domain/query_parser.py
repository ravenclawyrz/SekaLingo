"""查询解析管线（FR-1/2/3/4/13/15/16，对应设计 6.2 query_parser.py 与 10.1）。

管线：规范化 → 通配符/形态标记拆分 → 活用形扩展（方向规则）→ 口语缩约等价
→ 读音归一化 → 容错扩展 → QueryPlan。

形态类通配符（通道3 标记）：[Vて] [Vた] [Vない] [Vます] [Vば] [V基本] [A1]，
精确匹配对应形态的活用词区间（区别于字面假名，如 [Vた] 不会命中 たまらない 的 た）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import query as Q
from .conjugation import ConjugationExpander
from .contraction import ContractionExpander
from .interfaces import IContractionDictionary, IMorphoAnalyzer
from .normalizer import TextNormalizer

GAP_UNLIMITED = -1

# 形态标记括号：英文半角 [ ]、日文全角 ［ ］（U+FF3B/FF3D）、中文 【 】（U+3010/3011）
# 开闭括号任意混用均可识别（输入法切换导致的半/全角混排不算错误）
_BRACKET = re.compile(
    r"[\[［【](Vて|Vた|Vない|Vない形|Vます|Vます形|Vば|Vたら|Vたり|V基本|V連体|V命令|V意向|V可能|V受身|V使役受身|V使役"
    r"|A1|A1く|A1た|A1ない|A1語幹|Aて|A2|A2に|A2た|A2ない|A|A連体|Aたら|Aば|N|用て|用連体|用た)[\]］】]")
# 波浪号家族（中文～、日文〜、英文~、数学∼）：统一归一化为当前通配符符号
_TILDE_FAMILY = re.compile(r"[~～〜∼]")
_TAG_TEXT = {"Vて": "⟨Vて⟩", "Vた": "⟨Vた⟩", "Vない": "⟨Vない⟩",
             "Vない形": "⟨Vない形⟩", "Vます": "⟨Vます⟩",
             "Vます形": "⟨Vます形⟩", "Vば": "⟨Vば⟩", "Vたら": "⟨Vたら⟩", "Vたり": "⟨Vたり⟩",
             "V基本": "⟨V基本⟩",
             "V連体": "⟨V連体⟩",
             "V命令": "⟨V命令⟩", "V意向": "⟨V意向⟩", "V可能": "⟨V可能⟩", "V受身": "⟨V受身⟩",
             "V使役受身": "⟨V使役受身⟩", "V使役": "⟨V使役⟩",
             "A1": "⟨A1⟩", "A1く": "⟨A1く⟩", "A1た": "⟨A1た⟩", "A1ない": "⟨A1ない⟩",
             "A1語幹": "⟨A1語幹⟩", "Aて": "⟨Aて⟩", "A2": "⟨A2⟩", "A2に": "⟨A2に⟩",
             "A2た": "⟨A2た⟩", "A2ない": "⟨A2ない⟩",
             "A": "⟨A⟩", "A連体": "⟨A連体⟩", "Aたら": "⟨Aたら⟩", "Aば": "⟨Aば⟩",
             "N": "⟨N⟩",
             "用て": "⟨用て⟩", "用連体": "⟨用連体⟩", "用た": "⟨用た⟩"}


class InputError(ValueError):
    """输入校验失败（映射为 HTTP 400 code=input_invalid）。"""


@dataclass
class ParseSettings:
    tolerance: str = "weak"            # weak / medium / strong
    contraction_enabled: bool = True   # FR-16 默认开启
    kana_kanji_enabled: bool = True    # 假名↔汉字表记互通（同音词典，默认开启）
    wildcard_symbol: str = "〜"


class QueryParser:
    def __init__(self, morpho: IMorphoAnalyzer | None = None,
                 contractions: IContractionDictionary | None = None,
                 homophones=None, similar=None):
        self.morpho = morpho
        self.conjugation = ConjugationExpander(morpho)
        self.contraction = ContractionExpander(contractions)
        self.homophones = homophones      # 同音异义词词典（中/强容错，可空）
        self.similar = similar            # 相近词条词典（强容错，可空）

    def validate(self, raw: str, settings: ParseSettings) -> None:
        if not raw or not raw.strip():
            raise InputError("输入不能为空")
        if raw.strip(settings.wildcard_symbol + " ") == "":
            raise InputError("输入不能全为通配符")
        if len(raw) > 100:
            raise InputError("输入长度不能超过 100 字符")

    def parse(self, raw: str, settings: ParseSettings) -> Q.QueryPlan:
        # 波浪号家族统一归一化：中文～/日文〜/英文~ 均视为当前通配符符号
        raw = _TILDE_FAMILY.sub(settings.wildcard_symbol, raw)
        self.validate(raw, settings)
        segments = self._split(raw, settings.wildcard_symbol)
        tokens: list[Q.QueryToken] = []
        gaps: list[int] = []
        wildcard_pending = False
        for text, fixed, is_tag in segments:
            if not fixed:
                wildcard_pending = True
                continue
            if tokens:
                gaps.append(GAP_UNLIMITED if wildcard_pending else 0)
            tokens.append(self._build_token(text, settings, is_tag=is_tag))
            wildcard_pending = False
        return Q.QueryPlan(tokens=tokens, gaps=gaps)

    # ---------- 内部步骤 ----------

    def _split(self, raw: str, symbol: str) -> list[tuple[str, bool, bool]]:
        """按通配符符号与形态标记拆分；空固定段忽略。

        返回 [(text, fixed, is_tag)]，is_tag 段为 [Vて] 等形态类通配符。
        """
        parts = raw.split(symbol)
        out: list[tuple[str, bool, bool]] = []
        for i, p in enumerate(parts):
            if i > 0:
                out.append(("", False, False))
            for sub in self._split_brackets(p):
                out.append(sub)
        return out

    @staticmethod
    def _split_brackets(p: str) -> list[tuple[str, bool, bool]]:
        segs: list[tuple[str, bool, bool]] = []
        pos = 0
        for m in _BRACKET.finditer(p):
            text = p[pos:m.start()].strip()
            if text:
                segs.append((text, True, False))
            segs.append((_TAG_TEXT[m.group(1)], True, True))
            pos = m.end()
        text = p[pos:].strip()
        if text:
            segs.append((text, True, False))
        return segs

    def _build_token(self, text: str, settings: ParseSettings, is_tag: bool = False) -> Q.QueryToken:
        token = Q.QueryToken()
        if is_tag:
            # 形态类通配符：通道3 单标记精确匹配（不参与任何扩展）
            token.forms = [Q.QueryForm(text=text, channel=Q.CHANNEL_TAG,
                                       hit_type=Q.HIT_WILDCARD)]
            return token
        seg = TextNormalizer.normalize(text)
        forms: dict[tuple[str, int], int] = {}  # (text, channel) -> 最优 hit_type

        def add(f: str, channel: int, hit_type: int) -> None:
            if not f:
                return
            key = (f, channel)
            if key not in forms or hit_type < forms[key]:
                forms[key] = hit_type

        def add_routed(f: str, hit_type: int) -> None:
            """按词形书写决定检索通道：含汉字/片假名 → 原文通道；纯平假名 → 双通道。"""
            hira = TextNormalizer.to_hiragana(f)
            if hira == f:  # 纯平假名
                add(f, Q.CHANNEL_RAW, hit_type)                        # 假名书写形式
                add(f, Q.CHANNEL_READING, max(hit_type, Q.HIT_READING))  # 同读音汉字写法
            else:
                add(f, Q.CHANNEL_RAW, hit_type)

        # 1) 书写形式
        add_routed(seg, Q.HIT_EXACT)
        # 2) 活用形扩展（FR-2，方向规则）：
        #    输入为基本形（终止形）→ 展开全部活用形（基本形命中仍因 hit_type=0 排最前）；
        #    输入为活用形（て形/た形等）→ 不展开其它变形，只匹配该形式本身。
        #    分析器可用时按段尾活用词的形态判定；不可用时启发式只对词典形展开（本身即方向性）。
        conj = set()
        if self.morpho is not None and getattr(self.morpho, "available", True):
            inflectables = [m for m in self.morpho.analyze(seg)
                            if m.conj_type and m.conj_type != "*"]
            last = inflectables[-1] if inflectables else None
            if last is not None and (("終止形" in (last.conj_form or ""))
                                     or last.surface == last.lemma):
                # 带前缀展开：只展开段尾活用词，且生成的活用形保留段前缀
                # （つつある → つつあった，而不是裸的 あった，避免无关命中）
                prefix = seg[:last.start]
                base_forms = self.conjugation.expand_lemma(last.lemma, last.conj_type)
                conj = {prefix + f for f in base_forms}
                conj.discard(seg)
                conj |= self.conjugation.colloquial({seg} | conj)
        else:
            # 分析器不可用：启发式只对词典形展开（本身即方向性，且自带前缀）
            conj = self.conjugation.expand(seg)
            conj |= self.conjugation.colloquial({seg} | conj)
        for f in conj:
            add_routed(f, Q.HIT_CONJUGATION)
        # 3) 口语缩约等价扩展（FR-16，默认开启，双向）
        if settings.contraction_enabled:
            snapshot = list(forms.items())
            for (f, ch), t in snapshot:
                for v in self.contraction.expand(f):
                    if ch == Q.CHANNEL_RAW:
                        add_routed(v, max(t, Q.HIT_CONTRACTION))
                    else:
                        add(v, Q.CHANNEL_READING, max(t, Q.HIT_CONTRACTION))
        # 4) 读音归一化（FR-3）：为所有词形追加读音通道词形。
        #    读音通道命中一律不低于 HIT_READING（3），不得与原文精确命中同级，
        #    否则会压住中/强容错的汉字候选形（如 とともに 的读音命中会
        #    抢占 と共に 的原文命中，导致带标记查询漏掉汉字写法行）
        if self.morpho is not None:
            snapshot = list(forms.items())
            for (f, ch), t in snapshot:
                reading = self.morpho.reading_text(f)
                if reading and reading != f:
                    add(TextNormalizer.to_hiragana(reading), Q.CHANNEL_READING,
                        max(t, Q.HIT_READING))
        # 4b) 假名 → 汉字表记扩展（独立开关，默认开启，不依赖分析器与容错级别）：
        #     按读音查语料同音词典（整段命中或子串替换），生成原文通道的汉字
        #     候选形（如 そういえば→そう言えば、とともに→と共に），取最高频
        #     前 2 个。命中原文通道后坐标可参与间距验证：そう言えばいい 正确
        #     命中，仅有 そう言えば 的行被间距约束正确拒绝。
        if settings.kana_kanji_enabled and self.homophones is not None:
            kana = TextNormalizer.to_hiragana(seg)
            cands = list(self.homophones.lookup(kana))
            if not cands:
                cands = self.homophones.expand(kana)
            for cand in cands[:2]:
                if cand != seg:
                    add(cand, Q.CHANNEL_RAW, Q.HIT_READING)
        # 5) 容错扩展（FR-13）
        if settings.tolerance in ("medium", "strong"):
            for (f, ch), t in list(forms.items()):
                for v in self._spelling_variants(f):
                    add(v, ch, t)
        if settings.tolerance == "strong" and self.similar is not None:
            for cand in self.similar.lookup(TextNormalizer.to_hiragana(seg)):
                add_routed(cand, Q.HIT_READING)
        token.forms = [Q.QueryForm(text=f, channel=ch, hit_type=t)
                       for (f, ch), t in forms.items()]
        return token

    @staticmethod
    def _spelling_variants(f: str) -> list[str]:
        """轻微书写差异容忍（FR-13 中级）：促音/长音符/拗音变体。"""
        out = [f.replace("っ", ""), f.replace("ー", "")]
        trans = str.maketrans("ゃゅょ", "やゆよ")
        out.append(f.translate(trans))
        return [v for v in out if v != f]
