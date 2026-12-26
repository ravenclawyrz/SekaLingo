"""语法清单服务（UC-12/UC-13，FR-17/FR-18，对应设计 6.4 ChecklistService）。"""
from __future__ import annotations

import uuid

from domain.checklist import Checklist, entry_variants
from domain.query_parser import InputError
from infra.checklist_resources import BuiltinChecklistLoader
from infra.stores import ChecklistStore


class NotFoundError(ValueError):
    pass


class ChecklistService:
    def __init__(self, store: ChecklistStore, builtin: BuiltinChecklistLoader,
                 search_service, pins=None):
        self.store = store
        self.builtin = builtin
        self.search = search_service
        self.pins = pins   # PinnedStore：例句置顶（(清单,条目,例句) 三元组）
        self._builtin_cache: list[Checklist] | None = None

    # ---------- 例句置顶（与清单、条目相关） ----------

    def pin_line(self, checklist_id: str, entry_id: str, line_id: int) -> dict:
        if self.get_checklist(checklist_id) is None:
            raise NotFoundError(f"清单不存在：{checklist_id}")
        if self.pins is None:
            raise InputError("置顶功能不可用")
        self.pins.add(checklist_id, entry_id, line_id)
        return {"pinned": True}

    def unpin_line(self, checklist_id: str, entry_id: str, line_id: int) -> dict:
        if self.pins is None:
            raise InputError("置顶功能不可用")
        self.pins.remove(checklist_id, entry_id, line_id)
        return {"pinned": False}

    # ---------- 清单读取 ----------

    def list_checklists(self) -> list[dict]:
        out = [{"id": c.id, "name": c.name, "description": c.description,
                "builtin": True, "entryCount": len(c.entries)}
               for c in self._builtins()]
        for d in self.store.list():
            full = self.store.get(d["id"])
            out.append({"id": d["id"], "name": d["name"], "description": d["description"],
                        "builtin": False, "entryCount": len(full["entries"]) if full else 0})
        return out

    def get_checklist(self, checklist_id: str) -> dict | None:
        for c in self._builtins():
            if c.id == checklist_id:
                return {"id": c.id, "name": c.name, "description": c.description,
                        "builtin": True,
                        "entries": [_entry_dict(e) for e in c.entries]}
        full = self.store.get(checklist_id)
        if full is None:
            return None
        return {"id": full["id"], "name": full["name"],
                "description": full["description"], "builtin": False,
                "entries": full["entries"]}

    # ---------- 归纳（UC-12） ----------

    def summarize(self, checklist_id: str, offset: int, limit: int,
                  settings: dict, sort_key: str = "relevance",
                  filters: dict | None = None, sort_order: str = "desc",
                  entry_ids: list[str] | None = None) -> dict:
        cl = self.get_checklist(checklist_id)
        if cl is None:
            raise NotFoundError(f"清单不存在：{checklist_id}")
        entries = cl["entries"]
        if entry_ids is not None:
            # 归纳条目子集（按清单内顺序）；不存在的 id 自动忽略
            wanted = set(entry_ids)
            entries = [e for e in entries if e["id"] in wanted]
        if not entries:
            raise InputError("清单为空，请先添加条目")
        offset = max(0, offset)
        batch = entries[offset:offset + limit]
        top_n = int(settings.get("summary_top_n", 5))
        out_entries = []
        for e in batch:
            merged = self._rank(e["expression"], settings, e.get("query"), filters)
            ranked = self._ranked(merged, sort_key, sort_order, settings)
            if self.pins is not None:
                # 置顶优先：本条目下置顶的例句排前，组内保持原排序
                pinned = self.pins.ids_for(checklist_id, e["id"])
                ranked = ([t for t in ranked if t[1].line_id in pinned]
                          + [t for t in ranked if t[1].line_id not in pinned])
            ranked = ranked[:top_n]
            top_items = self._items(ranked, settings)
            if self.pins is not None:
                pinned = self.pins.ids_for(checklist_id, e["id"])
                for it in top_items:
                    it["pinned"] = it["lineId"] in pinned
            out_entries.append({
                "entryId": e["id"], "expression": e["expression"], "note": e["note"],
                "reading": e.get("reading"), "total": len(merged),
                "ambiguous": bool(e.get("ambiguous", False)),
                "top": top_items,
                **({"query": e["query"]} if e.get("query") else {}),
            })
        return {"checklistId": checklist_id, "offset": offset, "total": len(entries),
                "entries": out_entries}

    def entry_results(self, checklist_id: str, entry_id: str, limit: int,
                      settings: dict, sort_key: str = "relevance",
                      filters: dict | None = None,
                      sort_order: str = "desc") -> dict:
        """条目完整命中结果（「展开全部」，UC-12）：与归纳同一套变体拆分与排序逻辑。"""
        cl = self.get_checklist(checklist_id)
        if cl is None:
            raise NotFoundError(f"清单不存在：{checklist_id}")
        entry = next((e for e in cl["entries"] if e["id"] == entry_id), None)
        if entry is None:
            raise NotFoundError(f"条目不存在：{entry_id}")
        merged = self._rank(entry["expression"], settings, entry.get("query"), filters)
        ranked = self._ranked(merged, sort_key, sort_order, settings)
        if self.pins is not None:
            pinned = self.pins.ids_for(checklist_id, entry_id)
            ranked = ([t for t in ranked if t[1].line_id in pinned]
                      + [t for t in ranked if t[1].line_id not in pinned])
        cap = max(1, min(int(limit), 500))
        items = self._items(ranked[:cap], settings)
        if self.pins is not None:
            pinned = self.pins.ids_for(checklist_id, entry_id)
            for it in items:
                it["pinned"] = it["lineId"] in pinned
        return {"entryId": entry_id, "expression": entry["expression"],
                "total": len(merged), "items": items,
                **({"query": entry["query"]} if entry.get("query") else {})}

    # ---------- 内部 ----------

    def _rank(self, expression: str, settings: dict, query: str | None = None,
              filters: dict | None = None) -> dict[int, tuple]:
        """按查询友好化变体（「/」拆分、去可选括号）逐变体检索并按行合并取最优分。

        条目显式填写「实际查询」时按实际查询检索（显示形式仅作展示）；
        filters 为剧情类型/团体/角色等筛选（与搜索页一致）。
        """
        merged: dict[int, tuple] = {}  # line_id -> (score, match)
        for v in entry_variants(query or expression):
            try:
                scored = self.search._execute(v, settings, filters=filters)
            except InputError:
                continue
            for score, m in scored:
                cur = merged.get(m.line_id)
                if cur is None or score < cur[0]:
                    merged[m.line_id] = (score, m)
        return merged

    def _ranked(self, merged: dict[int, tuple], sort_key: str,
                sort_order: str = "desc", settings: dict | None = None) -> list[tuple]:
        """排序：相关度按评分（低分=最优在前），实装时间按 release_order。

        desc：相关度高→低 / 实装新→旧；asc：相关度低→高 / 实装旧→新。
        实装时间相同时按相关度从高到低；相关度同分时按设置
        tiebreak_release_order 决定实装时间方向（默认早在前）。
        """
        vals = list(merged.values())
        if sort_key == "release":
            light = self.search.db.light_rows([m.line_id for _, m in vals])
            vals.sort(key=lambda t: t[0])     # 同实装时间按相关度从高到低
            vals.sort(key=lambda t: light[t[1].line_id]["release_order"],
                      reverse=(sort_order == "desc"))
            return vals
        tie = ((settings or {}).get("tiebreak_release_order")) or "asc"
        if (tie == "desc") != (sort_order == "asc"):
            vals = [(s[:-1] + (-s[-1],), m) for s, m in vals]
        vals.sort(key=lambda t: t[0], reverse=(sort_order == "asc"))
        return vals

    def _items(self, ranked: list[tuple], settings: dict | None = None) -> list[dict]:
        return self.search._fetch_items(ranked, settings)

    # ---------- 自定义清单 CRUD（UC-13） ----------

    def create_checklist(self, name: str, description: str | None) -> dict:
        name = (name or "").strip()
        if not name:
            raise InputError("清单名称不能为空")
        cid = uuid.uuid4().hex
        self.store.save_checklist({"id": cid, "name": name, "description": description}, [])
        return {"id": cid, "name": name, "description": description,
                "builtin": False, "entryCount": 0}

    def update_checklist(self, checklist_id: str, name: str, description: str | None) -> dict:
        self._ensure_custom(checklist_id)
        full = self.store.get(checklist_id)
        name = (name or full["name"]).strip()
        if not name:
            raise InputError("清单名称不能为空")
        entries = [{"id": e["id"], "expression": e["expression"], "note": e.get("note"),
                    "reading": e.get("reading"), "query": e.get("query")}
                   for e in full["entries"]]
        self.store.save_checklist({"id": checklist_id, "name": name,
                                   "description": description}, entries)
        return {"id": checklist_id, "name": name, "description": description,
                "builtin": False, "entryCount": len(entries)}

    def delete_checklist(self, checklist_id: str) -> None:
        self._ensure_custom(checklist_id)
        self.store.delete(checklist_id)

    def export_checklist(self, checklist_id: str) -> dict:
        """导出清单为 JSON 结构（含内置清单，便于备份/分享）。"""
        cl = self.get_checklist(checklist_id)
        if cl is None:
            raise NotFoundError(f"清单不存在：{checklist_id}")
        return {
            "name": cl["name"],
            "description": cl.get("description"),
            "builtin": cl["builtin"],
            "entries": [{"expression": e["expression"], "note": e.get("note"),
                         "reading": e.get("reading"),
                         **({"query": e["query"]} if e.get("query") else {}),
                         **({"ambiguous": e["ambiguous"]}
                            if e.get("ambiguous") is not None else {})}
                        for e in cl["entries"]],
        }

    def import_checklist(self, data: dict) -> dict:
        """从 JSON 结构导入为新自定义清单（条目校验去重，无效条目跳过）。"""
        name = (data.get("name") or "").strip()
        if not name:
            raise InputError("清单名称不能为空")
        cid = uuid.uuid4().hex
        cl = Checklist(id=cid, name=name, entries=[])
        imported = skipped = 0
        for e in data.get("entries") or []:
            if not isinstance(e, dict) or not (e.get("expression") or "").strip():
                skipped += 1
                continue
            entry, errors = cl.add_entry(e["expression"], e.get("note"),
                                         e.get("reading"),
                                         query=(e.get("query") or "").strip() or None,
                                         ambiguous=e.get("ambiguous"))
            if errors:
                skipped += 1
            else:
                imported += 1
        self.store.save_checklist(
            {"id": cid, "name": name, "description": data.get("description")},
            [{"id": e.id, "expression": e.expression, "note": e.note,
              "reading": e.reading, "query": e.query} for e in cl.entries])
        return {"id": cid, "name": name, "imported": imported, "skipped": skipped}

    def reorder_checklists(self, checklist_ids: list[str]) -> dict:
        """自定义清单拖拽排序：必须包含全部自定义清单。"""
        ids = [r["id"] for r in self.store.list()]
        if not checklist_ids or set(checklist_ids) != set(ids):
            raise InputError("排序必须包含全部自定义清单且不能重复")
        self.store.reorder(checklist_ids)
        return {"reordered": True}

    # ---------- 条目 CRUD ----------

    def add_entry(self, checklist_id: str, expression: str, note: str | None,
                  reading: str | None, query: str | None = None,
                  ambiguous: bool | None = None) -> dict:
        full = self._ensure_custom(checklist_id)
        cl = Checklist(id=checklist_id, name=full["name"],
                       entries=[])
        for e in full["entries"]:
            cl.entries.append(_entry(e))
        entry, errors = cl.add_entry(expression, note, reading, query=query,
                                     ambiguous=ambiguous)
        if errors:
            raise InputError("；".join(errors))
        self._persist(checklist_id, full, cl)
        out = {"id": entry.id, "expression": entry.expression, "note": entry.note,
               "reading": entry.reading}
        if entry.query:
            out["query"] = entry.query
        out["ambiguous"] = entry.ambiguous
        return out

    def update_entry(self, checklist_id: str, entry_id: str, expression: str,
                     note: str | None, reading: str | None,
                     query: str | None = None,
                     ambiguous: bool | None = None) -> dict:
        full = self._ensure_custom(checklist_id)
        cl = Checklist(id=checklist_id, name=full["name"], entries=[])
        for e in full["entries"]:
            cl.entries.append(_entry(e))
        idx = next((i for i, e in enumerate(cl.entries) if e.id == entry_id), None)
        if idx is None:
            raise NotFoundError(f"条目不存在：{entry_id}")
        old_amb = cl.entries[idx].ambiguous   # 弹出前记录原值（歧义未传时保留）
        cl.entries.pop(idx)
        entry, errors = cl.add_entry(expression, note, reading,
                                     entry_id=entry_id, query=query,
                                     ambiguous=old_amb if ambiguous is None else ambiguous)
        if errors:
            raise InputError("；".join(errors))
        cl.entries.pop()                      # add_entry 追加到末尾，移回原位置
        cl.entries.insert(idx, entry)         # 编辑后保持原有排序位置
        self._persist(checklist_id, full, cl)
        out = {"id": entry.id, "expression": entry.expression, "note": entry.note,
               "reading": entry.reading}
        if entry.query:
            out["query"] = entry.query
        out["ambiguous"] = entry.ambiguous
        return out

    def delete_entry(self, checklist_id: str, entry_id: str) -> None:
        full = self._ensure_custom(checklist_id)
        cl = Checklist(id=checklist_id, name=full["name"], entries=[])
        for e in full["entries"]:
            cl.entries.append(_entry(e))
        if not cl.remove_entry(entry_id):
            raise NotFoundError(f"条目不存在：{entry_id}")
        self._persist(checklist_id, full, cl)

    def copy_entry(self, checklist_id: str, entry_id: str) -> dict:
        """复制条目：内容（实际查询等）原样复制，表达加「（副本）」后缀防重复，
        插入到原条目正下方。"""
        full = self._ensure_custom(checklist_id)
        cl = Checklist(id=checklist_id, name=full["name"], entries=[])
        for e in full["entries"]:
            cl.entries.append(_entry(e))
        src_idx = next((i for i, e in enumerate(cl.entries) if e.id == entry_id),
                       None)
        if src_idx is None:
            raise NotFoundError(f"条目不存在：{entry_id}")
        src = cl.entries[src_idx]
        base = src.expression
        existing = {(x.expression, x.query or None) for x in cl.entries}
        new_expr = f"{base}（副本）"
        n = 2
        while (new_expr, src.query or None) in existing:
            new_expr = f"{base}（副本{n}）"
            n += 1
        entry, errors = cl.add_entry(new_expr, src.note, src.reading,
                                     query=src.query,
                                     ambiguous=src.ambiguous)
        if errors:
            raise InputError("；".join(errors))
        cl.entries.pop()                      # add_entry 追加到末尾，移到原条目下方
        cl.entries.insert(src_idx + 1, entry)
        self._persist(checklist_id, full, cl)
        out = {"id": entry.id, "expression": entry.expression, "note": entry.note,
               "reading": entry.reading}
        if entry.query:
            out["query"] = entry.query
        out["ambiguous"] = entry.ambiguous
        return out

    def reorder_entries(self, checklist_id: str, entry_ids: list[str]) -> dict:
        """条目拖拽排序（UC-13）：必须包含该清单的全部条目，按给定顺序持久化。"""
        full = self._ensure_custom(checklist_id)
        by_id = {e["id"]: e for e in full["entries"]}
        if not entry_ids or set(entry_ids) != set(by_id):
            raise InputError("排序必须包含该清单的全部条目且不能重复")
        cl = Checklist(id=checklist_id, name=full["name"], entries=[])
        for eid in entry_ids:
            cl.entries.append(_entry(by_id[eid]))
        self._persist(checklist_id, full, cl)
        return {"reordered": True}

    def import_entries(self, checklist_id: str, from_id: str,
                       entry_ids: list[str]) -> dict:
        """从内置或其他自定义清单导入条目（UC-13）：跳过重复表达。"""
        full = self._ensure_custom(checklist_id)
        if from_id == checklist_id:
            raise InputError("不能从自身清单导入")
        src = self.get_checklist(from_id)
        if src is None:
            raise NotFoundError(f"源清单不存在：{from_id}")
        by_id = {e["id"]: e for e in src["entries"]}
        cl = Checklist(id=checklist_id, name=full["name"], entries=[])
        for e in full["entries"]:
            cl.entries.append(_entry(e))
        imported, skipped = 0, 0
        for eid in entry_ids:
            e = by_id.get(eid)
            if e is None:
                skipped += 1
                continue
            if any(x.expression == e["expression"]
                   and (x.query or None) == (e.get("query") or None)
                   for x in cl.entries):
                skipped += 1
                continue
            entry, errors = cl.add_entry(e["expression"], e.get("note"),
                                         e.get("reading"), query=e.get("query"),
                                         ambiguous=e.get("ambiguous"))
            if errors:
                skipped += 1
            else:
                imported += 1
        self._persist(checklist_id, full, cl)
        return {"imported": imported, "skipped": skipped}

    # ---------- 内部 ----------

    def _builtins(self) -> list[Checklist]:
        if self._builtin_cache is None:
            self._builtin_cache = self.builtin.load_all()
        return self._builtin_cache

    def _ensure_custom(self, checklist_id: str) -> dict:
        for c in self._builtins():
            if c.id == checklist_id:
                raise InputError("内置清单不可修改")
        full = self.store.get(checklist_id)
        if full is None:
            raise NotFoundError(f"清单不存在：{checklist_id}")
        return full

    def _persist(self, checklist_id: str, full: dict, cl: Checklist) -> None:
        entries = [{"id": e.id, "expression": e.expression, "note": e.note,
                    "reading": e.reading, "query": e.query,
                    "ambiguous": e.ambiguous} for e in cl.entries]
        self.store.save_checklist({"id": checklist_id, "name": full["name"],
                                   "description": full["description"]}, entries)


def _entry(d: dict):
    from domain.checklist import ChecklistEntry
    return ChecklistEntry(id=d["id"], expression=d["expression"], note=d.get("note"),
                          reading=d.get("reading"), ord=d.get("ord", 0),
                          query=d.get("query"),
                          query_defined=d.get("query") is not None,
                          ambiguous=bool(d.get("ambiguous", False)))


def _entry_dict(e) -> dict:
    """条目字典：query 显式定义时才输出（None = 不可区分，前端不加链接）；
    ambiguous 恒输出（歧义条目按全局设置决定可搜索）。"""
    d = {"id": e.id, "expression": e.expression, "note": e.note,
         "reading": e.reading}
    if getattr(e, "query_defined", False):
        d["query"] = e.query
    d["ambiguous"] = bool(getattr(e, "ambiguous", True))
    return d
