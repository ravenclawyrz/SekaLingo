"""路径解析（对应设计 6.3 paths.py）：数据目录与用户数据目录。"""
from __future__ import annotations

import sys

import os
from pathlib import Path


class AppPaths:
    def __init__(self, base_dir: str | Path | None = None):
        # 默认项目根 = backend/ 的上一级（即仓库根，含 resources/、webapp/、data/）
        self.base = Path(base_dir) if base_dir else Path(__file__).resolve().parents[2]

    def data_dir(self) -> Path:
        """剧情数据与索引目录。

        - WSL 模式（无 APPDATA）：放 WSL 原生文件系统（~/.local/share/pjsk-search），
          drvfs（/mnt/d）的随机页读取极慢，原生 ext4 下查询快 10 倍以上；
          可用环境变量 PJSK_DATA_DIR 覆盖。
        - Windows 原生模式：项目根 data/。
        """
        override = os.environ.get("PJSK_DATA_DIR")
        if override:
            d = Path(override)
        elif os.environ.get("APPDATA"):
            d = self.base / "data"
        elif sys.platform == "darwin":
            d = Path.home() / "Library" / "Application Support" / "pjsk-search"
        else:
            d = Path.home() / ".local" / "share" / "pjsk-search"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def story_db(self) -> Path:
        return self.data_dir() / "story.db"

    def index_db(self) -> Path:
        return self.data_dir() / "index.db"

    def update_tmp_dir(self) -> Path:
        """更新用临时目录：WSL 下优先原生文件系统（构建远快于 /mnt/d）。"""
        native = Path("/tmp/pjsk_update_tmp")
        if native.parent.exists():
            return native
        return self.data_dir() / ".update_tmp"

    def resources_dir(self) -> Path:
        return self.base / "resources"

    def contractions_file(self) -> Path:
        return self.resources_dir() / "contractions.json"

    def checklists_dir(self) -> Path:
        return self.resources_dir() / "checklists"

    def web_dist(self) -> Path:
        return self.base / "webapp" / "dist"

    def user_data_dir(self) -> Path:
        """用户数据目录（NFR-7：收藏/设置/清单持久化，重装不丢失）。"""
        appdata = os.environ.get("APPDATA")
        if appdata:
            d = Path(appdata) / "PJSK例句检索"
        else:
            d = Path.home() / ".pjsk_searcher"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def settings_file(self) -> Path:
        return self.user_data_dir() / "settings.json"

    def favorites_db(self) -> Path:
        return self.user_data_dir() / "favorites.db"

    def translation_errors_db(self) -> Path:
        return self.user_data_dir() / "translation_errors.db"

    def pins_db(self) -> Path:
        return self.user_data_dir() / "pins.db"

    def checklists_db(self) -> Path:
        return self.user_data_dir() / "checklists.db"
