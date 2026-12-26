"""剧情数据更新服务（UC-10，FR-12：后台线程执行，保留旧数据原子替换）。"""
from __future__ import annotations

import threading

from infra.updater import DataUpdater


class DataUpdateService:
    def __init__(self, updater: DataUpdater, search_service=None):
        self.updater = updater
        self.search = search_service   # 更新成功后清空其角色索引缓存
        self._state = {"running": False, "progress": 0.0, "message": "",
                       "state": None}  # None / success / failed
        self._lock = threading.Lock()

    def start(self, repo_url: str, mirror_url: str | None = None) -> dict:
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("update_in_progress")
            self._state = {"running": True, "progress": 0.0, "message": "",
                           "state": None}
        t = threading.Thread(target=self._run, args=(repo_url, mirror_url), daemon=True)
        t.start()
        return self.status()

    def _run(self, repo_url: str, mirror_url: str | None) -> None:
        def cb(p: float):
            with self._lock:
                self._state["progress"] = round(p, 3)
        result = self.updater.run(repo_url, mirror_url=mirror_url, progress_cb=cb)
        if result.state == "success" and self.search is not None:
            self.search.reset_caches()   # 重导会变行号，清空角色索引行号缓存
        with self._lock:
            self._state.update({"running": False, "message": result.message,
                                "progress": 1.0 if result.state == "success"
                                else self._state["progress"]})
            self._state["state"] = result.state

    def import_local(self) -> dict:
        """更新途径3：从数据目录导入手动放入的数据（后台执行）。"""
        if self._state["running"]:
            raise RuntimeError("update_in_progress")
        self._state = {"running": True, "progress": 0.0, "message": "",
                       "state": "running"}
        threading.Thread(target=self._run_local, daemon=True).start()
        return {"started": True}

    def _run_local(self) -> None:
        result = self.updater.import_local()
        self._state = {"running": False,
                       "progress": 1.0 if result.state == "success"
                       else self._state["progress"],
                       "message": result.message,
                       "state": result.state}

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)
