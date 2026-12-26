"""后端入口（对应设计 6.5 main.py）：FastAPI 应用 + 静态托管 + 自动打开浏览器。

单实例保证：启动时检查 PID 文件，发现旧实例存活则先终止（SIGTERM→SIGKILL），
避免「端口被占用」导致新版本起不来、浏览器继续连旧进程。
"""
from __future__ import annotations

import argparse
import os
import signal
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from api.routers import router as api_router
from app.container import create_container
from infra.static_hosting import mount_static


def create_app(base_dir=None) -> FastAPI:
    app = FastAPI(title="SekaLingo（語学のセカイ）", version="1.0.0")
    app.state.container = create_container(base_dir)
    app.include_router(api_router)
    mount_static(app, app.state.container.paths.web_dist())
    return app


app = create_app()


def _warm_index(app: FastAPI) -> None:
    """后台预热：加载索引关键页到系统缓存，避免首个查询承受冷启动磁盘 IO。"""
    try:
        from domain.matcher import Matcher
        from domain.query_parser import ParseSettings
        c = app.state.container
        plan = c.parser.parse("する", ParseSettings())
        Matcher(c.index).match(plan)
        # 说话人索引（通道4）预热：预先构建角色候选缓存
        # （说话人列表读 meta JSON，无需全表扫描）
        if c.index.speaker_available():
            c.search_service._character_ids(["こはね"])
        print("索引预热完成")
    except Exception:  # noqa: BLE001
        pass


threading.Thread(target=_warm_index, args=(app,), daemon=True).start()


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _kill_process(pid: int) -> None:
    """终止旧实例：POSIX 用 SIGTERM→SIGKILL；Windows 用 taskkill（os.kill 不支持信号）。"""
    if os.name == "nt":
        import subprocess
        subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                       capture_output=True, timeout=10)
        return
    for sig in (signal.SIGTERM,):
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            break
        for _ in range(20):  # 最多等 2 秒
            if not _process_alive(pid):
                break
            time.sleep(0.1)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def _takeover_existing(pid_file: Path) -> None:
    """单实例：若 PID 文件中的旧服务仍在运行，先终止再继续。"""
    if not pid_file.exists():
        return
    try:
        old = int(pid_file.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        pid_file.unlink(missing_ok=True)
        return
    if _process_alive(old):
        _kill_process(old)
    pid_file.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="SekaLingo（語学のセカイ）后端服务")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    settings = app.state.container.settings_service.all()
    host = args.host or ("0.0.0.0" if settings.get("lan_access") else "127.0.0.1")
    port = args.port or int(settings.get("port", 8000))

    # 单实例接管：终止旧实例（若有），避免端口占用导致新版本起不来
    pid_file = app.state.container.paths.user_data_dir() / "server.pid"
    _takeover_existing(pid_file)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    url = f"http://127.0.0.1:{port}"
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"PJSK 例句检索 已启动：{url}（host={host}，Ctrl+C 退出）")
    try:
        uvicorn.run(app, host=host, port=port, log_level="info")
    finally:
        pid_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
