"""剧情库（对应设计 6.3 story_db.py 与 7.1 表结构）。

连接策略：每线程一个连接（threading.local），适配 FastAPI 线程池与导入线程，
WAL 模式保证读写并发。
"""
from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
  id INTEGER PRIMARY KEY,
  story_type TEXT NOT NULL,
  story_key TEXT NOT NULL,
  episode_id TEXT NOT NULL,
  episode_title TEXT,
  chapter INTEGER,
  part TEXT,
  group_name TEXT,
  character_name TEXT,
  event_id INTEGER,
  release_order INTEGER NOT NULL,
  release_date TEXT,
  release_date_exact INTEGER NOT NULL DEFAULT 0,
  file_jp TEXT,
  file_cn TEXT,
  sig TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stories_file ON stories(file_jp);

CREATE TABLE IF NOT EXISTS lines (
  id INTEGER PRIMARY KEY,
  story_id INTEGER NOT NULL REFERENCES stories(id),
  line_no INTEGER NOT NULL,
  speaker TEXT,
  unit TEXT,
  text_raw TEXT NOT NULL,
  text_norm TEXT NOT NULL,
  text_reading TEXT NOT NULL,
  text_cn TEXT,
  furigana TEXT,
  part TEXT,
  is_marker INTEGER NOT NULL DEFAULT 0,
  cn_inferred INTEGER NOT NULL DEFAULT 0,
  UNIQUE(story_id, line_no)
);
CREATE INDEX IF NOT EXISTS idx_lines_story ON lines(story_id, line_no);
CREATE INDEX IF NOT EXISTS idx_lines_text_raw ON lines(text_raw);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
"""


@dataclass
class DialogueRecord:
    """行 + 剧情元数据合并视图（检索结果与上下文展示用）。"""
    id: int
    story_id: int
    line_no: int
    speaker: str | None
    unit: str | None
    text_raw: str
    text_norm: str
    text_reading: str
    text_cn: str | None
    furigana: str | None
    part: str | None
    is_marker: int
    cn_inferred: int
    story_type: str
    story_key: str
    episode_id: str
    episode_title: str | None
    chapter: int | None
    group_name: str | None
    character_name: str | None
    event_id: int | None
    release_order: int
    release_date: str | None
    release_date_exact: int

    @property
    def source(self) -> dict:
        return {
            "storyType": self.story_type,
            "storyKey": self.story_key,
            "episodeId": self.episode_id,
            "episodeTitle": self.episode_title,
            "chapter": self.chapter,
            "part": self.part,
            "lineNo": self.line_no,
            "releaseDate": self.release_date,
            "releaseDateExact": bool(self.release_date_exact),
        }


_SELECT = """
SELECT l.id, l.story_id, l.line_no, l.speaker, l.unit, l.text_raw, l.text_norm,
       l.text_reading, l.text_cn, l.furigana, l.part, l.is_marker,
       l.cn_inferred,
       s.story_type, s.story_key, s.episode_id, s.episode_title, s.chapter,
       s.group_name, s.character_name, s.event_id, s.release_order, s.release_date,
       s.release_date_exact
