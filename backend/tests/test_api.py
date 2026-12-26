"""API 关键端点集成测试（TestClient）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from infra.importer import DataImporter  # noqa: E402
from infra.index import InvertedIndex  # noqa: E402
from infra.index_builder import IndexBuilder  # noqa: E402
from main import create_app  # noqa: E402

JP = """テスト用の紹介文。

evt_001 テスト

(Character: テスト)

[セカイ]

ミク (Ln): それは違うんじゃない？
ミク (Ln): 本当ではないよ。
ミク (Ln): 世界を変えてみせる。
"""


def _build_data(tmp_path: Path, monkeypatch=None):
    repo = tmp_path / "repo"
    (repo / "story_jp" / "event" / "001 テスト").mkdir(parents=True)
    (repo / "story_jp" / "event" / "001 テスト" / "evt_001 テスト.txt").write_text(
        JP, encoding="utf-8")
    base = tmp_path / "base"
    (base / "resources").mkdir(parents=True)
    (base / "webapp").mkdir()
    # 复制缩约规则与内置清单资源
    import shutil
    src = Path(__file__).resolve().parent.parent.parent / "resources"
    shutil.copytree(src, base / "resources", dirs_exist_ok=True)
    (base / "data").mkdir()
    # 测试隔离：APPDATA（Windows 模式路径 → tmp），用 monkeypatch 自动还原，
    # 避免污染后续测试（真实语料回归测试依赖真实数据目录）
    if monkeypatch is not None:
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    else:
        import os
        os.environ["APPDATA"] = str(tmp_path / "appdata")
    (tmp_path / "appdata").mkdir()
    app = create_app(str(base))
    c = app.state.container
    c.story_db.create_schema()
    DataImporter(repo, release_dates={
        "event/001 テスト/evt_001 テスト.txt": "2024-06-01"}).import_to(c.story_db)
    c.index.create_schema()
    IndexBuilder(None).build(c.story_db, c.index)
    return app


def test_status_search_contraction_and_checklists(tmp_path, monkeypatch):
    app = _build_data(tmp_path, monkeypatch)
    client = TestClient(app)

    assert client.get("/api/status").json()["state"] == "ready"

    # FR-16：ではない → じゃない 命中
    r = client.post("/api/search", json={"query": "ではない", "pageSize": 10}).json()
    assert r["total"] >= 2
    texts = "".join(i["textRaw"] for i in r["items"])
    assert "じゃない" in texts and "ではない" in texts
    # 书写命中排在缩约等价命中之前
    first = r["items"][0]["textRaw"]
    assert "ではない" in first

    # 输入无效 → 400
    assert client.post("/api/search", json={"query": "〜〜〜"}).status_code == 400

    # 带 sort 参数（前端总是携带，回归验证 SortSpec 转换）
    r = client.post("/api/search", json={"query": "違う",
                                         "sort": {"key": "release", "order": "asc"}}).json()
    assert r["total"] >= 1

    # 通配符
    r = client.post("/api/search", json={"query": "〜を〜みせる"}).json()
    assert r["total"] >= 1

    # 内置清单
    lists = client.get("/api/checklists").json()
    ids = [c["id"] for c in lists]
    assert "builtin_n2" in ids

    # 归纳（N2 第一批）
    r = client.post("/api/checklists/builtin_n2/summarize",
                    json={"offset": 0, "limit": 3}).json()
    assert r["total"] > 0 and len(r["entries"]) == 3

    # 条目完整结果（展开全部）：命中数与归纳一致
    entry = r["entries"][0]
    res = client.post(f"/api/checklists/builtin_n2/entries/{entry['entryId']}/results",
                      json={"limit": 10}).json()
    assert res["total"] == entry["total"]
    assert len(res["items"]) == min(entry["total"], 10)

    # 「 / 」变体条目：后端按变体拆分查询（此前前端直接查询该表达式会 0 命中）
    entries = client.get("/api/checklists/builtin_n2").json()["entries"]
    var_entry = next(e for e in entries if " / " in e["expression"])
    res2 = client.post(f"/api/checklists/builtin_n2/entries/{var_entry['id']}/results",
                       json={"limit": 10}).json()
    assert isinstance(res2["total"], int) and len(res2["items"]) == min(res2["total"], 10)

    # 自定义清单 CRUD
    c = client.post("/api/checklists", json={"name": "待复习"}).json()
    cid = c["id"]
    e = client.post(f"/api/checklists/{cid}/entries",
                    json={"expression": "〜に違いない", "note": "一定…"}).json()
    assert e["expression"] == "〜に違いない"
    # 重复条目（表达与实际查询均相同）→ 400
    assert client.post(f"/api/checklists/{cid}/entries",
                       json={"expression": "〜に違いない"}).status_code == 400

    # 条目「实际查询」：显示形式与查询形式分离（含 / 变体，空格可有可无）
    e2 = client.post(f"/api/checklists/{cid}/entries",
                     json={"expression": "〜ことになっている",
                           "query": "違う/世界"}).json()
    assert e2["query"] == "違う/世界"
    got = client.get(f"/api/checklists/{cid}").json()["entries"]
    saved = next(x for x in got if x["id"] == e2["id"])
    assert saved["query"] == "違う/世界"
    # 归纳按实际查询（显示形式本身无命中，但实际查询命中 2 行）
    summ = client.post(f"/api/checklists/{cid}/summarize",
                       json={"offset": 1, "limit": 1}).json()
    assert summ["entries"][0]["total"] == 2, "归纳应使用实际查询而非显示形式"
    assert summ["entries"][0]["query"] == "違う/世界"
    # 展开全部同样按实际查询
    res2 = client.post(f"/api/checklists/{cid}/entries/{e2['id']}/results",
                       json={"limit": 10}).json()
    assert res2["total"] == 2
    # 未填实际查询的条目按显示形式查询（无命中 → 0）
    summ0 = client.post(f"/api/checklists/{cid}/summarize",
                        json={"offset": 0, "limit": 1}).json()
    assert summ0["entries"][0]["total"] == 0

    # 表达相同但实际查询不同 → 允许（去重键为 表达+实际查询）
    e4 = client.post(f"/api/checklists/{cid}/entries",
                     json={"expression": "〜に違いない",
                           "query": "[A1語幹]に違いない"}).json()
    assert e4["query"] == "[A1語幹]に違いない"

    # 条目拖拽排序：缺条目 → 400；完整顺序 → 重排持久化
    e3 = client.post(f"/api/checklists/{cid}/entries",
                     json={"expression": "第三条"}).json()
    assert client.post(f"/api/checklists/{cid}/reorder",
                       json={"entryIds": [e3["id"], e["id"]]}).status_code == 400
    r = client.post(f"/api/checklists/{cid}/reorder",
                    json={"entryIds": [e3["id"], e["id"], e2["id"], e4["id"]]}).json()
    assert r["reordered"] is True
    order = [x["expression"] for x in
             client.get(f"/api/checklists/{cid}").json()["entries"]]
    assert order[0] == "第三条"

    # 编辑已有条目：位置保持不变（此前会掉到列表末尾）
    r = client.put(f"/api/checklists/{cid}/entries/{e3['id']}",
                   json={"expression": "第三条（改）", "note": None, "reading": None,
                         "query": None}).json()
    assert r["expression"] == "第三条（改）"
    order2 = [x["expression"] for x in
              client.get(f"/api/checklists/{cid}").json()["entries"]]
    assert order2[0] == "第三条（改）", "编辑后应保留原位置"
    assert order2[1] == "〜に違いない" and order2[2] == "〜ことになっている"
    assert order2[3] == "〜に違いない", "同表达不同实际查询的条目共存"

    # 导入：内置清单 2 条（避开同表达）+ 重复导入全部跳过
    n2 = client.get("/api/checklists/builtin_n2").json()["entries"]
    existing = {x["expression"] for x in
                client.get(f"/api/checklists/{cid}").json()["entries"]}
    pick = [x for x in n2 if x["expression"] not in existing][:2]
    r = client.post(f"/api/checklists/{cid}/import",
                    json={"fromId": "builtin_n2",
                          "entryIds": [pick[0]["id"], pick[1]["id"]]}).json()
    assert r["imported"] == 2
    r = client.post(f"/api/checklists/{cid}/import",
                    json={"fromId": "builtin_n2",
                          "entryIds": [pick[0]["id"]]}).json()
    assert r == {"imported": 0, "skipped": 1}
    # 自定义清单间导入
    c2 = client.post("/api/checklists", json={"name": "第二个"}).json()
    ce = client.post(f"/api/checklists/{c2['id']}/entries",
                     json={"expression": "第四条"}).json()
    r = client.post(f"/api/checklists/{cid}/import",
                    json={"fromId": c2["id"], "entryIds": [ce["id"]]}).json()
    assert r["imported"] == 1

    # 清单拖拽排序（仅自定义；内置顺序固定在前）
    r = client.post("/api/checklists/reorder",
                    json={"checklistIds": [c2["id"], cid]}).json()
    assert r["reordered"] is True
    ids = [c["id"] for c in client.get("/api/checklists").json()
           if not c["builtin"]]
    assert ids == [c2["id"], cid]
    assert client.post("/api/checklists/reorder",
                       json={"checklistIds": [cid]}).status_code == 400

    # 导出 / 导入（含实际查询字段往返）
    ex = client.get(f"/api/checklists/{cid}/export").json()
    assert ex["name"] == "待复习"
    assert any(e.get("query") == "違う/世界" for e in ex["entries"])
    imp = client.post("/api/checklists/import",
                      json={"name": "导入的清单",
                            "entries": ex["entries"]}).json()
    assert imp["imported"] == len(ex["entries"])
    got2 = client.get(f"/api/checklists/{imp['id']}").json()["entries"]
    assert any(e.get("query") == "違う/世界" for e in got2), "导入应保留实际查询"
    # 导入空名 → 400
    assert client.post("/api/checklists/import",
                       json={"name": "  ", "entries": []}).status_code == 400

    # 内置清单不可删
    assert client.delete("/api/checklists/builtin_n2").status_code == 403
    # 自定义清单删除
    assert client.delete(f"/api/checklists/{cid}").json()["deleted"] is True
    assert client.delete(f"/api/checklists/{c2['id']}").json()["deleted"] is True

    # 收藏
    line_id = client.post("/api/search", json={"query": "違う"}).json()["items"][0]["lineId"]
    assert client.post("/api/favorites", json={"lineId": line_id}).json()["favorite"] is True
    favs = client.get("/api/favorites").json()["items"]
    assert any(f["lineId"] == line_id for f in favs)

    # 设置持久化：snake_case 键（前端原样回传）+ 主题色
    r = client.put("/api/settings",
                   json={"page_size": 30, "theme_color": "#ff9900"}).json()
    assert r["page_size"] == 30 and r["theme_color"] == "#ff9900"
    assert client.get("/api/settings").json()["theme_color"] == "#ff9900"
    # 非法主题色 → 400
    assert client.put("/api/settings", json={"theme_color": "red"}).status_code == 400
    # 恢复默认，避免影响后续用例
    client.put("/api/settings", json={"page_size": 50, "theme_color": "#409eff"})

    # 详情 + 上下文
    d = client.get(f"/api/lines/{line_id}").json()
    assert len(d["context"]) >= 1


def _client(tmp_path, monkeypatch):
    return TestClient(_build_data(tmp_path, monkeypatch))


def test_events_endpoint(tmp_path, monkeypatch):
    """FR-6 时间筛选：活动列表接口。"""
    r = _client(tmp_path, monkeypatch).get("/api/events")
    assert r.status_code == 200
    evs = r.json()
    assert isinstance(evs, list) and len(evs) > 0
    assert all("eventId" in e and "name" in e and "date" in e for e in evs)
    ids = [e["eventId"] for e in evs]
    assert ids == sorted(ids, reverse=True), "活动号应降序（最新在前）"


def test_search_date_filter(tmp_path, monkeypatch):
    """FR-6 时间筛选：日期范围过滤（词检索与空检索两条路径）。"""
    c = _client(tmp_path, monkeypatch)
    r = c.post("/api/search", json={
        "query": "ではない", "pageSize": 10,
        "filters": {"startDate": "2024-01-01", "endDate": "2024-12-31"}})
    assert r.status_code == 200
    assert r.json()["total"] > 0
    r2 = c.post("/api/search", json={
        "query": "", "pageSize": 10,
        "sort": {"key": "relevance", "order": "desc"},
        "filters": {"startDate": "2024-01-01", "endDate": "2024-12-31"}})
    assert r2.status_code == 200
    assert r2.json()["total"] > 0
    r3 = c.post("/api/search", json={
        "query": "ではない", "pageSize": 10,
        "filters": {"startDate": "2019-01-01", "endDate": "2019-12-31"}})
    assert r3.json()["total"] == 0


def test_events_filter_search(tmp_path, monkeypatch):
    """FR-6 时间筛选：按活动筛选。"""
    c = _client(tmp_path, monkeypatch)
    r = c.post("/api/search", json={
        "query": "", "pageSize": 5, "filters": {"eventIds": [1]},
        "sort": {"key": "relevance", "order": "desc"}})
    assert r.status_code == 200
    assert r.json()["total"] > 0


def test_manual_data_detection(tmp_path, monkeypatch):
    """FR-12 途径③：数据目录有 story_jp 时状态为 manual_data。"""
    # 空库 + 数据目录放 story_jp → 引导页检测为手动数据
    import shutil as _sh
    base = tmp_path / "manual_base"
    (base / "resources").mkdir(parents=True)
    _sh.copytree(Path(__file__).resolve().parent.parent.parent / "resources",
                 base / "resources", dirs_exist_ok=True)
    (base / "webapp").mkdir()
    (base / "data" / "story_jp").mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata2"))
    (tmp_path / "appdata2").mkdir()
    app = create_app(str(base))
    r = TestClient(app).get("/api/status")
    assert r.status_code == 200
    assert r.json()["state"] == "manual_data"


def test_events_q_filter(tmp_path, monkeypatch):
    """FR-6 增强：活动列表按 活动号/名称/译名/角色名(含简称) 过滤。"""
    c = _client(tmp_path, monkeypatch)
    r = c.get("/api/events?q=001")
    assert r.status_code == 200
    assert any(e["eventId"] == 1 for e in r.json())
    r2 = c.get("/api/events?q=不存在的事件xyz")
    assert r2.status_code == 200 and r2.json() == []
    # 无 q 返回全量
    r3 = c.get("/api/events")
    assert r3.status_code == 200 and len(r3.json()) > 0
    assert "nameCn" in r3.json()[0]


def test_interrupted_index_rebuild_idempotent(tmp_path, monkeypatch):
    """中断更新恢复：标记落后于已插入的 posting 时重建不撞主键（幂等）。"""
    app = _build_data(tmp_path, monkeypatch)
    c = app.state.container
    # 模拟中断：标记落后（posting 已插入但 meta 未更新）
    c.index.set_meta("indexed_max_line_id", "1")
    c.index.commit()
    from infra.index_builder import IndexBuilder
    from infra.analysis import FugashiAnalyzer
    n = IndexBuilder(FugashiAnalyzer()).build(c.story_db, c.index, only_after=1)
    assert n >= 0
    assert c.index.has_rows()
    assert int(c.index.get_meta("indexed_max_line_id") or 0) >= 1


def test_card_event_binding_parse(tmp_path, monkeypatch):
    """卡面剧情文件名 (event_N) 后缀 → 活动号。"""
    from infra.importer import DataImporter
    assert DataImporter._parse_event_id(
        "01 Ln_星乃一歌", "0157_星乃一歌_R4 戻ってきた笑顔 (event_10)") == 10
    assert DataImporter._parse_event_id("146 一緒に", "146_02 テスト") == 146


def test_holiday_anchor_events(tmp_path, monkeypatch):
    """节日关键词 → 实装日期锚点（容差2天），最长关键词优先。"""
    c = _client(tmp_path, monkeypatch)
    svc = c.app.state.container.search_service
    evs = [
        {"eventId": 1, "name": "一周年", "nameJp": None, "nameCn": None,
         "date": "2021-09-30"},
        {"eventId": 2, "name": "バレンタイン", "nameJp": None, "nameCn": None,
         "date": "2021-01-31"},
        {"eventId": 3, "name": "ホワイトデー", "nameJp": None, "nameCn": None,
         "date": "2021-02-28"},
    ]
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "周年")] == [1]
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "情人节")] == [2]
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "白色情人节")] == [3]
    # 白情 与 白色情人节 同锚点
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "白情")] == [3]


def test_event_search_strict_rules(tmp_path, monkeypatch):
    """活动搜索细化规则：括号角色限定/ASCII精确/排除/长匹配开关。"""
    c = _client(tmp_path, monkeypatch)
    svc = c.app.state.container.search_service
    evs = [
        {"eventId": 14, "name": "満たされないペイルカラー",
         "nameJp": "14 満たされないペイルカラー (N25_東雲絵名)",
         "nameCn": None, "date": "2020-10-05"},
        {"eventId": 12, "name": "バレンタイン前夜",
         "nameJp": "12 バレンタイン前夜 (N25_暁山瑞希)",
         "nameCn": None, "date": "2021-01-31"},
        {"eventId": 15, "name": "ホワイトデー前夜",
         "nameJp": "15 ホワイトデー前夜 (MMJ_桃井愛莉)",
         "nameCn": None, "date": "2021-02-28"},
        {"eventId": 201, "name": "Show 'em what's up",
         "nameJp": "201 Show 'em what's up！ (VBS_白石杏)",
         "nameCn": None, "date": "2025-06-20"},
        {"eventId": 215, "name": "Mix&Make Party Time",
         "nameJp": "215 Mix&Make Party Time!! (Mix_巡音ルカ-VS)",
         "nameCn": None, "date": "2026-04-18"},
    ]
    # luka：只返回括号内为巡音ルカ 的活动（ペイルカラー 的 ルカ 子串不误中）
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "luka")] == [215]
    # an：白石杏相关优先
    assert [e["eventId"] for e in svc._filter_events_by_q(evs, "an")] == [201]
    # 情人节/白情 排除 12/15
    assert all(e["eventId"] != 12 for e in svc._filter_events_by_q(evs, "情人节"))
    assert all(e["eventId"] != 15 for e in svc._filter_events_by_q(evs, "白色情人节"))
    # 长匹配短开关：名称是输入的一部分
    assert [e["eventId"] for e in svc._filter_events_by_q(
        evs, "白石杏の曲", allow_long_match=True)] == [201]
    assert svc._filter_events_by_q(evs, "白石杏の曲", allow_long_match=False) == []
    # 输入是名称的一部分：始终允许
    assert [e["eventId"] for e in svc._filter_events_by_q(
        evs, "白石", allow_long_match=False)] == [201]
