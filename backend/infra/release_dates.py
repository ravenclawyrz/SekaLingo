"""实装日期表生成（resources/release_dates.json，手动维护）。

来源优先级：
1. git 真实日期（resources/git_dates.json，由 git log --diff-filter=A 提取，
   历史截断前的日期不可信，仅保留可信区间）；
2. wiki 核实的活动日期（resources/event_dates.json）；
3. 活动锚点线性插值（用户确认的历史活动时间点）；
4. 其余（主线/自我介绍/无标记特殊剧情）保持无日期。

数据更新流程不再自动重生成日期表：新文件的实装日期一律取
GitHub 仓库的更新（提交）日期（见 importer.update_date）。
本模块仅供手动维护日期表（scripts/gen_release_dates.py）。
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

# 活动锚点（活动号 → 实装日期，用户确认的历史时间点）
ANCHORS: list[tuple[int, date]] = [
    (1, date(2020, 9, 30)),     # 开服首个活动
    (9, date(2020, 12, 31)),    # 2021 新年
    (18, date(2021, 3, 31)),    # 2021 愚人节
    (36, date(2021, 9, 30)),    # 一周年
    (45, date(2021, 12, 31)),   # 2022 新年
    (54, date(2022, 3, 31)),    # 2022 愚人节
    (72, date(2022, 9, 30)),    # 二周年
    (81, date(2022, 12, 31)),   # 2023 新年
    (90, date(2023, 3, 31)),    # 2023 愚人节
    (108, date(2023, 9, 30)),   # 三周年
    (117, date(2023, 12, 31)),  # 2024 新年
    (126, date(2024, 3, 31)),   # 2024 愚人节
    (144, date(2024, 9, 30)),   # 四周年（想いをのせて！Dream Stage）
    (153, date(2024, 12, 31)),  # 2025 新年
    (162, date(2025, 3, 31)),   # 2025 愚人节
    (181, date(2025, 9, 30)),   # 五周年
    (191, date(2025, 12, 31)),  # 2026 新年
    (200, date(2026, 3, 31)),   # 2026 愚人节
    (219, date(2026, 9, 30)),   # 六周年（Side by Side, Our Ways！）
    (229, date(2026, 12, 11)),  # git 真实日期（talk_event_229），校准尾部外推
]

ANNIV = {"一周年": 2021, "2周年": 2022, "3周年": 2023, "4周年": 2024,
         "5周年": 2025, "6周年": 2026}

EXTRAPOLATE_AHEAD = 40   # 最后一个锚点之后按斜率外推的活动数


def event_date_map() -> dict[int, date]:
    """全部活动号 → 插值日期。"""
    out: dict[int, date] = {}
    a = sorted(ANCHORS)
    for (i1, d1), (i2, d2) in zip(a, a[1:]):
        span = (d2 - d1).days
        for eid in range(i1, i2):
            frac = (eid - i1) / (i2 - i1)
            out[eid] = d1 + timedelta(days=round(span * frac))
    # 最后一个锚点之后：沿用最后一段斜率外推
    last_eid, last_date = a[-1]
    slope = (a[-1][1] - a[-2][1]).days / (a[-1][0] - a[-2][0])
    for eid in range(last_eid, last_eid + EXTRAPOLATE_AHEAD):
        out[eid] = last_date + timedelta(days=round((eid - last_eid) * slope))
    return out


def load_git_dates(resources_dir: Path) -> dict[str, str]:
    """纯净 git 日期（resources/git_dates.json，与插值结果分离存放）。"""
    path = resources_dir / "git_dates.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("files", {})
    except Exception:
        return {}


def load_event_dates(resources_dir: Path) -> dict[int, str]:
    """已核实的活动实装日期（resources/event_dates.json：wiki 活动总表开始日期）。"""
    path = resources_dir / "event_dates.json"
    if not path.exists():
        return {}
    try:
        return {int(k): v for k, v in
                json.loads(path.read_text(encoding="utf-8")).get("events", {}).items()}
    except Exception:
        return {}


def generate_dates(repo: Path, git_dates: dict[str, str], out_path: Path,
                   event_dates: dict[int, str] | None = None) -> int:
    """按仓库文件清单重算日期表。

    优先级：git 真实日期（按文件）> wiki 核实的活动日期（按活动号）>
    锚点线性插值；event_dates 命中的文件视为真实日期（精确标记）。
    """
    ev_dates = event_date_map()
    dates: dict[str, str] = dict(git_dates)
    exact: set[str] = set(git_dates.keys())   # 真实日期文件清单
    verified = event_dates or {}

    def add(rel: Path, d: date) -> None:
        key = str(rel).replace("\\", "/")
        if key not in dates:
            dates[key] = d.isoformat()

    # 活动剧情：优先用已核实的活动日期（真实），缺失时锚点插值
    for f in (repo / "story_jp" / "event").glob("*/*.txt"):
        m = re.match(r"(\d+)", f.parent.name)
        if m and int(m.group(1)) in ev_dates:
            eid = int(m.group(1))
            rel = f.relative_to(repo / "story_jp")
            if eid in verified:
                key = str(rel).replace("\\", "/")
                if key not in dates:
                    dates[key] = verified[eid]
                exact.add(key)
            else:
                add(rel, ev_dates[eid])
    def ev_date(eid: int) -> date | None:
        """活动日期：核实表优先，其次锚点插值。"""
        v = verified.get(eid)
        if v:
            try:
                return date.fromisoformat(v)
            except ValueError:
                pass
        d = ev_dates.get(eid)
        return d if isinstance(d, date) else None

    # 区域对话 talk_event_NNN（随所属活动同日实装）
    for f in (repo / "story_jp" / "area").glob("*.txt"):
        m = re.search(r"event[_ ]?(\d+)", f.name)
        if m:
            d = ev_date(int(m.group(1)))
            if d:
                rel = f.relative_to(repo / "story_jp")
                add(rel, d)
                if int(m.group(1)) in verified:
                    exact.add(str(rel).replace("\\", "/"))
        else:
            # 愚人节区域对话：就是愚人节当天（4月1日）
            m2 = re.search(r"aprilfool(\d{4})", f.name)
            if m2:
                rel = f.relative_to(repo / "story_jp")
                key = str(rel).replace("\\", "/")
                if key not in dates:
                    dates[key] = date(int(m2.group(1)), 4, 1).isoformat()
                exact.add(key)
    # 卡面（含生日卡）：按锚点插值出所属活动
    card_anchors = []
    for f in (repo / "story_jp" / "card").rglob("*.txt"):
        m = re.match(r"^(\d+)", f.name)
        m2 = re.search(r"event[_ ]?(\d+)", f.name)
        if m and m2:
            card_anchors.append((int(m.group(1)), int(m2.group(1))))
    card_anchors.sort()
    for f in (repo / "story_jp" / "card").rglob("*.txt"):
        m = re.match(r"^(\d+)", f.name)
        if not m:
            continue
        cid = int(m.group(1))
        m2 = re.search(r"event[_ ]?(\d+)", f.name)
        if m2:
            eid = int(m2.group(1))
        else:
            lower = None
            for ac, ae in card_anchors:
                if ac <= cid:
                    lower = (ac, ae)
                else:
                    break
            eid = (lower or card_anchors[0])[1]
        d = ev_date(eid)
        if d:
            rel = f.relative_to(repo / "story_jp")
            add(rel, d)
            if eid in verified:
                exact.add(str(rel).replace("\\", "/"))
    # 虚拟演唱会：下一个活动开始前两天（落在该活动与下一活动之间，仍为推测）
    for f in (repo / "story_jp" / "virtual_live").glob("*.txt"):
        m = re.search(r"event[_ ]?(\d+)", f.name)
        if m:
            eid = int(m.group(1))
            d = ev_date(eid)
            if d:
                nxt = ev_date(eid + 1)
                if nxt:
                    add(f.relative_to(repo / "story_jp"), nxt - timedelta(days=2))
                else:
                    add(f.relative_to(repo / "story_jp"), d + timedelta(days=2))
    # 我的世界：随四周年活动 144
    for f in (repo / "story_jp" / "mysekai").glob("*.txt"):
        add(f.relative_to(repo / "story_jp"), ev_dates[144] + timedelta(days=1))
    # 特殊剧情：周年/愚人节标记
    for f in (repo / "story_jp" / "special").glob("*.txt"):
        name = f.name
        for mark, year in ANNIV.items():
            if mark in name:
                add(f.relative_to(repo / "story_jp"), date(year, 9, 30))
                break
        else:
            m = re.search(r"エイプリルフール(\d{4})", name)
            if m:
                # 愚人节特殊剧情：愚人节当天实装（精确）
                rel = f.relative_to(repo / "story_jp")
                key = str(rel).replace("\\", "/")
                if key not in dates:
                    dates[key] = date(int(m.group(1)), 4, 1).isoformat()
                exact.add(key)

    out = {"source": "git 提交历史 + wiki 活动总表核实 + 锚点插值（其余为推测）",
           "generated": date.today().isoformat(),
           "files": dates,
           "git": sorted(exact),  # 真实日期文件清单（其余为推测）
           }
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    return len(dates)
