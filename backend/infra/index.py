"""n-gram 倒排索引（对应设计 6.3 index.py 与 7.2 表结构）。

postings(gram, channel, line_id, positions)：positions 为 int32 小端 BLOB。
查询优化（性能改造）：
- gram_stats 表记录每个 gram 的行数，供匹配器选择最稀有 gram 作候选种子；
- postings_for_lines 只取候选行的位置，避免解码高频 gram 的完整列表；
- postings() 带 LRU 缓存，热点 gram 反复命中；
- 连接策略：每线程一个连接（查询线程池内复用，线程安全）。
"""
from __future__ import annotations

import sqlite3
import struct
import threading
from collections import OrderedDict
from pathlib import Path

from domain.matcher import InvertedIndexReader

SCHEMA = """
CREATE TABLE IF NOT EXISTS postings (
  gram TEXT NOT NULL,
  channel INTEGER NOT NULL,
  line_id INTEGER NOT NULL,
  positions BLOB NOT NULL,
  PRIMARY KEY (gram, channel, line_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS gram_stats (
  gram TEXT NOT NULL,
  channel INTEGER NOT NULL,
  cnt INTEGER NOT NULL,
  PRIMARY KEY (gram, channel)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
"""

CACHE_SIZE = 1024

# 通道4：说话人索引（角色筛选用）——gram = 说话人原文（空白说话人为 ""），
# positions 恒为空 BLOB，gram_stats.cnt = 该说话人的台词行数
CHANNEL_SPEAKER = 4
# meta key：去重说话人列表（JSON），供 speakers() 免全表 DISTINCT 扫描
META_SPEAKER_LIST = "speaker_list"


def pack_positions(positions: list[int]) -> bytes:
    return struct.pack("<%dI" % len(positions), *positions)


def unpack_positions(blob: bytes) -> list[int]:
    n = len(blob) // 4
    return list(struct.unpack("<%dI" % n, blob))


def pack_spans(spans: list[tuple[int, int]]) -> bytes:
    """通道3 形态标记：[(start, end), ...] 扁平化为 int32 序列。"""
    flat: list[int] = []
    for s, e in spans:
        flat.extend((s, e))
    return struct.pack("<%dI" % len(flat), *flat)


def unpack_spans(blob: bytes) -> list[tuple[int, int]]:
    n = len(blob) // 4
    vals = struct.unpack("<%dI" % n, blob)
    return [(vals[i], vals[i + 1]) for i in range(0, n, 2)]


