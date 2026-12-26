"""结果筛选（FR-6，对应设计 6.2 filtering.py）。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FilterCriteria:
    story_types: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)          # 团体缩写 Ln/MMJ/VBS/WxS/N25/VS
    characters: list[str] = field(default_factory=list)
    event_ids: list[int] = field(default_factory=list)
    event_windows: list[tuple[str, str]] = field(default_factory=list)
    # 活动筛选的日期窗口（活动实装日 ~ +9 天）：卡面/虚拟演唱会剧情无活动号，
    # 按实装日期归入所属活动
    start_date: str | None = None      # YYYY-MM-DD
    end_date: str | None = None

    def is_empty(self) -> bool:
        return not (self.story_types or self.groups or self.characters
                    or self.event_ids or self.event_windows
                    or self.start_date or self.end_date)


_VS_NAMES = ("ミク", "リン", "レン", "ルカ", "MEIKO", "KAITO",
             "初音ミク", "鏡音リン", "鏡音レン", "巡音ルカ")
# 无说话人台词（speaker 为空的台词）的特殊角色名：输入「无说话人」即可查到，
# 别名：滚木、棍母。「旁白」不再作为别名（保留其纯国服译名含义，
# 只命中国服译作「旁白」的日服台词，如 ナレーション）。
NARRATION_NAME = "无说话人"
# 26 名角色 → 所属团体（组合说话人 穂波・一歌 命中任意成员即算）
_CHAR_GROUPS = {
    "一歌": "Ln", "咲希": "Ln", "穂波": "Ln", "志歩": "Ln",
    "みのり": "MMJ", "遥": "MMJ", "愛莉": "MMJ", "雫": "MMJ",
    "こはね": "VBS", "杏": "VBS", "彰人": "VBS", "冬弥": "VBS",
    "司": "WxS", "えむ": "WxS", "寧々": "WxS", "類": "WxS",
    "奏": "N25", "まふゆ": "N25", "絵名": "N25", "瑞希": "N25",
}


def _speaker_candidates(speaker: str) -> set[str]:
    """说话人的候选名：主体 + 括号内名字。

    剧本角色格式如「珀加索斯（司）」「アレン (レン)」——括号内的
    真实角色才是团体归属依据（WxS 活动剧本角色最常见）。
    """
    import re as _re
    sp = (speaker or "").strip()
    cands = {sp.split(" (")[0].strip()}
    for m in _re.findall(r"[（(]([^（）()]+)[）)]", sp):
        cands.add(m.strip())
    return {c for c in cands if c}


def _is_vs_speaker(speaker: str) -> bool:
    """虚拟歌手判定：主体或括号内名字为 VS 名字（含 ミク-Ln 式标注）。"""
    return any(v in c for c in _speaker_candidates(speaker) for v in _VS_NAMES)


def _speaker_groups(speaker: str) -> set[str]:
    """说话人所属团体（组合说话人/剧本角色括号内真实角色返回多个）；
    非 26 角色返回空集。括号内带团体码的名字（ミクの声 (ミク-Ln)）按
    团体码归属；剧本艺名等无法推断时返回空集。"""
    import re as _re
    groups: set[str] = set()
    for c in _speaker_candidates(speaker):
        groups |= {g for n, g in _CHAR_GROUPS.items() if n in c}
        m = _re.search(r"(Ln|MMJ|VBS|WxS|N25|VS)", c)
        if m and any(("一" <= ch <= "鿿") or ("ぁ" <= ch <= "ん")
                     or ("ァ" <= ch <= "ヶ") for ch in c):
            groups.add(m.group(1))   # ミク-Ln 式带团体码的名字
    return groups


def _character_candidates(sp: str, names: dict, mains: list[dict]) -> list[str]:
    """角色筛选候选名：说话人本身 + 国服中文名；主要角色再加中日全名、
    假名读音与罗马音（小豆泽 ↔ 小豆沢こはね ↔ こはね ↔ あずさわこはね
    ↔ kohane）；无说话人台词归为特殊角色「无说话人」。"""
    cn = names.get(sp)
    cands = [x for x in ([sp] + ([cn] if cn else [])) if x]
    if not cands:
        cands = [NARRATION_NAME, "滚木", "棍母"]
    sp_cands = _speaker_candidates(sp)   # 提升到循环外：26 角色循环不再重复正则
    for mc in mains:
        if mc["short"] in sp_cands:
            cands += [mc["jp"], mc["cn"]]
            if mc.get("reading"):
                cands.append(mc["reading"])
            if mc.get("romaji"):
                cands.append(mc["romaji"])
            if mc.get("abbr"):
                cands.append(mc["abbr"])
    return cands


def _input_terms(c: str) -> set[str]:
    """角色输入变体：原文 + 小写（罗马音）+ 平假名（片假名输入归一）。"""
    from .normalizer import TextNormalizer
    terms = {c, c.lower()}
    try:
        kana = TextNormalizer.to_hiragana(c)
        if kana and kana != c:
            terms.add(kana)
    except Exception:
        pass
    return terms


def character_match_rank(sp: str, names: dict, mains: list[dict],
                         inputs: list[str]) -> int:
    """角色匹配程度（角色筛选 + 相关度排序时的次级排序键）：
    0=候选名与输入完全相等（最直接），1=包含/被包含，2=仅全名等弱匹配。
    数值小者排前。多个角色输入时取最优（min）。"""
    if not inputs:
        return 2
    cands = _character_candidates(sp, names, mains)
    best = 2
    for c in inputs:
        terms = _input_terms(c)
        if any(t in cands for t in terms):
            best = min(best, 0)
        elif any(t in x or x in t for t in terms for x in cands):
            best = min(best, 1)
    return best


class FilterEngine:
    @staticmethod
    def apply(criteria: FilterCriteria, rows: list[dict],
              speaker_names: dict[str, str] | None = None,
              main_characters: list[dict] | None = None) -> list[dict]:
        """rows 为含元数据字段的行字典：story_type/unit/speaker/event_id。

        speaker_names：角色日文名→国服中文名对照；
        main_characters：26 位主要角色的中日全名（小豆泽 → こはね 等全名匹配）。
        """
        if criteria is None or criteria.is_empty():
            return rows
        names = speaker_names or {}
        mains = main_characters or []
        out = []
        for r in rows:
            if criteria.story_types and r.get("story_type") not in criteria.story_types:
                continue
            sp = r.get("speaker") or ""
            if criteria.groups:
                unit = r.get("unit")
                sg = _speaker_groups(sp)
                # 团体匹配优先级：
                # 1) 行级单位标注（ミク (Ln) 等虚拟歌手台词）；
                # 2) 说话人所属团体（26 角色，Mix 活动等跨团剧情的关键）；
                # 3) 无角色信息的行（旁白/路人）按剧情归属推断；
                # 4) VS 组合额外包含所有虚拟歌手的台词。
                ok = (unit in criteria.groups
                      or bool(sg & set(criteria.groups))
                      or (not sg and r.get("group_name") in criteria.groups)
                      or ("VS" in criteria.groups and _is_vs_speaker(sp)))
                if not ok:
                    continue
            if criteria.characters:
                cands = _character_candidates(sp, names, mains)
                # 包含匹配 + 中日名/假名读音/罗马音互通
                if not any(t == x or t in x or x in t
                           for c in criteria.characters for t in _input_terms(c)
                           for x in cands):
                    continue
            if criteria.event_ids and r.get("event_id") not in criteria.event_ids:
                st = r.get("story_type")
                rd2 = r.get("release_date")
                in_window = (st in ("card", "virtual_live") and rd2 is not None
                             and any(ws <= rd2 <= we
                                     for ws, we in criteria.event_windows))
                if not in_window:
                    continue
            rd = r.get("release_date")
            sd = getattr(criteria, "start_date", None)
            ed = getattr(criteria, "end_date", None)
            if sd and (not rd or rd < sd):
                continue
            if ed and (not rd or rd > ed):
                continue
            out.append(r)
        return out
