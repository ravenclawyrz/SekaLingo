"""结果排序（FR-7，对应设计 6.2 sorting.py）。"""
from __future__ import annotations


class ResultSorter:
    @staticmethod
    def sort(rows: list[dict], key: str = "relevance", order: str = "desc",
             score_getter=None) -> list[dict]:
        """rows：带 score 字段（RelevanceScorer 元组）与 release_order 的行。

        - relevance：按评分元组排序（元组内已含实装时间升序，降序模式整体翻转）
        - release：按实装时间排序
        """
        if key == "release":
            rows = sorted(rows, key=lambda r: r["release_order"],
                          reverse=(order == "desc"))
        else:
            getter = score_getter or (lambda r: r.get("score", (9, 0, 0, 0)))
            rows = sorted(rows, key=getter, reverse=(order == "desc"))
        return rows
