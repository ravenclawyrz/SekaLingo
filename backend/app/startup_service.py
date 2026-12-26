"""启动与数据校验（UC-11，FR-14，设计 10.6）。"""
from __future__ import annotations

from infra.story_db import StoryDatabase
from infra.index import InvertedIndex


class StartupService:
    def __init__(self, db: StoryDatabase, index: InvertedIndex):
        self.db = db
        self.index = index

    def verify(self) -> dict:
        """返回 {"state": ready|missing|corrupted, "dataVersion": ...}。

        完整性检查（PRAGMA integrity_check，约 2s）按 文件 mtime + 60s TTL 缓存：
        前端会频繁轮询 /api/status，逐次全量检查会让整个应用明显变慢。
        """
        import time as _time
        if not self.db.path.exists() or not self.db.has_tables():
            dd = self.db.path.parent
            if (dd / "story_jp").is_dir() or list(dd.glob("*.zip")):
                return {"state": "manual_data", "progress": None,
                        "dataVersion": None}
            return {"state": "missing", "progress": None, "dataVersion": None}
        mtime = self.db.path.stat().st_mtime
        cached = getattr(self, "_verify_cache", None)
        now = _time.time()
        if cached and cached["mtime"] == mtime and now - cached["ts"] < 60:
            ok = cached["ok"]
        else:
            ok = self.db.integrity_check()
            self._verify_cache = {"mtime": mtime, "ts": now, "ok": ok}
        if not ok:
            return {"state": "corrupted", "progress": None, "dataVersion": None}
        if not self.index.path.exists() or not self.index.has_rows():
            return {"state": "corrupted", "progress": None, "dataVersion": None}
        try:
            from infra.index_builder import META_INDEXED_MAX_LINE_ID
            indexed_to = int(self.index.get_meta(META_INDEXED_MAX_LINE_ID) or 0)
        except Exception:  # noqa: BLE001
            indexed_to = 0
        if indexed_to == 0:
            # 通道 1-3 未建成（可能上次更新被中断）：视为损坏，引导补建
            return {"state": "corrupted", "progress": None, "dataVersion": None}
        return {"state": "ready", "progress": None,
                "dataVersion": self.db.get_meta("data_version")}

    def summary(self) -> dict:
        """数据库进度摘要：最新活动、国服进度（有译文的最高活动）、最新主线。

        使用独立只读连接：应用的长连接可能持有更新前的旧快照或处于
        事务中间态，导致摘要字段缺失（设置页显示「—」）。
        """
        import sqlite3
        try:
            con = sqlite3.connect(
                f"file:{self.db.path}?mode=ro", uri=True, timeout=10)
            con.row_factory = sqlite3.Row
            ev = con.execute(
                "SELECT event_id, story_key FROM stories"
                " WHERE story_type='event' AND event_id IS NOT NULL"
                " ORDER BY event_id DESC LIMIT 1").fetchone()
            cn_ev = con.execute(
                "SELECT event_id, file_cn FROM stories"
                " WHERE story_type='event' AND event_id IS NOT NULL"
                " AND file_cn IS NOT NULL"
                " ORDER BY event_id DESC LIMIT 1").fetchone()
            main = con.execute(
                "SELECT episode_id, episode_title, story_key FROM stories"
                " WHERE story_type='main' ORDER BY release_order DESC LIMIT 1").fetchone()
            out = {
                "latestEvent": {"eventId": ev["event_id"], "name": ev["story_key"]}
                if ev else None,
                "latestCnEvent": {"eventId": cn_ev["event_id"],
                                  "name": cn_ev["file_cn"].replace("\\", "/")
                                  .split("/")[1]}
                if cn_ev else None,
                "latestMain": {"episodeId": main["episode_id"],
                               "title": main["episode_title"],
                               "storyKey": main["story_key"]} if main else None,
            }
            con.close()
            return out
        except Exception as e:  # noqa: BLE001
            print(f"summary() 失败: {e!r}", flush=True)
            return {"latestEvent": None, "latestCnEvent": None, "latestMain": None}
