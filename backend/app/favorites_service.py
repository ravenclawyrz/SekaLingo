"""收藏服务（UC-07/08，FR-10）。"""
from __future__ import annotations

from infra.stores import FavoritesStore


class FavoritesService:
    def __init__(self, store: FavoritesStore, db, search_service):
        self.store = store
        self.db = db
        self.search = search_service

    def add(self, line_id: int, query: str | None = None,
            categories: list[str] | None = None) -> bool:
        if self.db.get_line(line_id) is None:
            return False
        self.store.add(line_id, query, categories)
        return True

    def remove(self, line_id: int, query: str | None = None) -> None:
        self.store.remove(line_id, query)

    def update(self, line_id: int, query: str | None,
               note: str | None, categories: list[str] | None) -> bool:
        """更新某条收藏的备注/分类（按 例句+关键词 定位）。"""
        return self.store.update_entry(line_id, query, note, categories)

    def categories_for(self, line_ids: list[int]) -> dict[int, list[str]]:
        return self.store.categories_for(line_ids)

    def list_items(self, settings: dict | None = None) -> list[dict]:
        pairs = self.store.all()
        rows = {r.id: r for r in self.db.query_lines([i for i, _q, _n, _c in pairs])}
        items = []
        for i, q, note, cats in pairs:
            if i not in rows:
                continue
            it = self.search.to_item_from_line(rows[i], settings or {}, spans=None)
            it["favorite"] = True
            it["favoriteQueries"] = [q]
            it["sourceQuery"] = q       # 收藏时的搜索关键词（无则为 null）
            it["note"] = note
            it["categories"] = cats
            items.append(it)
        return items
