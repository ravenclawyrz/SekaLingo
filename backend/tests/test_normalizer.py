"""TextNormalizer 单元测试（FR-3）。"""
from domain.normalizer import TextNormalizer as N


def test_nfkc_fullwidth_to_halfwidth():
    assert N.normalize("ＡＢＣ") == "ABC"
    assert N.normalize("１２３") == "123"


def test_kata_to_hira():
    assert N.to_hiragana("タベル") == "たべる"
    assert N.to_hiragana("ミク") == "みく"


def test_hira_to_kata():
    assert N.to_katakana("みく") == "ミク"


def test_choon_tolerance():
    assert N.tolerate_choon("スーパー") == "スパ"
