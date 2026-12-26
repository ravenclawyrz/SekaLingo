"""词表与规则表（对应设计 6.3 dictionaries.py）。

ContractionDictionary：缩约规则表（resources/contractions.json，FR-16/TBD-5）。
HomophoneDictionary / SimilarWordDictionary：同音词与相近词条（TBD-3/TBD-4），
数据文件缺失时为空词典（弱容错不受影响）。
"""
from __future__ import annotations

import json
from pathlib import Path

from domain.interfaces import IContractionDictionary


class ContractionDictionary(IContractionDictionary):
    def __init__(self, rules_path: str | Path | None = None):
        self.rules: list[tuple[str, str]] = []
        if rules_path and Path(rules_path).exists():
            data = json.loads(Path(rules_path).read_text(encoding="utf-8"))
            for r in data.get("rules", []):
                a, b = r.get("contracted"), r.get("full")
                if a and b:
                    self.rules.append((a, b))
        # 长规则优先应用（じゃない 先于 じゃ；详细设计附录A 注）
        self.rules.sort(key=lambda ab: -max(len(ab[0]), len(ab[1])))

    def lookup(self, form: str) -> list[str]:
        out: list[str] = []
        for a, b in self.rules:
            if a in form:
                out.append(form.replace(a, b))
            if b in form:
                out.append(form.replace(b, a))
        return list(dict.fromkeys(out))  # 去重保序


class _JsonDict:
    """同音词/相近词条的通用加载器（空文件时为空词典）。"""

    def __init__(self, path: str | Path | None, key: str):
        self.data: dict[str, list[str]] = {}
        if path and Path(path).exists():
            try:
                d = json.loads(Path(path).read_text(encoding="utf-8"))
                for k, v in d.get(key, {}).items():
                    self.data[k] = list(v)
            except Exception:
                self.data = {}

    def lookup(self, key: str) -> list[str]:
        return self.data.get(key, [])


class HomophoneDictionary(_JsonDict):
    """读音 → 汉字词形集合（FR-3 同音异义词，中/强容错生效）。

    lookup(key)：整段读音精确查表；expand(kana)：整段未命中时做子串替换
    （复合段如 とともに → 共に、そういえば → そう言えば），
    长键优先、单假名键（と/に/も 等）不参与避免噪音。
    """

    def __init__(self, path: str | Path | None = None):
        super().__init__(path, "homophones")

    def expand(self, kana: str) -> list[str]:
        out: list[str] = []
        for key in sorted(self.data, key=len, reverse=True):
            if len(key) < 2 or key not in kana:
                continue
            for form in self.data[key]:
                out.append(kana.replace(key, form))
        return list(dict.fromkeys(out))


class SimilarWordDictionary(_JsonDict):
    """相近词条互通（FR-13 强容错，聞こえる↔聞く 等）。"""

    def __init__(self, path: str | Path | None = None):
        super().__init__(path, "similar")
