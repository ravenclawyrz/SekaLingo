"""真实语料回归测试：覆盖本会话中发现过的每一类 bug。

依赖 data/ 下的真实剧情数据（WSL 为 ~/.local/share/pjsk-search/），
数据未就绪时自动跳过。每次改动后必须全绿。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.container import create_container  # noqa: E402
from app.search_service import SortSpec  # noqa: E402


@pytest.fixture(scope="module")
def c():
    container = create_container()
    if container.startup_service.verify()["state"] != "ready":
        pytest.skip("真实剧情数据未就绪，跳过回归测试")
    return container


def _texts(r):
    return [i["textRaw"] for i in r["items"]]


def _s(c):
    """回归测试用设置：与用户持久化设置隔离（相关度平局方向固定「早在前」）。"""
    st = c.settings_service.all()
    st["tiebreak_release_order"] = "asc"
    return st


def _spans(r):
    return [(i["textRaw"][a:b]) for i in r["items"]
            for a, b in (i.get("hitSpans") or []) if a >= 0]


# ---------- FR-16 缩约等价 ----------

def test_contraction_bidirectional(c):
    r = c.search_service.search("ばかりではない", c.settings_service.all(), page_size=50)
    texts = _texts(r)
    assert any("ばかりじゃない" in t for t in texts), "查ではない应命中じゃない"
    assert any("不穏な予感" in (i["source"].get("episodeTitle") or "")
               for i in r["items"]), "应包含 event 057 不穏な予感"
    # 反向：缩约等价命中（type 2）排在书写命中（type 0）之后——语料增长后
    # 书写命中数远超单页容量（实测 ではない 首现于第 5 页），逐页扫描到第 8 页
    s = _s(c)
    found = False
    for page in range(1, 9):
        r2 = c.search_service.search("じゃない", s, page_size=500, page=page)
        if any("ではない" in t for t in _texts(r2)):
            found = True
            break
    assert found, "反向缩约等价应命中（书写命中之后）"


# ---------- 活用方向规则 ----------

def test_directional_conjugation(c):
    s = _s(c)
    r = c.search_service.search("に基づく", s, page_size=30)
    assert any("に基づいて" in t for t in _texts(r)), "基本形输入应命中て形"
    r2 = c.search_service.search("に基づいて", s, page_size=30)
    texts2 = _texts(r2)
    assert not any("に基づいた" in t or "に基づく。" in t for t in texts2), \
        "活用形输入不应展开其它变形"


# ---------- 形态分析偏移对齐（曾导致漏匹配的 bug） ----------

def test_offset_alignment_zu_ni(c):
    r = c.search_service.search("[Vない]ずにはいられない",
                                c.settings_service.all(), page_size=5)
    assert r["total"] >= 1, "偏移对齐回归：应命中 やり返さずにはいられない"
    assert any("やり返さずにはいられない" in t for t in _texts(r))


def test_vnai_stem_vs_form(c):
    s = _s(c)
    # [Vない] = 未然形词干（不含ない/ず）
    r = c.search_service.search("[Vない]ずに", s, page_size=5)
    stem_spans = _spans(r)
    assert stem_spans and all(not sp.endswith(("ない", "ず", "ぬ", "ん"))
                              for sp in stem_spans), f"未然形词干区间异常: {stem_spans[:3]}"
    # [Vない形] = 未然形+ない 整段
    r2 = c.search_service.search("[Vない形]", s, page_size=5)
    form_spans = _spans(r2)
    assert form_spans and any(sp.endswith("ない") for sp in form_spans), \
        f"ない形整段区间异常: {form_spans[:3]}"


# ---------- 用言て形组合 ----------

def test_youte_tamaranai(c):
    r = c.search_service.search("[用て]たまらない", c.settings_service.all(),
                                page_size=50)
    texts = _texts(r)
    assert any("欲しくてたまらない" in t for t in texts)
    assert any("嬉しくてたまらない" in t for t in texts)


# ---------- 读音通道误收回归 ----------

def test_vba_ii_no_false_positive(c):
    """读音通道误收回归：そういえば 中的 言えば 不得单独构成 [Vば]いい 命中
    （若行内另有 来ればいい 等正当命中则允许）。"""
    r = c.search_service.search("[Vば]いい", c.settings_service.all(), page_size=200)
    for i in r["items"]:
        t = i["textRaw"]
        for a, b in (i.get("hitSpans") or []):
            if a >= 0 and t[a:b] == "いえば":
                assert t[b:b + 2] == "いい", \
                    f"そういえば 的 いえば 不得单独命中：{t[:40]}"


# ---------- 形态标记类 ----------

def test_vtara_tag(c):
    r = c.search_service.search("[Vたら]", c.settings_service.all(), page_size=5)
    assert r["total"] > 1000
    assert any(sp.endswith("たら") for sp in _spans(r))


def test_vba_excludes_tara(c):
    r = c.search_service.search("[Vば]", c.settings_service.all(), page_size=10)
    assert all(not sp.endswith("たら") for sp in _spans(r)), \
        "[Vば] 不应命中 たら 形"


def test_a2ni_tag(c):
    r = c.search_service.search("[A2に]", c.settings_service.all(), page_size=5)
    assert r["total"] > 1000
    assert any(sp.endswith("に") for sp in _spans(r))


def test_a2_ta_nai_tags(c):
    s = _s(c)
    r = c.search_service.search("[A2た]", s, page_size=50)
    assert any("静かだった" in t or "大変だった" in t for t in _texts(r))
    r2 = c.search_service.search("[A2ない]", s, page_size=50)
    assert r2["total"] > 0


def test_vmasu_form_tag(c):
    r = c.search_service.search("[Vます形]", c.settings_service.all(), page_size=5)
    assert any(sp.endswith("ます") or sp.endswith("ました") for sp in _spans(r))


def test_vtara_not_lemma(c):
    """[Vたら] 标记不应误伤助动词たら本体（たまらない 的 た 同理）。"""
    s = _s(c)
    r = c.search_service.search("[Vた]", s, page_size=5)
    assert all(not sp.endswith("たら") for sp in _spans(r))


# ---------- 通配符波浪号家族 ----------

def test_tilde_family_equal(c):
    s = _s(c)
    totals = {w: c.search_service.search(f"{w}を{w}にして", s, page_size=1)["total"]
              for w in ("〜", "～", "~")}
    assert len(set(totals.values())) == 1, f"波浪号家族结果不一致: {totals}"


# ---------- 无关结果回归 ----------

def test_tsutsu_aru_clean(c):
    r = c.search_service.search("〜つつある", c.settings_service.all(), page_size=50)
    assert not any("すごくあった" in t for t in _texts(r)), "つつある 不应命中裸 あった"


# ---------- 义项区分组合查询 ----------

def test_sense_disambiguation(c):
    s = _s(c)
    hearsay = c.search_service.search("[V基本]そうだ", s, page_size=5)
    youtai = c.search_service.search("[Vます]そうだ", s, page_size=5)
    assert hearsay["total"] < youtai["total"]
    # 様态查询不应返回传闻句（あるそうだ 类）
    assert not any(t.rstrip("。").endswith("あるそうだ") for t in _texts(youtai))
    # だけ 限定 vs 程度（语料增长后扩大取样窗口）
    limit = c.search_service.search("[N]だけ", s, page_size=500)
    extent = c.search_service.search("[V基本]だけ", s, page_size=500)
    assert any("わたしだけ" in t for t in _texts(limit))
    assert any("だけなら" in t or "だけね" in t for t in _texts(extent))


# ---------- 高亮准确性 ----------

def test_highlight_spans_exact(c):
    """高亮区间必须精确对应命中词形（に基づく 的活用展开形式）。"""
    r = c.search_service.search("に基づく", c.settings_service.all(), page_size=10)
    for sp in _spans(r):
        assert sp.startswith("に基づ") and sp not in ("に基", "に基づ"), \
            f"高亮区间异常: {sp!r}"


def test_short_word_highlight_spans(c):
    """2 字短词形快速通道：高亮区间必须在分页后回填。
    曾因同 surface 读音形（整備→せいび）也命中而跳过回填，导致 hitSpans=None。"""
    r = c.search_service.search("整備", c.settings_service.all(), page_size=5)
    spans = _spans(r)
    assert spans, "短词形命中必须有高亮区间（分页后回填）"
    assert all(sp == "整備" for sp in spans), f"短词高亮区间异常: {spans[:3]}"


# ---------- 实装时间排序 ----------

def test_release_order_sane(c):
    r = c.search_service.search("いる", c.settings_service.all(), page_size=50,
                                sort=SortSpec(key="release", order="desc"))
    top_dates = [i["source"].get("releaseDate") for i in r["items"][:10]]
    assert any(d and d >= "2026-12-01" for d in top_dates), \
        f"最新活动应排最前: {top_dates[:5]}"
    assert not any(i["source"]["storyType"] == "mysekai" for i in r["items"]), \
        "我的世界不应出现在最新 50 条"


# ---------- 清单归纳链路 ----------

def test_checklist_pipeline(c):
    s = _s(c)
    batch = c.checklist_service.summarize("builtin_n2", 0, 10, s)
    assert batch["total"] > 0
    with_hits = [e for e in batch["entries"] if e["total"] > 0]
    if with_hits:
        e = with_hits[0]
        res = c.checklist_service.entry_results("builtin_n2", e["entryId"], 10, s)
        assert res["total"] == e["total"]
        assert len(res["items"]) == min(e["total"], 10)