FROM lines l JOIN stories s ON l.story_id = s.id
"""

# 标题关键词 → 团体（无括号团体码的活动标题归属，如「25時、ナイトコードで。 Memories」）
_GROUP_TITLE_KEYWORDS = {
    "ナイトコード": "N25",
    "25時": "N25",
    "Leo／need": "Ln",
    "MORE MORE JUMP": "MMJ",
    "Vivid BAD SQUAD": "VBS",
    "ワンダーランズ": "WxS",
}


def _group_title_key(sk: str) -> str | None:
    for kw in _GROUP_TITLE_KEYWORDS:
        if kw in sk:
            return kw
    return None


class StoryDatabase:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._local = threading.local()

    # ---------- 连接管理 ----------

    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.path, check_same_thread=False)
            con.execute("PRAGMA busy_timeout=30000")
            con.execute("PRAGMA journal_mode=WAL")
            con.row_factory = sqlite3.Row
            self._local.con = con
        return con

    def has_tables(self) -> bool:
        """库文件存在但尚无表（预热线程等意外创建的空文件）时视为无数据。"""
        try:
            return self._con().execute(
                "SELECT 1 FROM sqlite_master WHERE type='table'"
                " AND name='stories'").fetchone() is not None
        except sqlite3.Error:
            return False

    def commit(self) -> None:
        self._con().commit()

    def close(self) -> None:
        con = getattr(self._local, "con", None)
        if con is not None:
            con.close()
            self._local.con = None

    def create_schema(self) -> None:
        self._con().executescript(SCHEMA)
        # 迁移：文件内容签名列（用于检测 CN/JP 文件更新后重导）
        cols = {r[1] for r in self._con().execute("PRAGMA table_info(stories)")}
        if "sig" not in cols:
            self._con().execute("ALTER TABLE stories ADD COLUMN sig TEXT")
        # 迁移：剧情归属团体列（空查询按团体筛选时用 SQL 直接过滤）
        gcols = {r[1] for r in self._con().execute("PRAGMA table_info(stories)")}
        if "group_name" not in gcols:
            self._con().execute("ALTER TABLE stories ADD COLUMN group_name TEXT")
        # 迁移：译文推断标记列（小节行数不等/同文回填的译文可能有误）
        lcols = {r[1] for r in self._con().execute("PRAGMA table_info(lines)")}
        if "cn_inferred" not in lcols:
            self._con().execute(
                "ALTER TABLE lines ADD COLUMN cn_inferred INTEGER NOT NULL DEFAULT 0")
        self._con().commit()

    # ---------- 写入（导入期） ----------

    def insert_story(self, fields: dict) -> int:
        cur = self._con().execute(
            "INSERT INTO stories (story_type, story_key, episode_id, episode_title, chapter,"
            " part, group_name, character_name, event_id, release_order, release_date,"
            " release_date_exact, file_jp, file_cn, sig)"
            " VALUES (:story_type,:story_key,:episode_id,:episode_title,:chapter,:part,"
            " :group_name,:character_name,:event_id,:release_order,:release_date,"
            " :release_date_exact,:file_jp,:file_cn,:sig)",
            fields)
        return int(cur.lastrowid)

    def delete_story_by_file(self, file_jp: str) -> int:
        """删除某文件已导入的剧情与台词（重导前清理）。返回删除的故事数。"""
        with self._con():
            cur = self._con().execute(
                "DELETE FROM lines WHERE story_id IN"
                " (SELECT id FROM stories WHERE file_jp=?)", (file_jp,))
            cur = self._con().execute("DELETE FROM stories WHERE file_jp=?", (file_jp,))
        return cur.rowcount

    def insert_lines(self, rows: list[tuple]) -> None:
        self._con().executemany(
            "INSERT INTO lines (story_id, line_no, speaker, unit, text_raw, text_norm,"
            " text_reading, text_cn, part, is_marker, cn_inferred)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            rows)

    # ---------- 读取（查询期） ----------

    def _record(self, row: sqlite3.Row) -> DialogueRecord:
        return DialogueRecord(**{k: row[k] for k in row.keys()})

    def count_lines(self, exclude_markers: bool = True) -> int:
        q = "SELECT COUNT(*) FROM lines" + (" WHERE is_marker=0" if exclude_markers else "")
        return int(self._con().execute(q).fetchone()[0])

    def iter_lines(self, exclude_markers: bool = True, after_id: int = 0):
        conds = []
        params: list = []
        if exclude_markers:
            conds.append("l.is_marker=0")
        if after_id:
            conds.append("l.id > ?")
            params.append(after_id)
        q = _SELECT + (" WHERE " + " AND ".join(conds) if conds else "")
        for row in self._con().execute(q, params):
            yield self._record(row)

    def query_lines(self, ids: list[int]) -> list[DialogueRecord]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        cur = self._con().execute(_SELECT + f" WHERE l.id IN ({marks})", ids)
        return [self._record(r) for r in cur]

    def get_line(self, line_id: int) -> DialogueRecord | None:
        row = self._con().execute(_SELECT + " WHERE l.id = ?", (line_id,)).fetchone()
        return self._record(row) if row else None

    def cache_stories(self) -> dict[int, dict]:
        """stories 元数据全量缓存（仅 4282 行，~数百 KB）：light_rows 免 JOIN。

        含按剧情归属推断的团体（story_key 中 活动/卡面/我的世界 的团体标记，
        主线按章节号），供团体筛选使用——普通角色台词无行级单位标注。
        库尚未建表时返回空缓存且不记住结果，下次调用自动重试。
        """
        import re as _re
        try:
            cache = {}
            for r in self._con().execute(
                    "SELECT id, story_type, story_key, event_id, release_order,"
                    " release_date FROM stories"):
                sk = r["story_key"] or ""
                g = None
                m = _re.search(r"[（(](Ln|MMJ|VBS|WxS|N25|VS)[_)）]", sk)
                if m:
                    g = m.group(1)
                else:
                    m = _re.search(r"(?:^|\s)(Ln|MMJ|VBS|WxS|N25|VS)[_\s]", sk)
                    if m:
                        g = m.group(1)
                    elif r["story_type"] == "main":
                        mm = _re.match(r"(\d)", sk)
                        if mm:
                            g = {1: "VS", 2: "Ln", 3: "MMJ", 4: "VBS",
                                 5: "WxS", 6: "N25"}.get(int(mm.group(1)))
                    else:
                        # 标题关键词归属（Memories 等无括号团体码的活动标题）：
                        # 25時、ナイトコードで。→N25 等
                        g = _GROUP_TITLE_KEYWORDS.get(_group_title_key(sk))
                cache[r["id"]] = {"story_type": r["story_type"],
                                  "event_id": r["event_id"],
                                  "release_order": r["release_order"],
                                  "release_date": r["release_date"],
                                  "group_name": g}
            # 回填 stories.group_name 列（一次性，供 SQL 团体过滤使用）
            try:
                self._con().executemany(
                    "UPDATE stories SET group_name=? WHERE id=? AND group_name IS NULL",
                    [(g, sid) for sid, d in cache.items() if (g := d["group_name"])])
                self._con().commit()
            except sqlite3.OperationalError:
                pass
        except sqlite3.OperationalError:
            return {}
        self._story_cache = cache
        return cache

    @property
    def story_cache(self) -> dict[int, dict]:
        cache = getattr(self, "_story_cache", None)
        if not cache:
            cache = self.cache_stories()  # 空缓存（含库刚建好）时重取
        return cache

    def light_rows(self, ids: list[int]) -> dict[int, dict]:
        """轻量行（评分/筛选/排序用，不含文本）：lines 单表查询 + 缓存 stories 合并。"""
        if not ids:
            return {}
        stories = self.story_cache
        out: dict[int, dict] = {}
        con = self._con()
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            marks = ",".join("?" * len(chunk))
            cur = con.execute(
                "SELECT id, speaker, unit, story_id FROM lines"
                f" WHERE id IN ({marks})", chunk)
            for r in cur:
                s = stories.get(r["story_id"], {})
                out[r["id"]] = {"speaker": r["speaker"], "unit": r["unit"],
                                "story_type": s.get("story_type"),
                                "event_id": s.get("event_id"),
                                "release_order": s.get("release_order", 0),
                                "release_date": s.get("release_date"),
                                "group_name": s.get("group_name")}
        return out

    def get_context(self, line_id: int, before: int = 2, after: int = 2) -> list[DialogueRecord]:
        """该台词前后几句（含标记行，UC-05 上下文）。"""
        line = self.get_line(line_id)
        if line is None:
            return []
        cur = self._con().execute(
            _SELECT + " WHERE l.story_id=? AND l.line_no BETWEEN ? AND ? ORDER BY l.line_no",
            (line.story_id, line.line_no - before, line.line_no + after))
        return [self._record(r) for r in cur]

    def integrity_check(self) -> bool:
        try:
            ok = self._con().execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            has_lines = self._con().execute("SELECT 1 FROM lines LIMIT 1").fetchone() is not None
            return ok and has_lines
        except Exception:
            return False

    def set_meta(self, key: str, value: str) -> None:
        self._con().execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)", (key, value))

    def get_meta(self, key: str) -> str | None:
        row = self._con().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None
