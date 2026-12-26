"""前端静态资源托管（对应设计 6.3 static_hosting.py）。

SPA 回退：非 /api 的未知路径（如刷新 /checklists 页面）返回 index.html，
避免刷新子路由出现 404；index.html 不缓存（否则浏览器长期运行旧版 JS）。
"""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse


def mount_static(app, web_dir: Path) -> bool:
    """webapp/dist 存在时注册 SPA 兜底路由（/api 路由须先注册）。"""
    if not web_dir.is_dir() or not (web_dir / "index.html").is_file():
        return False

    root = web_dir.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, detail={"code": "not_found",
                                             "message": "接口不存在"})
        candidate = (root / full_path).resolve()
        if full_path and root in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        resp = FileResponse(root / "index.html")
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp

    return True
