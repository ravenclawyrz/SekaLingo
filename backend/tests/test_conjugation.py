"""ConjugationExpander 单元测试（FR-2，规则表兜底路径）。"""
from domain.conjugation import ConjugationExpander

exp = ConjugationExpander(None)  # 无分析器：词典形启发式路径


def _forms(base):
    return exp.expand(base)


def test_ichidan():
    f = _forms("食べる")
    assert "食べた" in f and "食べない" in f and "食べて" in f and "食べます" in f


def test_godan_u():
    f = _forms("言う")
    assert "言った" in f and "言わない" in f and "言って" in f


def test_godan_mu():
    f = _forms("飲む")
    assert "飲んだ" in f and "飲まない" in f and "飲んで" in f


def test_godan_ku():
    f = _forms("行く")
    assert "行った" in f and "行かない" in f


def test_suru_compound():
    f = _forms("勉強する")
    assert "勉強した" in f and "勉強しない" in f and "勉強して" in f


def test_kuru():
    f = _forms("来る")
    assert "来た" in f and "来ない" in f


def test_adjective():
    f = _forms("高い")
    assert "高くない" in f and "高かった" in f and "高さ" in f  # 名词化派生


def test_colloquial():
    # 词尾音便（FR-2）：ている→てる；表达级缩约（とく 等）由 FR-16 缩约词典负责
    f = exp.colloquial({"食べている"})
    assert "食べてる" in f
    from pathlib import Path
    from infra.dictionaries import ContractionDictionary
    d = ContractionDictionary(Path(__file__).resolve().parent.parent.parent
                              / "resources" / "contractions.json")
    assert "行っとく" in d.lookup("行っておく")
