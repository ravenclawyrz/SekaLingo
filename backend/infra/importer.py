"""剧情数据导入器（对应设计第 9 节：ci-ke/ProjectSekai-story txt 格式解析 + CN 对齐）。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

STORY_TYPES = ["main", "event", "card", "area", "self", "special", "mysekai", "virtual_live"]
MARKER_TEXTS = {"White transition", "Black transition", "Background change",
                "Flashback in", "Flashback out"}

# 我的世界（mysekai）随四周年活动实装：144 想いをのせて！Dream Stage (Mix_草薙寧々)
# 若确认的实际活动号不同，改此常量后重新导入即可
MYSEKAI_ANCHOR_EVENT = 144

# 中日配对逻辑版本号：任何影响配对结果的代码改动都必须递增此版本。
# 更新时若库内版本落后，则对全部已导入文件重新执行配对
# （保证老数据也始终按最新最准确的逻辑匹配）。
# v3：代码名/小节锚点配对（special 副标题、虚拟演唱会小节头、
#     我的世界小节 id、卡面 卡号_R 代码键、区域对话小节名）
# v4：小节内重复原文复用译文（国服字幕合并齐声行等非一一对应情况）+ 同文回填
# v5：译文推断标记（cn_inferred：小节行数不等时的顺序配对与同文回填的译文
#     可能不准确，前端标注「译文推测」）
# v6：小节行数不等时，省略号等「弱行」不消耗 CN 行（国服数据常缺这类行，
#     由同文回填补上），避免从缺行处开始整体错位
# v7：虚拟演唱会·行数不等小节按说话人序列对齐（国服字幕漏行/多行时，
#     避免按序配对整体错位；其他类型仍按序配对）
# v8：对齐升级为 DNA 式半全局动态规划（替换矩阵 + 行类型加权空位罚分，
#     全局最优，取代 difflib 分块启发式）
# v9：卡面剧情文件名 (event_N) 后缀解析为所属活动号（活动筛选覆盖卡面剧情）
MATCHING_VERSION = "v9"

# CN 转场标记（与 JP MARKER_TEXTS 一一对应）
CN_MARKER_TEXTS = {"背景切换", "黑屏转场", "白屏转场", "回忆切入", "回忆切出"}

# 台词行（JP 半角 / CN 全角兼容）
_DIALOGUE_WITH_UNIT = re.compile(r"^(.*?)\s*[\(（]([A-Za-z]{2,3})[\)）]\s*[:：]\s*(.*)$")
_DIALOGUE_PLAIN = re.compile(r"^([^\[\(（].*?)\s*[:：]\s*(.*)$")
_CHARACTER_LINE = re.compile(r"^[\(（]\s*[Cc]haracter\s*[:：]\s*(.*)[）)]$")
_PART_LINE = re.compile(r"^<(.+)>$")
# 区域对话小节头（如 114 138:areatalk02_243）：作为分段配对的精确锚点
# （标记行，不作为台词入库）。序列号与内部 id 在中日文件中都可能错位
# （CN 数据内部 id 偏移 1 等），只有小节名（areatalk02_243）两侧一致，
# 作为小节键
_AREA_HEADER = re.compile(r"^\d+\s+\d+:(\S+)$")
# 虚拟演唱会小节头（如 1 [mc_timeline] mc_2024christmas_1）：
# 代码名（mc_2024christmas_1、mc_bd_2025rui_1）两侧一致，作为小节锚点；
# CN 标题年份滞后（圣诞2025 = 日服圣诞2024）但代码名不变
_VL_HEADER = re.compile(r"^\d+\s+\[[^\]]+\]\s+(\S+)$")
# 我的世界小节头（如 1 1:1 きらめく流星のチェスト）：
# 内部 id（1:1）两侧一致，作为小节锚点（标题为翻译文本，不可用）
_MYSKAI_HEADER = re.compile(r"^\d+\s+(\d+:\d+)\s+\S+")
# 弱行：仅由省略号/标点/空白组成的行（国服数据常缺这类行，配对时跳过，
# 由同文回填补上译文）
_WEAK_LINE = re.compile(r"[…。．、・\s]*")
# 虚拟演唱会说话人 日→中 对照（行数不等小节按说话人序列对齐用）
_VL_SPEAKER_MAP = {
    "ミク": "未来", "リン": "铃", "レン": "连", "ルカ": "流歌",
    "MEIKO": "MEIKO", "KAITO": "KAITO",
    "初音ミク": "初音未来", "鏡音リン": "镜音铃", "鏡音レン": "镜音连",
    "巡音ルカ": "巡音流歌",
    "一歌": "一歌", "咲希": "咲希", "穂波": "穗波", "志歩": "志步",
    "みのり": "实乃理", "遥": "遥", "愛莉": "爱莉", "雫": "雫",
    "こはね": "心羽", "杏": "杏", "彰人": "彰人", "冬弥": "冬弥",
    "司": "司", "えむ": "笑梦", "寧々": "宁宁", "類": "类",
    "奏": "奏", "まふゆ": "真冬", "絵名": "绘名", "瑞希": "瑞希",
}
for _n, _c in list(_VL_SPEAKER_MAP.items()):
    for _u in ("Ln", "MMJ", "VBS", "WxS", "N25", "VS"):
        _VL_SPEAKER_MAP[f"{_n} ({_u})"] = f"{_c}（{_u}）"


@dataclass
class ParsedLine:
    line_no: int
    speaker: str | None
    unit: str | None
    text: str
    is_marker: bool = False
    part: str | None = None
    text_cn: str | None = None
    cn_inferred: bool = False   # 译文为推断结果（小节行数不等/同文回填），可能不准确


@dataclass
class ParsedEpisode:
    story: dict
    lines: list[ParsedLine]


@dataclass
class ImportStats:
    stories: int = 0
    lines: int = 0
    markers: int = 0
    cn_paired: int = 0
    skipped: list[str] = field(default_factory=list)


class DataImporter:
    def __init__(self, repo_root: str | Path,
                 release_dates: dict[str, str] | None = None,
                 release_dates_git: set[str] | None = None,
                 update_date: str | None = None,
                 commit_dates: dict[str, str] | None = None,
                 preserved_dates: dict[str, str] | None = None):
        """release_dates：{story_jp 相对路径: YYYY-MM-DD}；可为 None。
        release_dates_git：其中来自 git 提交历史的真实日期文件（其余为推测）。
        update_date：仓库最新提交日期（兜底）。
        commit_dates：各文件的首现提交日期（严格按提交历史，优先于 update_date）；
        均不做自动插值推断。"""
        self.repo = Path(repo_root)
        self.jp_root = self.repo / "story_jp"
        self.cn_root = self.repo / "story_cn"
        self.release_dates = release_dates or {}
        # 重导条目的既有日期（实装时间规则：条目首次出现在仓库的时间；
        # 已导入条目保持既有日期，仓库历史重写不影响）
        self.preserved_dates = preserved_dates or {}
        self.release_dates_git = release_dates_git or set()
        self.update_date = update_date
        self.commit_dates = commit_dates or {}
        self.card_anchors: list[tuple[int, int]] = []
        self._build_card_anchors()
        self._cn_index: dict[tuple[str, str], Path] | None = None
        self._cn_code: dict[str, dict[str, Path]] = {}
        # 活动号 → 已知日期锚点（_infer_event_order 手动修复时可用）
        self._event_dates: dict[int, str] = {}
        for rel, d in self.release_dates.items():
            m = re.search(r"event[/_ ](\d+)", rel) or re.search(
                r"talk_event[_ ](\d+)", rel)
            if m and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""):
                eid = int(m.group(1))
                self._event_dates[eid] = max(self._event_dates.get(eid, ""), d)
        self._cadence_days: float | None = None

    # ---------- CN 文件定位 ----------

    @staticmethod
    def _episode_id(stem: str) -> str:
        """文件名首段（空格前）= 剧情编号：CN 文件名虽为中文翻译，编号保留不变。"""
        return stem.split(" ")[0] if " " in stem else stem

    def _file_codename(self, story_type: str, path: Path) -> str | None:
        """文件级代码名（与 CN 文件名编号无关的稳定标识）。

        - special：第 1 行末尾的副标题，如 (wl_2nd_pre_01)、(aprilfool_2026_01)；
        - virtual_live：文件内首个小节头代码名，如 mc_2024christmas_1、
          mc_bd_2025rui_1（CN 标题年份滞后，代码名不变）。
        """
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        if story_type == "special" and lines:
            m = re.findall(r"\(([^()]+)\)$", lines[0])
            return m[-1] if m else None
        if story_type == "virtual_live":
            for line in lines:
                m = _VL_HEADER.match(line.strip())
                if m:
                    return m.group(1)
        return None

    def _cn_code_index(self, story_type: str) -> dict[str, Path]:
        """CN 代码名索引（special/virtual_live）：复刻与原版共享代码名时内容一致，任取其一。"""
        if self._cn_code is None:
            self._cn_code = {}
        if story_type not in self._cn_code:
            idx: dict[str, Path] = {}
            d = self.cn_root / story_type
            if d.is_dir():
                for sp in sorted(d.iterdir()):
                    if sp.is_dir():
                        for f in sorted(sp.glob("*.txt")):
                            c = self._file_codename(story_type, f)
                            if c:
                                idx.setdefault(c, f)
                    elif sp.suffix == ".txt":
                        c = self._file_codename(story_type, sp)
                        if c:
                            idx.setdefault(c, sp)
            self._cn_code[story_type] = idx
        return self._cn_code[story_type]

    def resolve_cn(self, story_type: str, jp_file: Path) -> Path | None:
        """对外：定位某 JP 文件的 CN 文件。

        - 相对路径优先（flat 目录同名文件命中）；
        - special / virtual_live 按文件级代码名严格配对（编号与标题均不可靠，
          如 CN 愚人节2023 实为日服 2022 内容、CN 圣诞2025 实为日服圣诞2024；
          无代码名匹配即无翻译，不回落编号）；
        - 其余类型按剧情编号/数字签名兜底。
        """
        rel = jp_file.relative_to(self.jp_root)
        cn = self.cn_root / rel
        if cn.exists():
            return cn
        if story_type in ("special", "virtual_live"):
            code = self._file_codename(story_type, jp_file)
            if code:
                return self._cn_code_index(story_type).get(code)
        return self._cn_lookup(story_type, self._episode_id(jp_file.stem))

    @staticmethod
    def content_sig(jp_file: Path, cn_file: Path | None) -> str:
        """文件内容签名（JP + CN）：CN/JP 文件内容变化时签名改变，用于增量更新重导检测。"""
        import hashlib
        h = hashlib.sha256()
        h.update(jp_file.read_bytes())
        h.update(b"\x00")
        if cn_file is not None:
            h.update(cn_file.read_bytes())
        return h.hexdigest()

    @staticmethod
    def reuse_translations(db) -> int:
        """同文回填：对已配对译文的相同原文（如省略号行「…………」、
        重复的齐声行）回填缺失翻译。仅限有 CN 文件的剧情（不凭空给
        国服未更新的剧情造翻译）。返回回填行数。"""
        con = db._con()
        rows = con.execute("""
            SELECT text_raw, text_cn, COUNT(*) c FROM lines l
            JOIN stories s ON l.story_id = s.id
            WHERE l.text_cn IS NOT NULL AND l.text_cn != '' AND l.is_marker = 0
              AND s.file_cn IS NOT NULL
            GROUP BY text_raw, text_cn
        """).fetchall()
        best: dict[str, tuple[str, int]] = {}
        for raw, cn, c in rows:
            cur = best.get(raw)
            if cur is None or c > cur[1]:
                best[raw] = (cn, c)
        if not best:
            return 0
        with con:  # 事务 + 临时映射表 + 单条 UPDATE（避免逐条全表扫描）
            con.execute("CREATE TEMP TABLE reuse_map (raw TEXT PRIMARY KEY, cn TEXT)")
            con.executemany("INSERT INTO reuse_map (raw, cn) VALUES (?,?)",
                            [(raw, cn) for raw, (cn, _c) in best.items()])
            cur = con.execute("""
                UPDATE lines SET text_cn = (SELECT cn FROM reuse_map WHERE raw = text_raw),
                                 cn_inferred = 1
                WHERE text_cn IS NULL AND is_marker = 0
                  AND text_raw IN (SELECT raw FROM reuse_map)
                  AND story_id IN (SELECT id FROM stories WHERE file_cn IS NOT NULL)
            """)
            filled = cur.rowcount
        return filled

    def _cn_lookup(self, story_type: str, episode_id: str) -> Path | None:
        """按 (类型, 剧情编号) 索引 CN 文件。

        CN 仓库的目录名/文件名是中文翻译，与 JP 相对路径不一致；
        但文件名首段的剧情编号（001-01、sp003、street_01_13、
        0001_星乃一歌_R1 等）两边相同，据此建立索引兜底定位。
        角色名存在繁简差异（桃井愛莉 → 桃井爱莉）时：
        - 卡面按代码键（卡号_R稀有度，如 1060_R4）精确兜底；
        - 其他类型按数字签名（编号中全部数字）二次兜底。
        """
        if self._cn_index is None:
            exact: dict[tuple[str, str], Path] = {}
            card_code: dict[str, Path] = {}
            digits: dict[tuple[str, str], Path] = {}
            for st in STORY_TYPES:
                d = self.cn_root / st
                if not d.is_dir():
                    continue
                for sp in sorted(d.iterdir()):
                    if sp.is_dir():
                        for f in sorted(sp.glob("*.txt")):
                            eid = self._episode_id(f.stem)
                            exact.setdefault((st, eid), f)
                            digits.setdefault((st, re.sub(r"\D", "", eid)), f)
                            if st == "card":
                                m = re.match(r"^(\d+)\S*?_R(\d+)\b", eid)
                                if m:
                                    card_code.setdefault(f"{m.group(1)}_R{m.group(2)}", f)
                    elif sp.suffix == ".txt":
                        eid = self._episode_id(sp.stem)
                        exact.setdefault((st, eid), sp)
                        digits.setdefault((st, re.sub(r"\D", "", eid)), sp)
                        if st == "card":
                            m = re.match(r"^(\d+)\S*?_R(\d+)\b", eid)
                            if m:
                                card_code.setdefault(f"{m.group(1)}_R{m.group(2)}", sp)
            self._cn_index = (exact, card_code, digits)
        exact, card_code, digits = self._cn_index
        if story_type == "card":
            m = re.match(r"^(\d+)\S*?_R(\d+)\b", episode_id)
            if m:
                hit = card_code.get(f"{m.group(1)}_R{m.group(2)}")
                if hit:
                    return hit
        return exact.get((story_type, episode_id)) or \
            digits.get((story_type, re.sub(r"\D", "", episode_id)))

    def _build_card_anchors(self) -> None:
        """扫描带 (event_NNN) 标记的卡面文件，建立 卡面编号→活动号 锚点表。

        用于为无标记卡面（含生日卡）按编号插值出其所属活动区间。
        """
        card_root = self.jp_root / "card"
        if not card_root.is_dir():
            return
        anchors = []
        for f in card_root.rglob("*.txt"):
            m = re.match(r"^(\d+)", f.name)
            m2 = re.search(r"event[_ ]?(\d+)", f.name)
            if m and m2:
                anchors.append((int(m.group(1)), int(m2.group(1))))
        anchors.sort()
        self.card_anchors = anchors

    def _card_event(self, card_id: int) -> int | None:
        """按卡面编号在锚点中插值出所属活动号（编号相邻锚点之间）。"""
        if not self.card_anchors:
            return None
        lower: tuple[int, int] | None = None
        for cid, eid in self.card_anchors:
            if cid <= card_id:
                lower = (cid, eid)
            else:
                break
        if lower is None:
            return self.card_anchors[0][1]
        return lower[1]

    # ---------- 入口 ----------

    def import_to(self, db, limit: int | None = None, progress_cb=None,
                  skip_files: set[str] | None = None,
                  reimport_files: set[str] | None = None) -> ImportStats:
        """导入剧情数据。

        skip_files：已导入的相对路径集合（增量导入时跳过）；
        reimport_files：内容签名变化需要重导的路径（先清旧数据再导入，
        用于 CN/JP 文件更新后重新做配对，保证匹配准确性与全量导入一致）。
        """
        stats = ImportStats()
        reimport = set(reimport_files or ())
        files = self._list_files()
        kept = []
        for st, key, jp_file in files:
            rel = str(jp_file.relative_to(self.jp_root))
            if rel in reimport:
                db.delete_story_by_file(rel)   # 重导：先清旧数据
                kept.append((st, key, jp_file))
            elif not skip_files or rel not in skip_files:
                kept.append((st, key, jp_file))
        files = kept
        if limit:
            files = files[:limit]
        for i, (story_type, story_key, jp_file) in enumerate(files):
            rel = jp_file.relative_to(self.jp_root)
            cn_file = self.resolve_cn(story_type, jp_file)
            ep = self._parse_episode(story_type, story_key, jp_file, cn_file)
            ep.story["sig"] = self.content_sig(jp_file, cn_file)
            sid = db.insert_story(ep.story)
            rows = [(sid, l.line_no, l.speaker, l.unit, l.text, l.text, "",
                     l.text_cn, l.part, 1 if l.is_marker else 0,
                     1 if l.cn_inferred else 0) for l in ep.lines]
            db.insert_lines(rows)
            stats.stories += 1
            stats.lines += len(rows)
            stats.markers += sum(1 for l in ep.lines if l.is_marker)
            stats.cn_paired += sum(1 for l in ep.lines if l.text_cn)
            if progress_cb and i % 100 == 0:
                progress_cb(i + 1, len(files))
        db.commit()
        return stats

    # ---------- 文件枚举 ----------

    def _list_files(self) -> list[tuple[str, str, Path]]:
        files: list[tuple[str, str, Path]] = []
        for st in STORY_TYPES:
            d = self.jp_root / st
            if not d.is_dir():
                continue
            for sp in sorted(d.iterdir()):
                if sp.is_dir():
                    for f in sorted(sp.glob("*.txt")):
                        files.append((st, sp.name, f))
                elif sp.suffix == ".txt":
                    files.append((st, "", sp))  # virtual_live 等扁平目录
        return files

    # ---------- 单文件解析（设计 9.3 规则） ----------

    def _parse_episode(self, story_type: str, story_key: str, jp_file: Path,
                       cn_file: Path | None) -> ParsedEpisode:
        stem = jp_file.stem
        rel = jp_file.relative_to(self.jp_root)
        rel = str(rel).replace("\\", "/")  # 统一正斜杠（日期表键/跨平台一致）
        jp_lines, jp_parts = self._parse_lines(jp_file, stem)
        jp_part = "＋".join(jp_parts) if jp_parts else None  # 前后编并存时汇总为「前編＋後編」
        if cn_file is not None:
            self._pair_cn(jp_lines, cn_file, stem, story_type)
        # 元数据（设计 9.4）
        episode_id = self._episode_id(stem)
        episode_title = jp_file.stem[len(episode_id):].strip() or None
        chapter = self._parse_chapter(episode_id)
        event_id = self._parse_event_id(story_key, episode_id)
        group_name, character_name = self._parse_roles(story_type, story_key)
        release_order = self._release_order(story_type, event_id, chapter,
                                            episode_id, jp_file.name, str(rel))
        # 实装时间 = 条目首次出现在仓库的时间：
        # 1) 重导条目保持既有日期（历史重写不影响已记录日期）；
        # 2) 新条目用 git 首现提交日期；3) 日期表兜底；4) 更新日兜底
        release_date = self.preserved_dates.get(str(rel))
        release_date_exact = 1 if str(rel) in self.release_dates_git else 0
        from_date_source = False
        if release_date is None and self.commit_dates:
            release_date = self.commit_dates.get(str(rel))
            release_date_exact = 1
            from_date_source = release_date is not None
        if release_date is None:
            release_date = self.release_dates.get(str(rel))
        if release_date is None and self.update_date:
            release_date = self.update_date
            release_date_exact = 1
            from_date_source = True
        if from_date_source and release_date:
            from datetime import date as _date
            release_order = 1000000 + (_date.fromisoformat(release_date)
                                       - _date(2020, 1, 1)).days
        story = {
            "story_type": story_type,
            "story_key": story_key,
            "episode_id": episode_id,
            "episode_title": episode_title,
            "chapter": chapter,
            "part": jp_part,
            "group_name": group_name,
            "character_name": character_name,
            "event_id": event_id,
            "release_order": release_order,
            "release_date": release_date,
            "release_date_exact": release_date_exact,
            "file_jp": str(jp_file.relative_to(self.jp_root)).replace("\\", "/"),
            "file_cn": str(cn_file.relative_to(self.cn_root)).replace("\\", "/")
            if cn_file else None,
        }
        return ParsedEpisode(story=story, lines=jp_lines)

    def _is_title_line(self, s: str, stem: str) -> bool:
        """剧情标题行：行首 token 与文件名剧情编号一致（忽略前导零，001-01 → 1-1）。

        编号在中日文件名中保持不变，且标题行的其余部分是翻译文本，
        无法用标题文字比对（JP 与 CN 各自文件内调用，规则两侧一致）。
        """
        if s.startswith(stem):
            return True
        episode_id = self._episode_id(stem)
        if not stem.startswith(episode_id):
            return False
        m = re.match(r"^(\S+)\s*(.*)$", s)
        if not m or not m.group(2).strip():
            return False

        def strip_zeros(tok: str) -> str:
            return re.sub(r"(^|[^\d])0+(?=\d)", r"\1", tok)

        return strip_zeros(m.group(1)) == strip_zeros(episode_id)

    def _parse_lines(self, path: Path, stem: str) -> tuple[list[ParsedLine], list[str]]:
        out: list[ParsedLine] = []
        part: str | None = None
        parts: list[str] = []
        text = path.read_text(encoding="utf-8")
        first = True
        for no, raw in enumerate(text.splitlines(), 1):
            s = raw.strip()
            if not s:
                continue
            if first:
                first = False          # 第 1 行 = 剧情简介，跳过
                continue
            if self._is_title_line(s, stem):  # episode_id 标题行（含短编号形式），跳过
                continue
            if _CHARACTER_LINE.match(s):
                continue               # 登场角色表
            if s.startswith("[") and s.endswith("]"):
                out.append(ParsedLine(no, None, None, s, True, part))
                continue
            inner = s[1:-1] if (s.startswith("(") and s.endswith(")")) else None
            if inner in MARKER_TEXTS:
                out.append(ParsedLine(no, None, None, s, True, part))
                continue
            if s.startswith("Skill name") and ":" in s:
                out.append(ParsedLine(no, None, None, s, True, part))
                continue
            m = _PART_LINE.match(s)
            if m:
                part = m.group(1).strip()
                if part and part not in parts:
                    parts.append(part)
                out.append(ParsedLine(no, None, None, s, True, part))
                continue
            if _AREA_HEADER.match(s) or _VL_HEADER.match(s) or _MYSKAI_HEADER.match(s):
                out.append(ParsedLine(no, None, None, s, True, part))
                continue
            m = _DIALOGUE_WITH_UNIT.match(s)
            if m:
                speaker, unit, t = m.group(1).strip(), m.group(2), m.group(3)
                if t:
                    out.append(ParsedLine(no, speaker, unit, t, False, part))
                    continue
            m = _DIALOGUE_PLAIN.match(s)
            if m and not s.startswith("("):
                speaker, t = m.group(1).strip(), m.group(2)
                if t:
                    out.append(ParsedLine(no, speaker, None, t, False, part))
                    continue
            # 容错：其余非空非括号行视为台词（speaker 空）
            # 全/半角括号开头的旁白行不收录（与 CN 解析器一致，避免错位）
            if not s.startswith(("(", "（")):
                out.append(ParsedLine(no, None, None, s, False, part))
        return out, parts

    def _parse_cn_items(self, path: Path, stem: str) -> list[tuple]:
        """提取 CN 文件的台词与标记行，返回 [("d", speaker, text) | ("m", None, None)]。

        收录/排除规则与 JP _parse_lines 对称（标题行、标记、括号旁白、技能名均跳过），
        避免两侧行数不一致导致错位。标记行保留用于分段锚定配对。
        """
        out: list[tuple] = []
        first = True
        for raw in path.read_text(encoding="utf-8").splitlines():
            s = raw.strip()
            if not s:
                continue
            if first:
                first = False
                continue
            if self._is_title_line(s, stem):
                continue
            if s.startswith("（") and s.endswith("）") and s[1:-1] in CN_MARKER_TEXTS:
                out.append(("m", None, None))   # 转场标记（对应 JP MARKER_TEXTS）
                continue
            if s.startswith("（") and "：" in s and ("登场角色" in s or "登場" in s):
                continue               # 与 JP 一致：角色表整行丢弃（不产生锚点）
            if s.startswith("【") and s.endswith("】"):
                out.append(("m", None, None))
                continue
            if s.startswith("<") and s.endswith(">"):
                out.append(("m", None, s))
                continue
            if s.startswith("《") and s.endswith("》"):
                out.append(("m", None, s))      # CN 分篇标记：《卡牌剧情（上篇）》
                continue
            if _AREA_HEADER.match(s) or _VL_HEADER.match(s) or _MYSKAI_HEADER.match(s):
                out.append(("m", None, s))      # 区域对话/演唱会/我的世界小节头（代码名与 JP 一致）
                continue
            if (s.startswith("Skill name") and ":" in s) or \
               (s.startswith("技能名") and "：" in s):
                out.append(("m", None, None))
                continue
            m = _DIALOGUE_WITH_UNIT.match(s)
            if m:
                t = m.group(3)
                if t:
                    out.append(("d", m.group(1).strip(), t))
                continue
            m = _DIALOGUE_PLAIN.match(s)
            if m and not s.startswith("（"):
                t = m.group(2)
                if t:
                    out.append(("d", m.group(1).strip(), t))
                continue
            # 与 JP 对称：其余非空非括号非标记行视为台词（旁白等）
            if not s.startswith(("（", "(")):
                out.append(("d", "", s))
        return out

    def _parse_dialogue_order(self, path: Path, stem: str) -> list[tuple[str, str]]:
        """仅台词行（兼容旧调用/调试）。"""
        return [(sp, t) for kind, sp, t in self._parse_cn_items(path, stem)
                if kind == "d"]

    @staticmethod
    def _apply_section(jr: list[ParsedLine], res: list,
                       pairs: list[tuple]) -> None:
        """把小节配对结果（含 None=不配对）写入 pairs 列表。"""
        for l, p in zip(jr, res):
            if p is not None:
                pairs.append((l, p[0], p[1], p[2]))

    def _match_cn_pairs(self, jp_lines: list[ParsedLine],
                        cn_items: list[tuple], story_type: str = "") -> list[tuple]:
        """CN 台词分段锚定配对，返回 [(ParsedLine, cn_text, cn_speaker, inferred)]。

        与 _pair_cn 同一套对齐逻辑，但保留 CN 说话人（供校验/调试）。
        """
        # 区域对话/虚拟演唱会/我的世界：小节头代码名两侧一致，按小节精确配对
        # （顺序无关、缺节不漂移）
        for hdr in (_AREA_HEADER, _VL_HEADER, _MYSKAI_HEADER):
            if any(l.is_marker and hdr.match(l.text or "") for l in jp_lines):
                return self._match_by_headers(jp_lines, cn_items, hdr, story_type)
        jp_runs: list[list[ParsedLine]] = [[]]
        for l in jp_lines:
            if l.is_marker:
                jp_runs.append([])
            else:
                jp_runs[-1].append(l)
        cn_runs: list[list[tuple[str, str]]] = [[]]
        for kind, sp, t in cn_items:
            if kind == "m":
                cn_runs.append([])
            else:
                cn_runs[-1].append((sp, t))
        pairs: list[tuple] = []

        if len(jp_runs) == len(cn_runs):
            for jr, cr in zip(jp_runs, cn_runs):
                self._apply_section(jr, self._pair_section(jr, cr), pairs)
            return pairs
        # 标记结构不一致（如 CN 少一个场景标记）：以「对话段长度序列」为指纹对齐——
        # 长度相等的段块是一一对应的锚点（段内台词数相同，按序配对必然正确）；
        # 非相等块内按序前缀配对（错位被限制在块内，下一个锚点自动重新对齐）。
        from difflib import SequenceMatcher
        sm = SequenceMatcher(None, [len(r) for r in jp_runs],
                             [len(r) for r in cn_runs], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for jr, cr in zip(jp_runs[i1:i2], cn_runs[j1:j2]):
                    self._apply_section(jr, self._pair_section(jr, cr), pairs)
            else:
                jp_d = [l for r in jp_runs[i1:i2] for l in r]
                cn_d = [(sp, t) for r in cn_runs[j1:j2] for sp, t in r]
                self._apply_section(jp_d, self._pair_section(jp_d, cn_d), pairs)
        return pairs

    @staticmethod
    def _pair_section(jr: list[ParsedLine], cr: list[tuple[str, str]]) -> list:
        """小节内配对，返回 [(cn_text, cn_speaker, inferred) | None]（None=不配对）。

        - CN 行数足够时：一一对应（inferred=False）；
        - JP 行更多时：重复原文（齐声行等）复用该小节首个译文的翻译，
          不消耗 CN 行——国服字幕会把齐声等重复行合并，非一一对应，
          按序硬配对会整体错位。此分支下所有配对均标记 inferred=True
          （行数不一致时无法保证一一对应，译文可能不准确）。
        """
        res: list = [None] * len(jr)
        if len(jr) <= len(cr):
            for i, l in enumerate(jr):
                res[i] = (cr[i][1], cr[i][0], False)
            return res
        seen: dict[str, str] = {}
        ci = 0
        for i, l in enumerate(jr):
            if l.text in seen:
                res[i] = (seen[l.text], "", True)
                continue
            if _WEAK_LINE.fullmatch(l.text):
                # 弱行（省略号等）：国服数据常缺这类行，不消耗 CN 行，
                # 留给同文回填（避免从缺行处开始整体错位）
                continue
            if ci < len(cr):
                sp, t = cr[ci]          # cr 元素为 (speaker, text)
                seen[l.text] = t
                res[i] = (t, sp, True)
                ci += 1
        return res

    @staticmethod
    def _align_vl_section(jr: list[ParsedLine], cr: list[tuple[str, str]],
                          speaker_map: dict) -> list:
        """虚拟演唱会·行数不等小节：DNA 式半全局序列比对（Needleman-Wunsch 风格）。

        - 替换矩阵：说话人一致 +2，不一致禁止（-1e9，绝不错配角色）；
        - 空位罚分（行类型加权）：
          JP 侧缺行：弱行（省略号等）0.2 / 节内重复行 0.5 / 普通行 1.0；
          CN 侧多行：重复行（与相邻行同文）0.2 / 普通行 1.0；
        - 半全局：两端自由空位（容忍国服尾部截断）；
        - DP 保证全局最优（多点散布差异也最优），复杂度 O(n×m)。
        未配对行返回 None（由同文回填/暂无翻译兜底）。
        """
        n, m = len(jr), len(cr)
        jp_sp = [speaker_map.get(l.speaker, l.speaker) for l in jr]
        cn_sp = [sp or "" for sp, _t in cr]
        MATCH, MIS = 2.0, -1e9
        jr_texts = [l.text for l in jr]

        def jp_gap(i: int) -> float:
            if _WEAK_LINE.fullmatch(jr_texts[i]):
                return 0.2
            if jr_texts[i] in (jr_texts[:i] + jr_texts[i + 1:]):
                return 0.5
            return 1.0

        def cn_gap(j: int) -> float:
            t = cr[j][1]
            if (j > 0 and cr[j - 1][1] == t) or (j + 1 < m and cr[j + 1][1] == t):
                return 0.2
            return 1.0

        dp = [[0.0] * (m + 1) for _ in range(n + 1)]
        bt = [[""] * (m + 1) for _ in range(n + 1)]
        for i in range(1, n + 1):
            bt[i][0] = "u"
        for j in range(1, m + 1):
            bt[0][j] = "l"
        for i in range(1, n + 1):
            for j in range(1, m + 1):
                if jp_sp[i - 1] == cn_sp[j - 1]:
                    jp_dup = jr_texts[i - 1] in (jr_texts[:i - 1] + jr_texts[i:])
                    cn_dup = ((j - 1 > 0 and cr[j - 2][1] == cr[j - 1][1])
                              or (j < m and cr[j][1] == cr[j - 1][1]))
                    # 一侧是重复行（齐声等）、另一侧是唯一行：降分，
                    # 让重复行倾向被跳过（由同文回填补）而非抢占唯一行的译文
                    diag = dp[i - 1][j - 1] + (1.0 if jp_dup != cn_dup else MATCH)
                else:
                    diag = MIS
                up = dp[i - 1][j] - jp_gap(i - 1)
                left = dp[i][j - 1] - cn_gap(j - 1)
                if diag >= up and diag >= left:
                    dp[i][j], bt[i][j] = diag, "d"
                elif up >= left:
                    dp[i][j], bt[i][j] = up, "u"
                else:
                    dp[i][j], bt[i][j] = left, "l"
        # 半全局：从最后一行/列的全局最优位置开始回溯
        best_j = max(range(m + 1), key=lambda j: dp[n][j])
        best_i = max(range(n + 1), key=lambda i: dp[i][m])
        if dp[n][best_j] >= dp[best_i][m]:
            i, j = n, best_j
        else:
            i, j = best_i, m
        res: list = [None] * n
        while i > 0 or j > 0:
            if i > 0 and j > 0 and bt[i][j] == "d":
                i -= 1
                j -= 1
                res[i] = (cr[j][1], cr[j][0], True)
            elif i > 0 and (j == 0 or bt[i][j] == "u"):
                i -= 1
            else:
                j -= 1
        return res

    def _pair_cn(self, jp_lines: list[ParsedLine], cn_file: Path, stem: str,
                 story_type: str = "") -> None:
        """CN 台词分段锚定配对（见 _match_cn_pairs）：

        - 区域对话按小节头内部 id 精确配对（缺节整节留空，不影响其他小节）；
        - 其余文件以标记行切段，段内按序一一配对，错位被限制在单个小节内；
        - 小节内 CN 行数不足时按前缀配对（CN 仓库尾部缺失的常见情况），
          多出的 JP 行 text_cn 留空（显示「暂无翻译」，绝不错位到其他段落）。
        """
        cn_items = self._parse_cn_items(cn_file, stem)
        for l, t, sp, inf in self._match_cn_pairs(jp_lines, cn_items, story_type):
            l.text_cn = t
            l.cn_inferred = inf

    def _match_by_headers(self, jp_lines: list[ParsedLine],
                          cn_items: list[tuple], hdr_re,
                          story_type: str = "") -> list[tuple]:
        """小节头代码名精确配对：按代码名（areatalk02_243 / mc_2024christmas_1）一一对应。

        代码名两侧一致；CN 缺失的小节整节留空（暂无翻译），
        不会影响其他小节的配对（顺序无关）。
        虚拟演唱会且小节行数不等时，先按说话人序列对齐（方案2）。
        """
        cn_sections: dict[str, list[tuple[str, str]]] = {}
        cur: str | None = None
        for kind, sp, t in cn_items:
            m = hdr_re.match(t or "") if kind == "m" else None
            if m:
                cur = m.group(1)
                cn_sections.setdefault(cur, [])
            elif kind == "d":
                # 小节头之前的开场对话归入 "" 键（两侧对称）
                cn_sections.setdefault(cur or "", []).append((sp, t))
        # JP 侧按小节聚合（保持顺序）
        jp_sections: dict[str, list[ParsedLine]] = {}
        order: list[str] = []
        cur = None
        for l in jp_lines:
            if l.is_marker:
                m = hdr_re.match(l.text or "")
                if m:
                    cur = m.group(1)
                continue
            key = cur or ""
            if key not in jp_sections:
                jp_sections[key] = []
                order.append(key)
            jp_sections[key].append(l)
        # 虚拟演唱会：先用行数相等的小节学习本文件的说话人对应（国服译名偏好），
        # 行数不等的小节按说话人序列对齐（仅此情形启用，情况很少）
        speaker_map: dict | None = None
        if story_type == "virtual_live":
            speaker_map = dict(_VL_SPEAKER_MAP)
            for key in order:
                jr = jp_sections[key]
                cr = cn_sections.get(key)
                if not cr or len(jr) != len(cr):
                    continue
                for l, (sp, t) in zip(jr, cr):
                    if l.speaker and sp:
                        speaker_map[l.speaker] = sp
        pairs: list[tuple] = []
        for key in order:
            jr = jp_sections[key]
            cr = cn_sections.get(key)
            if not cr:
                continue
            if story_type == "virtual_live" and len(jr) != len(cr):
                res = self._align_vl_section(jr, cr, speaker_map)
            else:
                res = self._pair_section(jr, cr)
            self._apply_section(jr, res, pairs)
        return pairs

    # ---------- 元数据（设计 9.4） ----------

    @staticmethod
    def _parse_chapter(episode_id: str) -> int | None:
        m = re.match(r"[A-Za-z]+_?(\d+)[-_]", episode_id)
        if m:
            return int(m.group(1))
        m = re.match(r"(\d+)", episode_id)
        return int(m.group(1)) if m else None

    @staticmethod
    def _parse_event_id(story_key: str, episode_id: str) -> int | None:
        # 卡面剧情文件名带 (event_N) 后缀 → 所属活动；优先于目录编号
        m = re.search(r"\(event_(\d+)\)", episode_id)
        if m:
            return int(m.group(1))
        m = re.match(r"(\d+)", story_key)
        if m:
            return int(m.group(1))
        m = re.match(r"(\d+)", episode_id)
        return int(m.group(1)) if m else None

    @staticmethod
    def _parse_roles(story_type: str, story_key: str) -> tuple[str | None, str | None]:
        if story_type == "card":
            m = re.match(r"\d+\s+([A-Za-z]+)_(.+)$", story_key)
            if m:
                return m.group(1), m.group(2)
        return None, None

    def _release_order(self, story_type: str, event_id: int | None, chapter: int | None,
                       episode_id: str, file_name: str = "", rel_path: str = "") -> int:
        """实装顺序近似（设计 9.4：仓库无日期字段）。

        优先使用提交历史解析出的真实日期（release_dates 映射，1000000+天数，
        精确日期永远排在启发式近似之上）；无日期时按以下时间带：
        - 活动相关（event/card/area/virtual_live）：按活动号 100000 + 活动号×10；
          卡面按文件名 (event_NNN) 标记定位，无标记卡面（含生日卡）按编号在
          相邻锚点之间插值，紧随所属活动；
        - 我的世界：随四周年 Mix 活动（锚点活动号 MYSEKAI_ANCHOR_EVENT）；
        - 特殊剧情：sp 序号（早于全部活动）；
        - 自我介绍/主线：游戏上线初期（最早带）。
        """
        if rel_path and rel_path in self.release_dates:
            d = self.release_dates[rel_path]
            days = (int(d[:4]), int(d[5:7]), int(d[8:10]))
            from datetime import date
            return 1000000 + (date(*days) - date(2020, 1, 1)).days
        base = {"main": 0, "event": 100000, "card": 200000, "area": 300000,
                "virtual_live": 400000, "special": 500000, "self": 500000,
                "mysekai": 500000}.get(story_type, 600000)
        if story_type == "main":
            m = re.search(r"(\d+)$", episode_id)
            seq = int(m.group(1)) if m else 0
            return (chapter or 0) * 1000 + seq
        if story_type in ("card", "area", "virtual_live"):
            m = re.search(r"event[_ ]?(\d+)", file_name)
            if m:
                offset = {"card": 1, "area": 2, "virtual_live": 3}[story_type]
                return 100000 + int(m.group(1)) * 10 + offset
        if story_type == "card":
            m = re.search(r"^(\d+)", episode_id)
            if m:
                cid = int(m.group(1))
                eid = self._card_event(cid)   # 无标记卡面按锚点插值活动区间
                if eid:
                    return 100000 + eid * 10 + 1
                return 200000 + cid * 10
        if story_type == "mysekai":
            # 随四周年 Mix 活动实装（锚点活动号可调）
            return 100000 + MYSEKAI_ANCHOR_EVENT * 10 + 5
        if story_type == "self":
            m = re.search(r"^(\d+)", episode_id)
            return 9000 + (int(m.group(1)) if m else 0) * 10
        if story_type == "special":
            m = re.search(r"^sp0*(\d+)", file_name)  # sp 序号按时间递增
            if m:
                return 50000 + int(m.group(1)) * 10
        if story_type == "area":
            # 区域对话（talk_aprilfool2022 等）：按编号尾数确定性排序
            # （如愚人节按年份），不再用进程随机 hash
            m = re.search(r"(\d+)$", episode_id)
            return base + (int(m.group(1)) if m else 0)
        if event_id is not None:
            return base + event_id * 10
        import zlib
        return base + zlib.crc32(episode_id.encode("utf-8")) % 10000

    def _event_cadence(self) -> float:
        """相邻已知日期的活动间平均间隔（天），外推节奏用。"""
        if self._cadence_days is None:
            from datetime import date as _date
            known = sorted(self._event_dates)
            gaps = []
            for a, b in zip(known, known[1:]):
                gaps.append((_date.fromisoformat(self._event_dates[b])
                             - _date.fromisoformat(self._event_dates[a])).days
                            / (b - a))
            self._cadence_days = (sum(gaps) / len(gaps)) if gaps else 9.0
        return self._cadence_days

    def _infer_event_order(self, event_id: int) -> tuple[int, str] | None:
        """无日期文件的活动时间兜底：按相邻已知日期活动插值，
        超出最新活动时按平均节奏外推（保证新活动排在最新位置）。
        返回 (release_order, ISO 日期)；活动完全无锚点时返回 None。"""
        if not self._event_dates:
            return None
        from bisect import bisect
        from datetime import date, timedelta
        known = sorted(self._event_dates)
        if event_id in known:
            d = date.fromisoformat(self._event_dates[event_id])
        else:
            i = bisect(known, event_id)
            if i == 0:
                d = date.fromisoformat(self._event_dates[known[0]]) - timedelta(
                    days=round(self._event_cadence() * (known[0] - event_id)))
            elif i == len(known):
                d = date.fromisoformat(self._event_dates[known[-1]]) + timedelta(
                    days=round(self._event_cadence() * (event_id - known[-1])))
            else:
                lo, hi = known[i - 1], known[i]
                d1 = date.fromisoformat(self._event_dates[lo])
                d2 = date.fromisoformat(self._event_dates[hi])
                frac = (event_id - lo) / (hi - lo)
                d = d1 + timedelta(days=round((d2 - d1).days * frac))
        return 1000000 + (d - date(2020, 1, 1)).days, d.isoformat()
