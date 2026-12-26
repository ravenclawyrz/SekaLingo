"""REST 路由（详细设计第 8 节 18 个端点）。"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from api import schemas
from app.checklist_service import NotFoundError
from app.search_service import SortSpec
from domain.query_parser import InputError
from infra.stores import DEFAULT_SETTINGS

router = APIRouter(prefix="/api")


def _container(request: Request):
    return request.app.state.container


def _err(code: str, message: str, status: int = 400):
    return HTTPException(status, detail={"code": code, "message": message})


def _settings(request: Request) -> dict:
    return _container(request).settings_service.all()


# ---------- 查询与详情 ----------

@router.post("/search")
def search(req: schemas.SearchRequest, request: Request):
    c = _container(request)
    settings = _settings(request)
    if req.tolerance:
        settings["tolerance"] = req.tolerance
    if req.contractionEnabled is not None:
        settings["contraction_enabled"] = req.contractionEnabled
    if req.kanaKanjiEnabled is not None:
        settings["kana_kanji_enabled"] = req.kanaKanjiEnabled
    if c.startup_service.verify()["state"] != "ready":
        raise _err("data_not_ready", "请先更新剧情数据", 409)
    try:
        filters = req.filters.model_dump() if req.filters else None
        sort = SortSpec(**req.sort.model_dump()) if req.sort else None
        return c.search_service.search(
            req.query, settings, filters=filters, sort=sort,
            page=req.page, page_size=req.pageSize)
    except InputError as e:
        raise _err("input_invalid", str(e)) from e


@router.get("/lines/{line_id}")
def line_detail(line_id: int, request: Request):
    c = _container(request)
    detail = c.search_service.get_detail(line_id, _settings(request))
    if detail is None:
        raise _err("line_not_found", "例句不存在", 404)
    return detail


# ---------- 收藏 ----------

@router.get("/favorites")
def favorites(request: Request):
    return {"items": _container(request).favorites_service.list_items(_settings(request))}


@router.post("/favorites")
def add_favorite(req: schemas.FavoriteIn, request: Request):
    if not _container(request).favorites_service.add(req.lineId, req.query,
                                                     req.categories):
        raise _err("line_not_found", "例句不存在", 404)
    return {"favorite": True}


@router.put("/favorites/{line_id}")
def update_favorite(line_id: int, req: schemas.FavoriteUpdateIn, request: Request):
    if not _container(request).favorites_service.update(
            line_id, req.query, req.note, req.categories):
        raise _err("line_not_found", "该收藏不存在", 404)
    return {"updated": True}


@router.delete("/favorites/{line_id}")
def remove_favorite(line_id: int, request: Request, query: str | None = None):
    # query 给定时只移除该关键词的收藏；缺省移除该例句全部收藏
    _container(request).favorites_service.remove(line_id, query)
    return {"favorite": False}


# ---------- 翻译错误报告（用户个性化标记） ----------

@router.post("/translation-errors")
def add_translation_error(req: schemas.FavoriteIn, request: Request):
    c = _container(request)
    c.translation_errors_store.add(req.lineId)
    return {"translationError": True}


@router.delete("/translation-errors/{line_id}")
def remove_translation_error(line_id: int, request: Request):
    _container(request).translation_errors_store.remove(line_id)
    return {"translationError": False}


# ---------- 设置 ----------

@router.get("/settings")
def get_settings(request: Request):
    return _settings(request)


@router.get("/speakers")
def search_speakers(request: Request, q: str = "", limit: int = 20):
    """说话人搜索匹配（角色筛选下拉）：q 为空返回出现次数最多的前 limit 个。"""
    return _container(request).search_service.search_speakers(q, max(1, min(limit, 100)))


@router.put("/settings")
def put_settings(req: schemas.SettingsIn, request: Request):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if "tolerance" in updates and updates["tolerance"] not in ("weak", "medium", "strong"):
        raise _err("invalid_settings", "容错级别取值无效")
    tc = updates.get("theme_color")
    if tc is not None:
        ok = (isinstance(tc, str) and len(tc) == 7 and tc.startswith("#")
              and all(c in "0123456789abcdefABCDEF" for c in tc[1:]))
        if not ok:
            raise _err("invalid_settings", "主题色必须是 #rrggbb 格式")
    return _container(request).settings_service.update(updates)


@router.post("/settings/reset")
def reset_settings(request: Request):
    return _container(request).settings_service.reset()


# ---------- 清单 ----------

@router.get("/checklists")
def list_checklists(request: Request):
    return _container(request).checklist_service.list_checklists()


@router.get("/checklists/{checklist_id}")
def get_checklist(checklist_id: str, request: Request):
    try:
        cl = _container(request).checklist_service.get_checklist(checklist_id)
    except Exception:  # noqa: BLE001
        cl = None
    if cl is None:
        raise _err("not_found", "清单不存在", 404)
    return {"checklist": {k: v for k, v in cl.items() if k != "entries"},
            "entries": cl["entries"]}


@router.post("/checklists")
def create_checklist(req: schemas.ChecklistIn, request: Request):
    try:
        return _container(request).checklist_service.create_checklist(
            req.name, req.description)
    except InputError as e:
        raise _err("name_required", str(e)) from e


@router.put("/checklists/{checklist_id}")
def update_checklist(checklist_id: str, req: schemas.ChecklistIn, request: Request):
    try:
        return _container(request).checklist_service.update_checklist(
            checklist_id, req.name, req.description)
    except InputError as e:
        raise _err("builtin_immutable", str(e), 403) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.delete("/checklists/{checklist_id}")
def delete_checklist(checklist_id: str, request: Request):
    try:
        _container(request).checklist_service.delete_checklist(checklist_id)
    except InputError as e:
        raise _err("builtin_immutable", str(e), 403) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e
    return {"deleted": True}


@router.get("/checklists/{checklist_id}/export")
def export_checklist(checklist_id: str, request: Request):
    try:
        data = _container(request).checklist_service.export_checklist(checklist_id)
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e
    from urllib.parse import quote
    filename = quote(f"checklist_{data['name']}.json")  # RFC 5987（中文文件名）
    return Response(content=json.dumps(data, ensure_ascii=False, indent=2),
                    media_type="application/json",
                    headers={"Content-Disposition":
                             f"attachment; filename*=UTF-8''{filename}"})


@router.post("/checklists/import")
def import_checklist(req: schemas.ImportChecklistIn, request: Request):
    try:
        return _container(request).checklist_service.import_checklist(
            {"name": req.name, "description": req.description,
             "entries": req.entries})
    except InputError as e:
        raise _err("input_invalid", str(e)) from e


@router.post("/checklists/reorder")
def reorder_checklists(req: schemas.ChecklistOrderIn, request: Request):
    """自定义清单拖拽排序（仅自定义，内置顺序固定在前）。"""
    try:
        return _container(request).checklist_service.reorder_checklists(req.checklistIds)
    except InputError as e:
        raise _err("input_invalid", str(e)) from e


@router.post("/checklists/{checklist_id}/reorder")
def reorder_entries(checklist_id: str, req: schemas.ReorderIn, request: Request):
    """清单条目拖拽排序。"""
    try:
        return _container(request).checklist_service.reorder_entries(checklist_id, req.entryIds)
    except InputError as e:
        raise _err("input_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.post("/checklists/{checklist_id}/import")
def import_entries(checklist_id: str, req: schemas.ImportIn, request: Request):
    """从内置或其他自定义清单导入条目。"""
    try:
        return _container(request).checklist_service.import_entries(
            checklist_id, req.fromId, req.entryIds)
    except InputError as e:
        raise _err("input_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.post("/checklists/{checklist_id}/entries")
def add_entry(checklist_id: str, req: schemas.EntryIn, request: Request):
    try:
        return _container(request).checklist_service.add_entry(
            checklist_id, req.expression, req.note, req.reading, req.query,
            req.ambiguous)
    except InputError as e:
        raise _err("entry_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.put("/checklists/{checklist_id}/entries/{entry_id}")
def update_entry(checklist_id: str, entry_id: str, req: schemas.EntryIn, request: Request):
    try:
        return _container(request).checklist_service.update_entry(
            checklist_id, entry_id, req.expression, req.note, req.reading,
            req.query, req.ambiguous)
    except InputError as e:
        raise _err("entry_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.post("/checklists/{checklist_id}/entries/{entry_id}/copy")
def copy_entry(checklist_id: str, entry_id: str, request: Request):
    try:
        return _container(request).checklist_service.copy_entry(checklist_id, entry_id)
    except InputError as e:
        raise _err("entry_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.delete("/checklists/{checklist_id}/entries/{entry_id}")
def delete_entry(checklist_id: str, entry_id: str, request: Request):
    try:
        _container(request).checklist_service.delete_entry(checklist_id, entry_id)
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e
    return {"deleted": True}


@router.post("/checklists/{checklist_id}/entries/{entry_id}/pins")
def pin_line(checklist_id: str, entry_id: str, req: schemas.PinIn, request: Request):
    """置顶某例句（置顶与所在清单、条目相关）。"""
    try:
        return _container(request).checklist_service.pin_line(
            checklist_id, entry_id, req.lineId)
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.delete("/checklists/{checklist_id}/entries/{entry_id}/pins/{line_id}")
def unpin_line(checklist_id: str, entry_id: str, line_id: int, request: Request):
    try:
        return _container(request).checklist_service.unpin_line(
            checklist_id, entry_id, line_id)
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.post("/checklists/{checklist_id}/entries/{entry_id}/results")
def entry_results(checklist_id: str, entry_id: str, req: schemas.EntryResultsIn,
                  request: Request):
    c = _container(request)
    if c.startup_service.verify()["state"] != "ready":
        raise _err("data_not_ready", "请先更新剧情数据", 409)
    try:
        return c.checklist_service.entry_results(
            checklist_id, entry_id, req.limit, _settings(request), req.sort,
            req.filters.model_dump() if req.filters else None, req.order)
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


@router.post("/checklists/{checklist_id}/summarize")
def summarize(checklist_id: str, req: schemas.SummarizeIn, request: Request):
    c = _container(request)
    if c.startup_service.verify()["state"] != "ready":
        raise _err("data_not_ready", "请先更新剧情数据", 409)
    try:
        return c.checklist_service.summarize(
            checklist_id, req.offset, req.limit, _settings(request), req.sort,
            req.filters.model_dump() if req.filters else None, req.order,
            req.entryIds)
    except InputError as e:
        raise _err("checklist_empty" if "为空" in str(e) else "input_invalid", str(e)) from e
    except NotFoundError as e:
        raise _err("not_found", str(e), 404) from e


# ---------- 更新与状态 ----------

@router.post("/update")
def update(request: Request):
    c = _container(request)
    settings = _settings(request)
    try:
        return c.update_service.start(
            settings.get("repo_url", DEFAULT_SETTINGS["repo_url"]),
            mirror_url=settings.get("mirror_url"))
    except RuntimeError as e:
        raise _err("update_in_progress", str(e), 409) from e


@router.get("/events")
def events(request: Request, q: str = ""):
    """活动列表（活动号+名称+国服译名+日期），q 可按活动号/名称/译名/角色名过滤；
"""
    c = _container(request)
    return c.search_service.event_list(q or None)


@router.post("/update/import-local")
def import_local(request: Request):
    """更新途径3：导入手动放入数据目录的剧情数据（story_jp 目录或 zip）。"""
    c = _container(request)
    try:
        return c.update_service.import_local()
    except RuntimeError as e:
        raise _err("update_in_progress", str(e), 409) from e


@router.get("/status")
def status(request: Request):
    c = _container(request)
    upd = c.update_service.status()
    # 更新进行中：直接返回进度，不触碰剧情库/索引（避免与导入写事务抢锁，
    # Windows 下 SQLite 锁竞争会导致 database is locked 更新失败）
    if upd["running"]:
        return {"state": "updating",
                "updating": True,
                "updateState": upd.get("state"),
                "updateProgress": upd.get("progress", 0),
                "updateMessage": upd.get("message", "")}
    result = c.startup_service.verify()
    result["updating"] = False
    result["updateState"] = upd.get("state")
    result["updateProgress"] = upd.get("progress", 0)
    result["updateMessage"] = upd.get("message", "")
    if result["state"] != "ready":
        return result
    result.update(c.startup_service.summary())  # 最新活动/主线进度
    return result
