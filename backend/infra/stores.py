"""用户数据持久化（对应设计 6.3 stores.py 与 7.3 表结构）。"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

DEFAULT_SETTINGS = {
    "tolerance": "weak",
    "contraction_enabled": True,
    "kana_kanji_enabled": True,   # 假名↔汉字表记互通（默认开启）
    "default_sort": "relevance",
    "tiebreak_release_order": "asc",   # 相关度同分时实装时间方向：asc 早在前 / desc 晚在前
    "default_sort_order": "desc",   # 排序方向：desc 高→低/新→旧；asc 低→高/旧→新
    "furigana_enabled": True,
    "wildcard_symbol": "〜",
    "copy_with_translation": True,
    "copy_with_furigana": False,
    "context_translation_enabled": False,   # 详情上下文显示译文（默认隐藏）
    "default_story_types": [],              # 默认剧情类型筛选（搜索页/清单页共用）
    "default_groups": [],                   # 默认团体筛选
    "page_size": 50,
    "summary_batch_size": 10,
    "ambiguous_search_enabled": False,      # 无法按语法结构判断的条目默认不可搜索
    "summary_top_n": 5,
    "lan_access": False,
    "port": 8000,
    "theme_color": "#409eff",  # 主题色：默认蓝 / PJSK 角色·团体代表色
    "repo_url": "https://github.com/ci-ke/ProjectSekai-story",
    "mirror_url": "https://gitee.com/ci-ke/ProjectSekai-story",
}


class FavoritesStore:
    """收藏持久化：同一例句可按不同搜索关键词重复收藏（主键 = 例句+关键词）。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.execute("PRAGMA busy_timeout=30000")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS favorites (line_id INTEGER NOT NULL,"
            " query TEXT NOT NULL DEFAULT '', saved_at TEXT NOT NULL,"
            " note TEXT, category TEXT, categories TEXT,"
            " PRIMARY KEY (line_id, query))")
        # 迁移：旧表主键为 line_id（或缺少 query 列）→ 重建为 (line_id, query)
        fcols = {r[1]: r for r in self.con.execute("PRAGMA table_info(favorites)")}
        need_rebuild = False
        if "query" not in fcols:
            need_rebuild = True
        else:
            pks = [n for n, r in fcols.items() if r[5]]
            if pks != ["line_id", "query"]:
                need_rebuild = True
        if need_rebuild:
            qcol = "query" if "query" in fcols else "''"
            ncol = "note" if "note" in fcols else "NULL"
            ccol = "category" if "category" in fcols else "NULL"
            self.con.executescript(f"""
                CREATE TABLE favorites_new (line_id INTEGER NOT NULL,
                  query TEXT NOT NULL DEFAULT '', saved_at TEXT NOT NULL,
                  note TEXT, category TEXT, categories TEXT,
                  PRIMARY KEY (line_id, query));
                INSERT OR IGNORE INTO favorites_new
                    (line_id, query, saved_at, note, category)
                  SELECT line_id, COALESCE({qcol}, ''), saved_at,
                         {ncol}, {ccol} FROM favorites;
                DROP TABLE favorites;
                ALTER TABLE favorites_new RENAME TO favorites;
            """)
        # 迁移：备注/分类列（本版本新增）
        fcols2 = {r[1] for r in self.con.execute("PRAGMA table_info(favorites)")}
        if "note" not in fcols2:
            self.con.execute("ALTER TABLE favorites ADD COLUMN note TEXT")
        if "category" not in fcols2:
            self.con.execute("ALTER TABLE favorites ADD COLUMN category TEXT")
        if "categories" not in fcols2:
            self.con.execute("ALTER TABLE favorites ADD COLUMN categories TEXT")
            # 旧单分类值迁移为多分类（JSON 数组）
            self.con.execute(
                "UPDATE favorites SET categories = json_array(category)"
                " WHERE category IS NOT NULL AND category != ''")
        self.con.commit()

    def add(self, line_id: int, query: str | None = None,
            categories: list[str] | None = None) -> None:
        q = query or ""
        cur = self.con.execute(
            "INSERT OR IGNORE INTO favorites (line_id, query, saved_at)"
            " VALUES (?, ?, datetime('now'))", (line_id, q))
        if categories and cur.rowcount == 0:
            # 已收藏：合并新增分类（去重）
            row = self.con.execute(
                "SELECT categories FROM favorites WHERE line_id=? AND query=?",
                (line_id, q)).fetchone()
            cur_cats = self._parse_categories(row[0]) if row else []
            merged = list(dict.fromkeys(cur_cats + [c for c in categories if c]))
            self.con.execute(
                "UPDATE favorites SET categories=? WHERE line_id=? AND query=?",
                (json.dumps(merged, ensure_ascii=False), line_id, q))
        elif categories:
            self.con.execute(
                "UPDATE favorites SET categories=? WHERE line_id=? AND query=?",
                (json.dumps([c for c in categories if c], ensure_ascii=False),
                 line_id, q))
        self.con.commit()

    def remove(self, line_id: int, query: str | None = None) -> None:
        """query 给定时只移除该关键词的收藏；None 移除该例句的全部收藏。"""
        if query:
            self.con.execute(
                "DELETE FROM favorites WHERE line_id=? AND query=?",
                (line_id, query))
        else:
            self.con.execute("DELETE FROM favorites WHERE line_id=?", (line_id,))
        self.con.commit()

    def update_entry(self, line_id: int, query: str | None,
                     note: str | None, categories: list[str] | None) -> bool:
        cur = self.con.execute(
            "UPDATE favorites SET note=?, categories=? WHERE line_id=? AND query=?",
            (note or None,
             json.dumps([c for c in (categories or []) if c], ensure_ascii=False),
             line_id, query or ""))
        self.con.commit()
        return cur.rowcount > 0

    @staticmethod
    def _parse_categories(raw: str | None) -> list[str]:
        if not raw:
            return []
        try:
            v = json.loads(raw)
            return [x for x in v if isinstance(x, str) and x]
        except Exception:
            return []

    def all(self) -> list[tuple[int, str | None, str | None, list[str]]]:
        rows = self.con.execute(
            "SELECT line_id, query, note, categories FROM favorites"
            " ORDER BY saved_at DESC").fetchall()
        return [(r[0], r[1] or None, r[2], self._parse_categories(r[3])) for r in rows]

    def line_ids_with_category(self, category: str) -> set[int]:
        """带某分类的收藏例句行号集合（清单「收藏优先显示」用）。"""
        return {i for i, _q, _n, cats in self.all() if category in cats}

    def categories_for(self, line_ids: list[int]) -> dict[int, list[str]]:
        """每例句全部收藏行的分类并集（判断「是否带某清单标签」）。"""
        if not line_ids:
            return {}
        marks = ",".join("?" * len(line_ids))
        rows = self.con.execute(
            f"SELECT line_id, categories FROM favorites WHERE line_id IN ({marks})",
            line_ids).fetchall()
        out: dict[int, list[str]] = {}
        for lid, raw in rows:
            for c in self._parse_categories(raw):
                if c not in out.setdefault(lid, []):
                    out[lid].append(c)
        return out

    def queries_for(self, line_ids: list[int]) -> dict[int, list[str | None]]:
        """每例句已收藏的关键词列表（判断「是否已在当前关键词下收藏」）。"""
        if not line_ids:
            return {}
        marks = ",".join("?" * len(line_ids))
        rows = self.con.execute(
            f"SELECT line_id, query FROM favorites WHERE line_id IN ({marks})",
            line_ids).fetchall()
        out: dict[int, list[str | None]] = {}
        for lid, q in rows:
            out.setdefault(lid, []).append(q or None)
        return out

    def contains(self, line_ids: list[int]) -> set[int]:
        if not line_ids:
            return set()
        marks = ",".join("?" * len(line_ids))
        rows = self.con.execute(f"SELECT line_id FROM favorites WHERE line_id IN ({marks})",
                                line_ids).fetchall()
        return {r[0] for r in rows}


