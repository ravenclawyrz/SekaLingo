"""查询解析：活用方向规则（问题4）与形态类通配符（问题5）。"""
from domain import query as Q
from domain.query_parser import ParseSettings, QueryParser


def _parser():
    return QueryParser(morpho=None, contractions=None)  # 无分析器：启发式路径（本身方向性）


def test_dictionary_form_expands_conjugations():
    # 基本形输入 → 输出全部活用形（基本形命中由 hit_type=0 排最前）
    p = _parser()
    plan = p.parse("に基づく", ParseSettings())
    texts = {f.text for f in plan.tokens[0].forms}
    assert "に基づく" in texts
    assert "に基づいて" in texts      # て形
    assert "に基づいた" in texts      # た形
    assert "に基づかない" in texts    # ない形


def test_conjugated_input_does_not_expand():
    # 活用形输入 → 不输出其它变形
    p = _parser()
    plan = p.parse("に基づいて", ParseSettings())
    texts = {f.text for f in plan.tokens[0].forms}
    assert "に基づいて" in texts
    assert "に基づく" not in texts
    assert "に基づいた" not in texts


def test_naiform_input_directional():
    p = _parser()
    plan = p.parse("聞いた", ParseSettings())
    texts = {f.text for f in plan.tokens[0].forms}
    assert "聞いた" in texts
    assert "聞く" not in texts


def test_bracket_tag_token():
    p = _parser()
    plan = p.parse("[Vて]", ParseSettings())
    assert len(plan.tokens) == 1
    f = plan.tokens[0].forms[0]
    assert f.text == "⟨Vて⟩"
    assert f.channel == Q.CHANNEL_TAG
    assert f.hit_type == Q.HIT_WILDCARD


def test_bracket_tag_in_pattern():
    # 〜を[Vて]〜 → 固定段「を」+ 标记段；首尾通配符不产生中间 gap（中间无通配符）
    p = _parser()
    plan = p.parse("〜を[Vて]〜", ParseSettings())
    assert len(plan.tokens) == 2
    assert plan.tokens[1].forms[0].text == "⟨Vて⟩"
    assert plan.gaps == [0]
    # 中间带通配符：gap 不限
    plan2 = p.parse("を〜[Vて]", ParseSettings())
    assert plan2.gaps == [-1]


def test_all_bracket_kinds():
    p = _parser()
    kinds = ("[Vて]", "[Vた]", "[Vない]", "[Vない形]", "[Vます]", "[Vます形]", "[Vば]", "[Vたら]", "[V基本]",
             "[V命令]", "[V意向]", "[V可能]", "[V受身]", "[V使役]",
             "[A]", "[A1]", "[A1く]", "[A1た]", "[A1ない]", "[A1語幹]", "[Aて]",
             "[A2]", "[A2に]", "[A2た]", "[A2ない]", "[N]", "[用て]", "[用連体]", "[用た]")
    for tag in kinds:
        plan = p.parse(tag, ParseSettings())
        assert plan.tokens[0].forms[0].channel == Q.CHANNEL_TAG, tag


def test_bracket_font_families():
    """括号三种字体：英文半角 [ ]、日文全角 ［ ］、中文 【 】，开闭可混用。"""
    p = _parser()
    for q in ("［Vて］たまらない", "【Vて】たまらない", "[Vて]たまらない",
              "［Vて]たまらない", "[Vて】たまらない"):
        plan = p.parse(q, ParseSettings())
        assert plan.tokens[0].forms[0].text == "⟨Vて⟩", q
        assert plan.tokens[1].forms[0].text == "たまらない", q


class _StubHomophones:
    """同音词典桩：とともに → 共に；そういえば → そう言えば。"""

    def __init__(self):
        self.data = {"とともに": ["共に"], "いえば": ["言えば"],
                     "とも": ["共"]}

    def lookup(self, kana):
        return self.data.get(kana, [])

    def expand(self, kana):
        out = []
        for key in sorted(self.data, key=len, reverse=True):
            if key in kana:
                for f in self.data[key]:
                    out.append(kana.replace(key, f))
        return list(dict.fromkeys(out))


def test_kana_kanji_expansion_switch():
    """假名↔汉字表记互通是独立开关（与容错级别无关）：
    开启时按语料读音词典扩展汉字表记（回到原文通道，间距验证可正常工作）。"""
    p = QueryParser(morpho=None, contractions=None, homophones=_StubHomophones())
    # 关闭：不扩展（假名严格假名）
    plan = p.parse("[N]とともに", ParseSettings(kana_kanji_enabled=False))
    texts = {f.text for f in plan.tokens[1].forms}
    assert "共に" not in texts and "と共に" not in texts, "开关关闭时不得扩展汉字表记"
    # 开启：扩展（そういえば → そう言えば 子串替换，作用于整段）
    plan = p.parse("そういえばいい", ParseSettings(kana_kanji_enabled=True))
    texts = {f.text for f in plan.tokens[0].forms}
    assert "そう言えばいい" in texts, "开关开启时应扩展语料汉字表记"
    # 默认开启
    plan = p.parse("そういえばいい", ParseSettings())
    texts = {f.text for f in plan.tokens[0].forms}
    assert "そう言えばいい" in texts


def test_parser_keeps_round_parens_literal():
    """搜索框为字面查询：小括号不在此剥除（仅清单「实际查询」走 entry_variants）。
    规范化仅统一全/半角（→半角），括号本身按字面保留。"""
    p = _parser()
    plan = p.parse("〜（よ）うが", ParseSettings())
    assert plan.tokens[0].forms[0].text == "(よ)うが"


def test_entry_variants_round_paren_fonts():
    """清单变体拆分支持小括号三种字体：半角 ( )、全角 （ ）、日文 ｟ ｠，开闭可混用。"""
    from domain.checklist import entry_variants
    for expr in ("〜（よ）うが", "〜(よ)うが", "〜｟よ｠うが", "〜（よ)うが"):
        assert entry_variants(expr) == ["〜ようが"], expr
    # 斜线并列 + 括号共存
    assert entry_variants("[V基本]ことになっている/[Vない形]ことになっている") == \
        ["[V基本]ことになっている", "[Vない形]ことになっている"]


def test_bracket_inside_text():
    # 标记与普通文本相邻（无通配符）：gap=0 紧邻约束
    p = _parser()
    plan = p.parse("を[Vた]", ParseSettings())
    assert len(plan.tokens) == 2
    assert plan.gaps == [0]


def test_tilde_family_normalization():
    """中文～、日文〜、英文~ 均视为通配符符号。"""
    from domain.query_parser import QueryParser
    from infra.dictionaries import ContractionDictionary
    from pathlib import Path
    p = QueryParser(morpho=None,
                    contractions=ContractionDictionary(
                        Path(__file__).resolve().parent.parent.parent
                        / "resources" / "contractions.json"))
    for q in ("～を～にして", "〜を〜にして", "~を~にして"):
        plan = p.parse(q, ParseSettings())
        assert len(plan.tokens) == 2, q
        assert plan.gaps == [-1], q
    # 全为波浪号（任意字形）→ 输入无效
    for q in ("～～", "~~", "〜〜"):
        try:
            p.parse(q, ParseSettings())
            assert False, q
        except Exception:
            pass