class InvertedIndex(InvertedIndexReader):
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._local = threading.local()
        self._cache: OrderedDict[tuple[str, int], dict[int, list[int]]] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._channel_state: dict[int, bool] = {}

    # ---------- 连接管理 ----------

    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.path, check_same_thread=False)
            con.execute("PRAGMA busy_timeout=30000")
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA cache_size=-65536")
            # 内存映射读取：postings 走主键 B 树顺序读，mmap 避免 drvfs 随机盘 IO
            con.execute("PRAGMA mmap_size=536870912")
            con.row_factory = sqlite3.Row
            self._local.con = con
        return con

    def commit(self) -> None:
        self._con().commit()

    def close(self) -> None:
        con = getattr(self._local, "con", None)
        if con is not None:
            con.close()
            self._local.con = None

    def create_schema(self) -> None:
        self._con().executescript(SCHEMA)
        self._con().commit()

    # ---------- 写入（构建期） ----------

    def insert_rows(self, rows: list[tuple]) -> None:
        # INSERT OR REPLACE：更新被中断时标记可能落后于已插入的 posting，
        # 恢复构建必须幂等（否则撞主键 UNIQUE constraint failed）
        self._con().executemany(
            "INSERT OR REPLACE INTO postings"
            " (gram, channel, line_id, positions) VALUES (?,?,?,?)", rows)

    def upsert_gram_counts(self, counts: dict[tuple[str, int], int]) -> None:
        """增量更新 gram_stats：存在则累加，否则插入。"""
        self._con().executemany(
            "INSERT INTO gram_stats (gram, channel, cnt) VALUES (?,?,?)"
            " ON CONFLICT(gram, channel) DO UPDATE SET cnt = cnt + excluded.cnt",
            [(g, c, n) for (g, c), n in counts.items()])

    def replace_gram_counts(self, counts: dict[tuple[str, int], int]) -> None:
        """全量构建时重写 gram_stats。"""
        self._con().execute("DELETE FROM gram_stats")
        self._con().executemany("INSERT INTO gram_stats (gram, channel, cnt) VALUES (?,?,?)",
                                [(g, c, n) for (g, c), n in counts.items()])

    def clear_all(self) -> None:
        self._con().execute("DELETE FROM postings")
        self._con().execute("DELETE FROM gram_stats")

    def set_meta(self, key: str, value: str) -> None:
        self._con().execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)",
                            (key, value))

    def get_meta(self, key: str) -> str | None:
        row = self._con().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def has_rows(self) -> bool:
        try:
            return self._con().execute(
                "SELECT 1 FROM postings LIMIT 1").fetchone() is not None
        except sqlite3.Error:  # 空库/构建中的库：视为无数据，由引导页提示更新
            return False

    def channel_empty(self, channel: int) -> bool:
        """该通道是否无数据（如未构建读音通道时 channel 2 为空，跳过查询）。"""
        if channel not in self._channel_state:
            row = self._con().execute(
                "SELECT 1 FROM postings WHERE channel=? LIMIT 1", (channel,)).fetchone()
            self._channel_state[channel] = row is None
        return self._channel_state[channel]

    def reset_channel_state(self) -> None:
        """数据更新后清空通道空态缓存（通道4可能在更新中首次构建）。"""
        self._channel_state.clear()
        self._speakers_list = None

    # ---------- 查询 ----------

    def gram_counts(self, grams: list[str], channel: int) -> dict[str, int]:
        if not grams:
            return {}
        marks = ",".join("?" * len(grams))
        cur = self._con().execute(
            f"SELECT gram, cnt FROM gram_stats WHERE channel=? AND gram IN ({marks})",
            [channel] + list(grams))
        return {r["gram"]: r["cnt"] for r in cur}

    def postings(self, gram: str, channel: int,
                 cap: int | None = None) -> dict[int, list[int]]:
        """完整 posting 列表（候选种子用；高频 gram 请勿调用）。

        通道 1/2：{line_id: [位置...]}；通道 3（形态标记）：{line_id: [(start,end)...]}。
        """
        key = (gram, channel, cap)   # cap 参与缓存键：截断结果不能喂给无截断调用
        with self._cache_lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                return hit
        q = ("SELECT line_id, positions FROM postings WHERE gram=? AND channel=?"
             + (f" LIMIT {int(cap)}" if cap else ""))
        cur = self._con().execute(q, (gram, channel))
        out: dict[int, list] = {}
        for r in cur:
            blob = r["positions"]
            out[int(r["line_id"])] = (unpack_spans(blob) if channel == 3
                                      else unpack_positions(blob))
        with self._cache_lock:
            self._cache[key] = out
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return out

    def line_ids(self, gram: str, channel: int, cap: int | None = None) -> list[int]:
        """只取 gram 命中的行号（不解码 BLOB）。短词形（≤2 字）匹配无需位置验证，
        行号即可构成候选集；位置在分页后仅对当页条目回填。"""
        q = ("SELECT line_id FROM postings WHERE gram=? AND channel=?"
             + (f" LIMIT {int(cap)}" if cap else ""))
        return [int(r[0]) for r in self._con().execute(q, (gram, channel))]

    def postings_for_lines(self, gram: str, channel: int,
                           line_ids: list[int]) -> dict[int, list[int]]:
        """只取候选行的位置（性能关键：避免解码高频 gram 的完整列表）。"""
        if not line_ids:
            return {}
        out: dict[int, list] = {}
        con = self._con()
        for i in range(0, len(line_ids), 500):
            chunk = line_ids[i:i + 500]
            marks = ",".join("?" * len(chunk))
            cur = con.execute(
                f"SELECT line_id, positions FROM postings WHERE gram=? AND channel=?"
                f" AND line_id IN ({marks})", [gram, channel] + chunk)
            for r in cur:
                blob = r["positions"]
                out[int(r["line_id"])] = (unpack_spans(blob) if channel == 3
                                          else unpack_positions(blob))
        return out

    # ---------- 说话人索引（通道4） ----------

    def speaker_ids(self, speaker: str) -> set[int]:
        """某说话人的全部台词行 id（含空白说话人 ""）；通道未构建时返回空集。"""
        if self.channel_empty(CHANNEL_SPEAKER):
            return set()
        return {int(r[0]) for r in self._con().execute(
            "SELECT line_id FROM postings WHERE gram=? AND channel=?",
            (speaker, CHANNEL_SPEAKER))}

    def speakers(self) -> list[str]:
        """全部去重说话人（含空白说话人 ""）；通道未构建时返回空列表。

        优先读构建期写入的 meta（speaker_list JSON），避免每次进程首查
        全表 DISTINCT 扫描（drvfs 冷盘 2.5s）。
        """
        if self.channel_empty(CHANNEL_SPEAKER):
            return []
        cached = getattr(self, "_speakers_list", None)
        if cached is not None:
            return cached
        import json
        raw = self.get_meta(META_SPEAKER_LIST)
        if raw:
            out = json.loads(raw)
        else:
            out = [r[0] for r in self._con().execute(
                "SELECT DISTINCT gram FROM postings WHERE channel=? ORDER BY gram",
                (CHANNEL_SPEAKER,))]
        self._speakers_list = out
        return out

    def speaker_available(self) -> bool:
        """说话人通道是否已构建（未构建时查询走 SQL 兜底路径）。"""
        return not self.channel_empty(CHANNEL_SPEAKER)
