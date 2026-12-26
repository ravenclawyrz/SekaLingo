"""生成实装日期表 resources/release_dates.json（薄包装，逻辑在 infra/release_dates.py）。

用法：.venv/bin/python backend/scripts/gen_release_dates.py <剧情仓库路径>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from infra.release_dates import (generate_dates, load_event_dates,  # noqa: E402
                                 load_git_dates)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", help="剧情仓库路径（含 story_jp）")
    args = ap.parse_args()
    resources = Path(__file__).resolve().parent.parent.parent / "resources"
    n = generate_dates(Path(args.repo), load_git_dates(resources),
                       resources / "release_dates.json",
                       event_dates=load_event_dates(resources))
    print(f"日期表已生成：{n} 个文件（git 真实日期覆盖 + 锚点插值）")


if __name__ == "__main__":
    main()
