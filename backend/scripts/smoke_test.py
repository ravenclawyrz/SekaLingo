"""冒烟测试：真实剧情数据上的关键用例验证（FR-16 缩约等价、FR-4 通配符、UC-12 归纳）。

用法：.venv/bin/python backend/scripts/smoke_test.py [--base 项目根]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.container import create_container  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None)
    args = ap.parse_args()

    c = create_container(args.base)
    status = c.startup_service.verify()
    print(f"数据状态：{status}")
    if status["state"] != "ready":
        print("请先运行 import_data.py 导入剧情数据")
        sys.exit(1)

    settings = c.settings_service.all()

    def show(title, result, limit=3):
        print(f"\n== {title} == 共 {result['total']} 条（tooMany={result['tooMany']}）")
        for it in result["items"][:limit]:
            span = it["hitSpans"]
            print(f"  [{it['source']['storyType']}/{it['source']['episodeId']}] "
                  f"{it['speaker']}: {it['textRaw'][:50]}… 高亮={span}")

    # 1) FR-16：输入完整表达，缩约写法也命中
    r = c.search_service.search("ではない", settings)
    show("查询「ではない」（应含じゃない 命中）", r)
    # 2) FR-16 反向：输入缩约表达
    r = c.search_service.search("じゃない", settings)
    show("查询「じゃない」（应含ではない 命中）", r)
    # 3) FR-4 通配符模式
    r = c.search_service.search("〜を〜にして", settings)
    show("通配符「〜を〜にして」", r)
    # 4) UC-12 清单归纳：内置 N2 清单第一批
    batch = c.checklist_service.summarize("builtin_n2", 0, 10, settings)
    print(f"\n== N2 清单归纳（批次0，共 {batch['total']} 条） ==")
    for e in batch["entries"][:10]:
        mark = "暂无例句" if e["total"] == 0 else f"{e['total']} 条"
        print(f"  {e['expression']}: {mark}")
    # 5) 例句详情（UC-05 上下文）
    first = batch["entries"][0]
    if first["total"]:
        detail = c.search_service.get_detail(first["top"][0]["lineId"], settings)
        print(f"\n== 详情上下文（{len(detail['context'])} 行） ==")
        for ctx in detail["context"][:5]:
            print(f"  {'*' if ctx['isCurrent'] else ' '} {ctx['speaker']}: {ctx['textRaw'][:40]}")
    print("\n冒烟测试通过")


if __name__ == "__main__":
    main()