class PinnedStore:
    """例句置顶：与所在清单和条目都有关（(清单, 条目, 例句) 三元组）。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.execute("PRAGMA busy_timeout=30000")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS pins (checklist_id TEXT NOT NULL,"
            " entry_id TEXT NOT NULL, line_id INTEGER NOT NULL,"
            " saved_at TEXT NOT NULL,"
            " PRIMARY KEY (checklist_id, entry_id, line_id))")
        self.con.commit()

    def add(self, checklist_id: str, entry_id: str, line_id: int) -> None:
        self.con.execute(
            "INSERT OR IGNORE INTO pins (checklist_id, entry_id, line_id, saved_at)"
            " VALUES (?,?,?,datetime('now'))", (checklist_id, entry_id, line_id))
        self.con.commit()

    def remove(self, checklist_id: str, entry_id: str, line_id: int) -> None:
        self.con.execute(
            "DELETE FROM pins WHERE checklist_id=? AND entry_id=? AND line_id=?",
            (checklist_id, entry_id, line_id))
        self.con.commit()

    def ids_for(self, checklist_id: str, entry_id: str) -> set[int]:
        rows = self.con.execute(
            "SELECT line_id FROM pins WHERE checklist_id=? AND entry_id=?",
            (checklist_id, entry_id)).fetchall()
        return {r[0] for r in rows}


class TranslationErrorStore:
    """用户报告「翻译有误」的行级标记（个性化配置，与收藏同模式）。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.execute("PRAGMA busy_timeout=30000")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS translation_errors"
            " (line_id INTEGER PRIMARY KEY, saved_at TEXT NOT NULL)")

    def add(self, line_id: int) -> None:
        self.con.execute(
            "INSERT OR IGNORE INTO translation_errors (line_id, saved_at)"
            " VALUES (?, datetime('now'))", (line_id,))
        self.con.commit()

    def remove(self, line_id: int) -> None:
        self.con.execute("DELETE FROM translation_errors WHERE line_id=?", (line_id,))
        self.con.commit()

    def contains(self, line_ids: list[int]) -> set[int]:
        if not line_ids:
            return set()
        marks = ",".join("?" * len(line_ids))
        rows = self.con.execute(
            f"SELECT line_id FROM translation_errors WHERE line_id IN ({marks})",
            line_ids).fetchall()
        return {r[0] for r in rows}


class SettingsStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> dict:
        settings = dict(DEFAULT_SETTINGS)
        if self.path.exists():
            try:
                settings.update(json.loads(self.path.read_text(encoding="utf-8")))
            except Exception:
                pass
        return settings

    def save(self, settings: dict) -> None:
        merged = dict(DEFAULT_SETTINGS)
        merged.update(settings)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)  # 原子写


class ChecklistStore:
    """自定义清单持久化（SQLite：checklists + entries，设计 7.3）。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.execute("PRAGMA busy_timeout=30000")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript("""
        CREATE TABLE IF NOT EXISTS checklists (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS entries (
          id TEXT PRIMARY KEY,
          checklist_id TEXT NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
          expression TEXT NOT NULL, note TEXT, reading TEXT, ord INTEGER NOT NULL,
          query TEXT,
          UNIQUE(checklist_id, expression, query));
        """)
        # 迁移：实际查询列（旧库无此列时追加）
        cols = {r[1] for r in self.con.execute("PRAGMA table_info(entries)")}
        if "query" not in cols:
            self.con.execute("ALTER TABLE entries ADD COLUMN query TEXT")
        # 迁移：歧义条目标记（1=歧义，0=非歧义；旧 searchable 列转换为 ambiguous）
        if "ambiguous" not in cols:
            self.con.execute("ALTER TABLE entries ADD COLUMN ambiguous INTEGER NOT NULL DEFAULT 0")
            if "searchable" in cols:
                self.con.execute("UPDATE entries SET ambiguous = CASE "
                                 "WHEN searchable = 1 THEN 0 ELSE 1 END")
        # 迁移：去重键从 (清单,表达) 升级为 (清单,表达,实际查询)——
        # 显示与实际查询都相同才视为重复（旧库重建表）
        old_unique = False
        # index_list 列序：seq, name, unique, origin, partial（连接未设 row_factory，按元组取）
        for idx in self.con.execute("PRAGMA index_list(entries)"):
            if idx[2] and idx[3] == "u":
                icols = [r[2] for r in self.con.execute(
                    f"PRAGMA index_info({idx[1]})")]
                if icols == ["checklist_id", "expression"]:
                    old_unique = True
        if old_unique:
            self.con.executescript("""
                CREATE TABLE entries_new (
                  id TEXT PRIMARY KEY,
                  checklist_id TEXT NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
                  expression TEXT NOT NULL, note TEXT, reading TEXT, ord INTEGER NOT NULL,
                  query TEXT,
                  UNIQUE(checklist_id, expression, query));
                INSERT INTO entries_new (id, checklist_id, expression, note, reading, ord, query)
                  SELECT id, checklist_id, expression, note, reading, ord, query FROM entries;
                DROP TABLE entries;
                ALTER TABLE entries_new RENAME TO entries;
            """)
        # 迁移：清单排序列（旧库按创建顺序补全）
        ccols = {r[1] for r in self.con.execute("PRAGMA table_info(checklists)")}
        if "ord" not in ccols:
            self.con.execute("ALTER TABLE checklists ADD COLUMN ord INTEGER")
            self.con.execute("UPDATE checklists SET ord = rowid WHERE ord IS NULL")
        self.con.commit()

    def list(self) -> list[dict]:
        rows = self.con.execute("SELECT id, name, description FROM checklists"
                                " ORDER BY ord, created_at").fetchall()
        return [{"id": r[0], "name": r[1], "description": r[2]} for r in rows]

    def reorder(self, ids: list[str]) -> None:
        """按给定顺序重排自定义清单（拖拽排序）。"""
        with self.con:
            for i, cid in enumerate(ids):
                self.con.execute("UPDATE checklists SET ord=? WHERE id=?", (i, cid))

    def get(self, checklist_id: str) -> dict | None:
        row = self.con.execute("SELECT id, name, description FROM checklists WHERE id=?",
                               (checklist_id,)).fetchone()
        if row is None:
            return None
        erows = self.con.execute(
            "SELECT id, expression, note, reading, ord, query, ambiguous FROM entries"
            " WHERE checklist_id=? ORDER BY ord", (checklist_id,)).fetchall()
        entries = []
        for r in erows:
            d = {"id": r[0], "expression": r[1], "note": r[2],
                 "reading": r[3], "ord": r[4]}
            if r[5]:
                d["query"] = r[5]
            d["ambiguous"] = bool(r[6])
            entries.append(d)
        return {"id": row[0], "name": row[1], "description": row[2],
                "entries": entries}

    def save_checklist(self, checklist: dict, entries: list[dict]) -> None:
        """upsert 清单与全部条目（事务）。"""
        with self.con:
            self.con.execute(
                "INSERT INTO checklists (id, name, description, created_at, updated_at, ord)"
                " VALUES (?,?,?,datetime('now'),datetime('now'),"
                " COALESCE((SELECT MAX(ord) FROM checklists), 0) + 1)"
                " ON CONFLICT(id) DO UPDATE SET name=excluded.name,"
                " description=excluded.description, updated_at=datetime('now')",
                (checklist["id"], checklist["name"], checklist.get("description")))
            self.con.execute("DELETE FROM entries WHERE checklist_id=?", (checklist["id"],))
            self.con.executemany(
                "INSERT INTO entries (id, checklist_id, expression, note, reading, ord, query,"
                " ambiguous) VALUES (?,?,?,?,?,?,?,?)",
                [(e["id"], checklist["id"], e["expression"], e.get("note"),
                  e.get("reading"), i, e.get("query"),
                  1 if e.get("ambiguous") else 0)
                 for i, e in enumerate(entries)])

    def delete(self, checklist_id: str) -> bool:
        cur = self.con.execute("DELETE FROM checklists WHERE id=?", (checklist_id,))
        self.con.commit()
        return cur.rowcount > 0

    def exists(self, checklist_id: str) -> bool:
        return self.con.execute("SELECT 1 FROM checklists WHERE id=?",
                                (checklist_id,)).fetchone() is not None
