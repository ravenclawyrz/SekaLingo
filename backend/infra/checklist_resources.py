"""内置语法清单加载（对应设计 6.3 checklist_resources.py 与 7.4）。"""
from __future__ import annotations

import json
from pathlib import Path

from domain.checklist import Checklist, ChecklistEntry


class BuiltinChecklistLoader:
    def __init__(self, checklists_dir: str | Path):
        self.dir = Path(checklists_dir)

    def load_all(self) -> list[Checklist]:
        out: list[Checklist] = []
        if not self.dir.is_dir():
            return out
        for f in sorted(self.dir.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            entries = [ChecklistEntry(
                id=f"{data.get('id', f.stem)}_{i}",
                expression=e.get("expression", "").strip(),
                note=e.get("note"),
                reading=e.get("reading"),
                ord=i,
                query=e.get("query"),
                query_defined="query" in e,
                ambiguous=bool(e.get("ambiguous", False)),   # 显式标注（与是否填实际查询无关）
            ) for i, e in enumerate(data.get("entries", []))]
            entries = [e for e in entries if e.expression]
            out.append(Checklist(
                id=data.get("id", f.stem),
                name=data.get("name", f.stem),
                description=data.get("description"),
                builtin=True,
                source=data.get("source"),
                entries=entries,
            ))
        return out
