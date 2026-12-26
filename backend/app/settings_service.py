"""个性化设置服务（UC-09，FR-13）。"""
from __future__ import annotations

from infra.stores import DEFAULT_SETTINGS, SettingsStore


class SettingsService:
    def __init__(self, store: SettingsStore):
        self.store = store

    def all(self) -> dict:
        return self.store.load()

    def update(self, updates: dict) -> dict:
        settings = self.store.load()
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS and v is not None:
                settings[k] = v
        self.store.save(settings)
        return settings

    def reset(self) -> dict:
        """恢复默认设置：以空更新保存（store 自动合并全部默认值）。"""
        self.store.save({})
        return self.store.load()
