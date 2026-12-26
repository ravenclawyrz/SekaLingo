"""生成 角色日文名→国服中文名 对照表（resources/speaker_names.json）。

实现见 infra/speaker_names.py；数据库更新管线会同步重新生成。
用法：.venv/bin/python backend/scripts/gen_speaker_names.py <仓库路径> [输出路径]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from infra.speaker_names import build_speaker_names  # noqa: E402


def main() -> None:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/pjsk-story")
    out = Path(sys.argv[2] if len(sys.argv) > 2
               else Path(__file__).resolve().parent.parent.parent
               / "resources" / "speaker_names.json")
    data = build_speaker_names(repo, out)
    print(f"生成完成：{len(data)} 个说话人对 → {out}")
    for k in ("奏", "ミク", "司", "えむ"):
        if k in data:
            print(f"  {k} → {data[k]}")


if __name__ == "__main__":
    main()
