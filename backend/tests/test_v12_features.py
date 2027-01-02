"""v1.2 新功能的回归测试：实装日期规则、角色筛选/相关度次级排序、归纳条目选择。

其中真实语料部分依赖 data/ 下的真实剧情数据，数据未就绪时自动跳过。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.container import create_container  # noqa: E402
from app.search_service import SortSpec  # noqa: E402
from domain.filtering import (FilterEngine, character_match_rank,  # noqa: E402
                              _character_candidates)
from infra.importer import DataImporter  # noqa: E402
from infra.index_builder import IndexBuilder  # noqa: E402
from infra.index import InvertedIndex, CHANNEL_SPEAKER  # noqa: E402
from infra.release_dates import generate_dates  # noqa: E402
from infra.story_db import StoryDatabase  # noqa: E402

JP = """教室のセカイのミク達は、今日も楽器の練習中。

vsleo_01_01 秘密の練習

(Character: 初音ミク, 巡音ルカ)

[教室のセカイ]

ミク (Ln): うん！　今度は最後までバッチリ弾けた
ルカ: ミク、音が走っているわ。
"""


def _make_repo(tmp_path: Path, event_dir: str | None = None,
               area_file: str | None = None) -> Path:
    d = tmp_path / "repo"
    (d / "story_jp" / "main" / "1 テスト").mkdir(parents=True)
    (d / "story_jp" / "main" / "1 テスト" / "vsleo_01_01 秘密の練習.txt").write_text(
        JP, encoding="utf-8")
    if event_dir:
        ed = d / "story_jp" / "event" / event_dir
        ed.mkdir(parents=True)
        (ed / "231-01 幕開け.txt").write_text(
            "会場に到着。\n\n231-01 幕開け\n\n(Character: 星乃一歌)\n\n[会場]\n\n一歌: 始まるね。\n",
            encoding="utf-8")
    if area_file:
        ad = d / "story_jp" / "area"
        ad.mkdir(parents=True)
        (ad / area_file).write_text("エリア会話。\n\n" + area_file + "\n\n一歌: こんにちは。\n",
                                    encoding="utf-8")
    return d


# ---------- 实装日期规则（FR-24） ----------

def test_importer_update_date_fallback(tmp_path):
    """日期表缺失的文件一律按仓库更新日期（精确），不再自动插值推断。"""
    repo = _make_repo(tmp_path, event_dir="231 新活動 (Ln_星乃一歌)")
    imp = DataImporter(repo, release_dates={}, release_dates_git=set(),
                       update_date="2026-12-21",
                       commit_dates={"event/231 新活動 (Ln_星乃一歌)/231-01 幕開け.txt":
                                     "2026-12-15"})
    ep = imp._parse_episode("event", "231 新活動 (Ln_星乃一歌)",
                            repo / "story_jp" / "event" / "231 新活動 (Ln_星乃一歌)" / "231-01 幕開け.txt",
                            None)
    s = ep.story
    assert s["release_date"] == "2026-12-15", "优先取该文件的首现提交日期"
    assert s["release_date_exact"] == 1
    from datetime import date
    assert s["release_order"] == 1000000 + (date(2026, 12, 15) - date(2020, 1, 1)).days
    # 无逐文件提交日期时回退仓库最新提交日期
    imp2 = DataImporter(repo, release_dates={}, release_dates_git=set(),
                        update_date="2026-12-21", commit_dates={})
    ep2 = imp2._parse_episode("event", "231 新活動 (Ln_星乃一歌)",
                              repo / "story_jp" / "event" / "231 新活動 (Ln_星乃一歌)" / "231-01 幕開け.txt",
                              None)
    assert ep2.story["release_date"] == "2026-12-21"
    assert ep2.story["release_date_exact"] == 1


def test_deterministic_area_fallback_order():
    """无日期区域对话按编号尾数确定性排序（不依赖进程随机 hash）。"""
    imp = DataImporter("/tmp", release_dates={}, release_dates_git=set())
    assert imp._release_order("area", None, None, "talk_grade2", "talk_grade2.txt", "") == 300002
    assert imp._release_order("area", None, None, "talk_theater", "talk_theater.txt", "") == 300000
    assert imp._release_order("area", None, None, "talk_limited_22", "talk_limited_22.txt", "") == 300022


def test_generate_dates_verified_and_aprilfool(tmp_path):
    """wiki 核实活动日期优先 + 精确标记；愚人节对话/剧情 = 4 月 1 日精确。"""
    repo = _make_repo(tmp_path, event_dir="181 Our Golden Days (Mix_白石杏)",
                      area_file="talk_aprilfool2023.txt")
    # 事件文件命名为 181-01（与目录活动号一致）
    ed = repo / "story_jp" / "event" / "181 Our Golden Days (Mix_白石杏)"
    (ed / "231-01 幕開け.txt").rename(ed / "181-01 幕開け.txt")
    out = tmp_path / "release_dates.json"
    n = generate_dates(repo, {}, out, event_dates={181: "2025-09-30"})
    d = json.loads(out.read_text(encoding="utf-8"))
    ev_key = [k for k in d["files"] if k.startswith("event/") and "181-01" in k][0]
    assert d["files"][ev_key] == "2025-09-30", "核实日期优先于插值"
    assert ev_key in d["git"], "核实日期文件应标记精确"
    ak = "area/talk_aprilfool2023.txt"
    assert d["files"][ak] == "2023-04-01", "愚人节对话按愚人节当天"
    assert ak in d["git"], "愚人节对话为精确日期"
    assert n > 0


# ---------- 真实语料（数据未就绪时跳过） ----------

@pytest.fixture(scope="module")
def c():
    container = create_container()
    if container.startup_service.verify()["state"] != "ready":
        pytest.skip("真实剧情数据未就绪，跳过回归测试")
    return container


def test_speaker_channel_built(c):
    idx = c.index
    assert idx.speaker_available(), "说话人通道（4）应已构建"
    assert len(idx.speakers()) > 4000, "去重说话人列表应从 meta 读取"
    assert len(idx.speaker_ids("こはね")) > 10000
    assert len(idx.speaker_ids("")) > 300, "空白说话人（无说话人台词）"


def test_character_ids_matches_sql(c):
    """说话人索引行号集合与旧 SQL LIKE 结果一致（含特殊角色）。"""
    svc = c.search_service
    con = c.story_db._con()
    # 说话人索引行号集合应与 SQL 口径一致（数据随更新增长，用 SQL 动态对比）
    for inp in ("こはね", "旁白", "无说话人", "滚木"):
        if inp in ("无说话人", "滚木"):
            sql_n = con.execute(
                "SELECT COUNT(*) FROM lines WHERE is_marker=0"
                " AND (speaker IS NULL OR speaker='')").fetchone()[0]
        else:
            spk = set()
            for sp, cn in svc.speaker_names.items():
                if inp in sp or inp in cn or sp in inp or cn in inp:
                    spk.add(sp)
            for mc in svc.main_characters:
                if inp in mc["jp"] or inp in mc["cn"] or inp in mc["short"]:
                    spk.add(mc["short"])
            spk.add(inp)
            marks = ",".join("?" * len(spk))
            sql_n = con.execute(
                f"SELECT COUNT(*) FROM lines WHERE is_marker=0 AND speaker IN ({marks})",
                list(spk)).fetchone()[0] + con.execute(
                "SELECT COUNT(*) FROM lines WHERE is_marker=0 AND speaker LIKE ?",
                (f"%{inp}%",)).fetchone()[0] \
                - con.execute(
                f"SELECT COUNT(*) FROM lines WHERE is_marker=0 AND speaker IN ({marks})"
                " AND speaker LIKE ?", list(spk) + [f"%{inp}%"]).fetchone()[0]
        ids_n = len(svc._character_ids([inp]))
        assert ids_n == sql_n, f"{inp}：行号集合 {ids_n} 与 SQL 口径 {sql_n} 不一致"
    assert len(svc._character_ids(["小豆泽"])) > 10000, "中文全名命中"
    assert len(svc._character_ids(["初音未来"])) > 20000
    assert len(svc._character_ids(["旁白"])) < len(svc._character_ids(["无说话人"]))


def test_character_ids_consistent_with_filter_engine(c):
    """行号集合与 FilterEngine 角色维度逐行结果一致。"""
    svc = c.search_service
    for inp in ("こはね", "司", "旁白", "ミク"):
        ids = svc._character_ids([inp])
        all_ids = sorted(ids)
        step = max(1, len(all_ids) // 300)
        sample = all_ids[::step]
        light = c.story_db.light_rows(sample)
        for r in light.values():
            ok = bool(FilterEngine.apply(
                type("C", (), {
                    "story_types": [], "groups": [], "characters": [inp],
                    "event_ids": [], "is_empty": lambda s: False})(),
                [r], svc.speaker_names, svc.main_characters))
            assert ok, f"行号集合包含的行应通过 FilterEngine：{r['speaker']}（{inp}）"


def test_char_rank_word_search_ordering(c):
    """词检索 + 角色筛选：相关度同层内按角色匹配程度排序（完全匹配在前）。"""
    svc = c.search_service
    scored = svc._execute("好き", {"tolerance": "weak"}, {"characters": ["こはね"]})
    assert len(scored) >= 120, "好き+こはね 应有百余条命中"
    light = c.story_db.light_rows([m.line_id for _, m in scored])
    # 逐行校验评分元组中的角色匹配程度与重算一致
    for s, m in scored:
        h, cov, rank, cnt, rel = s
        sp = light[m.line_id]["speaker"] or ""
        r2 = character_match_rank(sp, svc.speaker_names, svc.main_characters, ["こはね"])
        assert rank == r2, f"评分元组中的角色匹配程度应与重算一致：{sp}"
    # 按评分排序后，同（命中形式,覆盖率）层内角色匹配程度单调不降
    ordered = sorted(scored, key=lambda t: t[0])
    seen_weak = False
    prev = None
    for s, m in ordered:
        h, cov, rank, cnt, rel = s
        if rank == 1:
            seen_weak = True
        if prev is not None:
            ph, pcov, prank = prev
            if (ph, pcov) == (h, cov):
                assert prank <= rank, "同（命中形式,覆盖率）层内角色匹配程度应单调不降"
        prev = (h, cov, rank)
    assert seen_weak, "应存在弱匹配（如 こはねの父）且排在完全匹配之后"
    # 最终排序合法性
    r = svc.search("好き", {"tolerance": "weak"}, {"characters": ["こはね"]}, page_size=200)
    seq = [s for s, m in scored]
    by_id = {m.line_id: s for s, m in scored}
    got = [by_id[i["lineId"]] for i in r["items"]]
    assert all(a <= b for a, b in zip(got, got[1:])), "相关度降序应单调"


def test_char_rank_empty_search_ordering(c):
    """空检索 + 角色筛选 + 相关度排序：完全匹配在前、弱匹配在最后。"""
    svc = c.search_service
    r = svc.search("", {}, {"characters": ["こはね"]},
                   sort=SortSpec(key="relevance", order="desc"), page_size=500)
    assert r["total"] == len(svc._character_ids(["こはね"]))
    ranks = [character_match_rank(i["speaker"] or "", svc.speaker_names,
                                  svc.main_characters, ["こはね"])
             for i in r["items"]]
    assert all(a <= b for a, b in zip(ranks, ranks[1:])), "角色匹配程度单调不降"
    assert ranks[0] == 0
    last = svc.search("", {}, {"characters": ["こはね"]},
                      sort=SortSpec(key="relevance", order="desc"), page=289, page_size=50)
    tail = [character_match_rank(i["speaker"] or "", svc.speaker_names,
                                 svc.main_characters, ["こはね"])
            for i in last["items"]]
    assert any(t == 1 for t in tail), "弱匹配（组合说话人等）应排在末尾"


def test_empty_search_release_order_newest(c):
    """空检索 + 角色筛选 + 实装时间降序：最新内容在最前（随数据更新动态断言）。

    最新内容可能不是活动剧情（新卡面/生日剧情更晚实装），
    因此与库内该角色的最大 release_order 对比。
    """
    top = c.story_db._con().execute(
        "SELECT l.id, s.story_key FROM lines l JOIN stories s ON l.story_id=s.id"
        " WHERE is_marker=0 AND speaker LIKE '%まふゆ%'"
        " ORDER BY s.release_order DESC LIMIT 1").fetchone()
    assert top is not None
    r = c.search_service.search("", {}, {"characters": ["まふゆ"]},
                                sort=SortSpec(key="release", order="desc"), page_size=3)
    assert r["items"][0]["lineId"] == top["id"], "最新内容应在最前"


def test_summarize_entry_ids(c):
    """归纳条目子集（FR-23）：只归纳所选条目，顺序与清单一致。"""
    svc = c.checklist_service
    cl = svc.get_checklist(svc.list_checklists()[0]["id"])
    ids = [e["id"] for e in cl["entries"]]
    picked = ids[1:4]
    r = svc.summarize(cl["id"], 0, 100, {"summary_top_n": 3}, "relevance", None, "desc",
                      entry_ids=picked + ["不存在的id"])
    assert r["total"] == 3
    assert [e["entryId"] for e in r["entries"]] == picked
    # 不传 entryIds = 全部
    r2 = svc.summarize(cl["id"], 0, 2, {"summary_top_n": 3}, "relevance", None, "desc")
    assert r2["total"] == len(ids)


def test_build_tags_only_channel3(tmp_path, c):
    """build_tags 仅重建通道 3，不动通道 1/2/4。"""
    # 用真实库做一次仅标签重建代价过高，改为小库验证
    repo = _make_repo(tmp_path, event_dir="181 Our Golden Days (Mix_白石杏)")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    idx = InvertedIndex(tmp_path / "index.db")
    idx.create_schema()
    from infra.importer import DataImporter as DI
    imp = DI(repo)
    imp.import_to(db)
    b = IndexBuilder(None)
    b.build(db, idx)              # 仅通道 1（无分析器）
    n3 = b.build_tags(db, idx)    # 无分析器：通道 3 应为空，且不影响通道 1
    assert n3 == db.count_lines(exclude_markers=True)
    assert not idx.channel_empty(1), "通道 1 不受仅标签重建影响"
    assert idx.channel_empty(3), "无分析器时通道 3 应为空"
