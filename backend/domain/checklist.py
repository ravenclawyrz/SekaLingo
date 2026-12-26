"""语法清单模型（FR-17/FR-18，对应设计 6.2 checklist.py）。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_ENTRY_LEN = 100
# 可选标记括号（小括号，三种字体）：(よ)、（は）等中文标记，以及 OpenJLPT 的
# 英文义项注释（appearance）（hearsay/conjecture）等（最长约 25 字符）；
# 英文半角 ( )、中文/日文全角 （ ）、日文小括号 ｟ ｠（U+FF5F/FF60），开闭可混用
_OPT_PAREN = re.compile(r"[（(｟]([^（）()｟｠]{1,25})[）)｠]")


@dataclass
class ChecklistEntry:
    id: str
    expression: str
    note: str | None = None
    reading: str | None = None
    ord: int = 0
    query: str | None = None       # 义项区分查询（超链接用）
    query_defined: bool = False    # 是否显式定义（None 表示不可区分，前端不加链接）
    ambiguous: bool = False        # 是否歧义条目（无法通过语法结构判断）：
                                   # 歧义条目按全局设置决定是否可搜索，清单中显示歧义标记

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.expression or not self.expression.strip():
            errors.append("语法表达不能为空")
        elif len(self.expression) > MAX_ENTRY_LEN:
            errors.append(f"语法表达长度不能超过 {MAX_ENTRY_LEN} 字符")
        return errors


@dataclass
class Checklist:
    id: str
    name: str
    description: str | None = None
    builtin: bool = False
    source: dict | None = None
    entries: list[ChecklistEntry] = field(default_factory=list)

    def add_entry(self, expression: str, note: str | None = None,
                  reading: str | None = None, entry_id: str | None = None,
                  ord: int | None = None, query: str | None = None,
                  ambiguous: bool | None = None) -> tuple[ChecklistEntry | None, list[str]]:
        import uuid
        query = (query or "").strip() or None
        entry = ChecklistEntry(
            id=entry_id or uuid.uuid4().hex,
            expression=(expression or "").strip(),
            note=(note or "").strip() or None,
            reading=(reading or "").strip() or None,
            ord=ord if ord is not None else len(self.entries),
            query=query,
            query_defined=query is not None,  # 用户显式填写实际查询
            ambiguous=False if ambiguous is None else ambiguous,
        )
        errors = entry.validate()
        if not errors and any(e.expression == entry.expression
                              and (e.query or None) == (entry.query or None)
                              for e in self.entries):
            errors.append("该清单中已存在相同的表达与实际查询，已去重")
        if not errors:
            self.entries.append(entry)
            return entry, []
        return None, errors

    def remove_entry(self, entry_id: str) -> bool:
        for i, e in enumerate(self.entries):
            if e.id == entry_id:
                self.entries.pop(i)
                return True
        return False


def entry_variants(expression: str) -> list[str]:
    """查询友好化（详细设计 6.4）：按「/」拆分变体（空格可有可无）、去除可选标记括号。

    例：〜に至る / 〜に至って / 〜に至っては → [〜に至る, 〜に至って, 〜に至っては]
        〜(よ)うが / 〜(よ)うと → [〜ようが, 〜ようと]
        [V基本]ことになっている/[Vない形]ことになっている → 两条变体
    """
    parts = [p.strip() for p in re.split(r"\s*/\s*", expression)]
    out = []
    for p in parts:
        if not p:
            continue
        p = _OPT_PAREN.sub(lambda m: m.group(1), p)
        p = p.replace("～", "〜")
        if p and p not in out:
            out.append(p)
    return out
