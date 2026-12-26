"""角色日文名→国服中文名对照（resources/speaker_names.json）的生成与加载。

从配对语料投票得出：每个有 CN 文件的剧情用与导入相同的配对逻辑取出
(日文说话人 → 中文说话人) 对，按多数投票。国服未更新的剧情自然跳过。
数据更新后重新调用 build 即同步更新。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from infra.importer import DataImporter


def build_speaker_names(repo: str | Path,
                        out: str | Path | None = None) -> dict[str, str]:
    """全量重算 日文说话人 → 中文说话人 对照（按多数投票，≥3 票）。"""
    importer = DataImporter(repo)
    votes: dict[str, Counter] = defaultdict(Counter)
    for st, key, jp_file in importer._list_files():
        cn = importer.resolve_cn(st, jp_file)
        if cn is None:
            continue
        try:
            ep = importer._parse_episode(st, key, jp_file, cn)
            pairs = importer._match_cn_pairs(
                ep.lines, importer._parse_cn_items(cn, jp_file.stem), st)
        except Exception:
            continue
        for l, t, sp, inf in pairs:
            if l.speaker and sp:
                votes[l.speaker][sp] += 1
    data = {jp: c.most_common(1)[0][0]
            for jp, c in votes.items() if sum(c.values()) >= 3}
    if out is not None:
        Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    return data


def load_speaker_names(path: str | Path) -> dict[str, str]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
