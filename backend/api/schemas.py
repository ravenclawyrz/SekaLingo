"""Pydantic 请求模型（与前端 TS 类型一一对应，详细设计 5.2）。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class FilterCriteria(BaseModel):
    storyTypes: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)
    eventIds: list[int] = Field(default_factory=list)
    startDate: str | None = None
    endDate: str | None = None


class SortSpec(BaseModel):
    key: str = "relevance"     # relevance / release
    order: str = "desc"        # asc / desc


class SearchRequest(BaseModel):
    query: str
    tolerance: str | None = None
    contractionEnabled: bool | None = None
    kanaKanjiEnabled: bool | None = None
    filters: FilterCriteria | None = None
    sort: SortSpec | None = None
    page: int = 1
    pageSize: int = 50


class FavoriteIn(BaseModel):
    lineId: int
    query: str | None = None   # 搜索来源关键词（通过什么查询收藏的）
    categories: list[str] | None = None   # 分类（可多个；清单收藏自动加「来自清单xxx」）


class FavoriteUpdateIn(BaseModel):
    query: str | None = None   # 定位哪条收藏（例句+关键词）
    note: str | None = None    # 备注
    categories: list[str] | None = None  # 分类（可多个）


class SettingsIn(BaseModel):
    # 键名与 GET /api/settings 返回一致（snake_case，前端原样回传）
    tolerance: str | None = None
    contraction_enabled: bool | None = None
    kana_kanji_enabled: bool | None = None
    default_sort: str | None = None
    tiebreak_release_order: str | None = None   # 相关度同分时实装时间方向
    default_sort_order: str | None = None
    furigana_enabled: bool | None = None
    wildcard_symbol: str | None = None
    copy_with_translation: bool | None = None
    copy_with_furigana: bool | None = None
    context_translation_enabled: bool | None = None
    default_story_types: list[str] | None = None
    default_groups: list[str] | None = None
    page_size: int | None = None
    summary_batch_size: int | None = None
    ambiguous_search_enabled: bool | None = None  # 无法按语法结构判断的条目可搜索（默认关）
    summary_top_n: int | None = None
    lan_access: bool | None = None
    port: int | None = None
    repo_url: str | None = None
    theme_color: str | None = None


class ChecklistIn(BaseModel):
    name: str
    description: str | None = None


class EntryIn(BaseModel):
    expression: str
    note: str | None = None
    reading: str | None = None
    query: str | None = None   # 实际查询（留空则按表达检索；支持 变体1/变体2）
    ambiguous: bool | None = None  # 是否歧义条目（默认是；歧义条目按全局设置决定可搜索）


class SummarizeIn(BaseModel):
    offset: int = 0
    limit: int = 10
    sort: str = "relevance"   # relevance / release
    order: str = "desc"       # desc / asc
    filters: FilterCriteria | None = None
    entryIds: list[str] | None = None   # 指定归纳的条目子集（None=全部）


class EntryResultsIn(BaseModel):
    limit: int = 100
    sort: str = "relevance"
    order: str = "desc"
    filters: FilterCriteria | None = None


class PinIn(BaseModel):
    lineId: int
    limit: int = 200
    sort: str = "relevance"
    order: str = "desc"
    filters: FilterCriteria | None = None


class ReorderIn(BaseModel):
    entryIds: list[str] = Field(default_factory=list)


class ImportIn(BaseModel):
    fromId: str
    entryIds: list[str] = Field(default_factory=list)


class ChecklistOrderIn(BaseModel):
    checklistIds: list[str] = Field(default_factory=list)


class ImportChecklistIn(BaseModel):
    name: str
    description: str | None = None
    entries: list[dict] = Field(default_factory=list)
