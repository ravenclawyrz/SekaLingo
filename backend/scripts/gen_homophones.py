"""从语料生成 读音→汉字表记 同音词典（resources/homophones.json）。

供中/强容错使用：假名查询段（如 とともに）按读音命中语料的汉字表记（共に），
使带形态通配符的多段查询也能命中汉字写法。
表记按语料出现次数降序排列（中容错取前 2，强容错取前 5）。

用法：.venv/bin/python backend/scripts/gen_homophones.py <仓库路径> [输出路径]
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from infra.analysis import FugashiAnalyzer  # noqa: E402
from infra.importer import DataImporter  # noqa: E402
from domain.normalizer import TextNormalizer  # noqa: E402

CHUNK = 500


def main() -> None:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/pjsk-story")
    out = Path(sys.argv[2] if len(sys.argv) > 2
               else Path(__file__).resolve().parent.parent.parent
               / "resources" / "homophones.json")
    analyzer = FugashiAnalyzer()
    importer = DataImporter(repo)
    counts: dict[str, Counter] = defaultdict(Counter)
    for st, key, jp_file in importer._list_files():
        texts = []
        for line in jp_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith(("(", "[", "<")):
                continue
            texts.append(s)
        for i in range(0, len(texts), CHUNK):
            for morphs in analyzer.analyze_batch(texts[i:i + CHUNK]):
                for m in morphs:
                    if not any("一" <= ch <= "鿿" for ch in m.surface):
                        continue
                    if not m.reading or m.reading == "*" or m.reading == m.surface:
                        continue
                    kana = TextNormalizer.to_hiragana(m.reading)
                    counts[kana][m.surface] += 1
    data = {"homophones": {}}
    for kana, c in counts.items():
        data["homophones"][kana] = [s for s, _n in c.most_common()]
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(len(v) for v in data["homophones"].values())
    print(f"生成完成：{len(data['homophones'])} 个读音，{total} 个表记 → {out}")


if __name__ == "__main__":
    main()
