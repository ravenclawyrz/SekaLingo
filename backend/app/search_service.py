"""查询服务（UC-01/02/03/04/05，对应设计 6.4 SearchService）。

流程：校验 → QueryParser → Matcher → 轻量行评分筛选排序 → 分页 → 仅当页取完整行。
性能要点：评分/筛选/排序只用轻量行（无文本），完整行仅在确定当页 50 条后获取。
"""
from __future__ import annotations

from dataclasses import dataclass

from domain.filtering import FilterCriteria as DomainCriteria, FilterEngine
from domain.matcher import MatchInfo, Matcher
from domain.query_parser import InputError, ParseSettings, QueryParser
from domain.scoring import RelevanceScorer
from infra.story_db import DialogueRecord, StoryDatabase

DEFAULT_SORT = "relevance"


@dataclass
class SortSpec:
    key: str = DEFAULT_SORT       # relevance / release
    order: str = "desc"           # asc / desc


class SearchService:
    def __init__(self, parser: QueryParser, matcher: Matcher, scorer: RelevanceScorer,
                 db: StoryDatabase, favorites, analyzer, translation_errors=None,
                 speaker_names=None, main_characters=None):
        self.parser = parser
        self.matcher = matcher
        self.scorer = scorer
        self.db = db
        self.favorites = favorites
        self.analyzer = analyzer
        self.translation_errors = translation_errors
        self.speaker_names = speaker_names or {}
        self.main_characters = main_characters or []
        self._speakers: list[tuple[str, int]] | None = None
        # 角色筛选加速缓存（说话人索引通道4）
        self._char_ids_cache: dict[tuple, frozenset] = {}
        self._speaker_cands_cache: dict[str, list] = {}

    def reset_caches(self) -> None:
        """数据更新后清空角色索引相关缓存（行号可能因重导变化）。"""
        self._char_ids_cache.clear()
        self._speaker_cands_cache.clear()
        self._speakers = None
        self.matcher.index.reset_channel_state()

    def _character_ids(self, inputs: list[str]):
        """角色输入 → 匹配行 id 集合（说话人索引通道4，语义与 FilterEngine
        角色匹配完全一致）；索引未构建时返回 None（调用方走 SQL 兜底）。"""
        if not self.matcher.index.speaker_available():
            return None
        key = tuple(inputs)
        hit = self._char_ids_cache.get(key)
        if hit is not None:
            return hit
        from domain.filtering import _character_candidates, _input_terms
        speakers = self.matcher.index.speakers()
        cands_cache = self._speaker_cands_cache
        ids: set = set()
        for sp in speakers:
            cands = cands_cache.get(sp)
            if cands is None:
                cands = _character_candidates(sp, self.speaker_names,
                                              self.main_characters)
                cands_cache[sp] = cands
            if any(t == x or t in x or x in t
                   for c in inputs for t in _input_terms(c) for x in cands):
                ids |= self.matcher.index.speaker_ids(sp)
        out = frozenset(ids)
        self._char_ids_cache[key] = out
        return out

    def search_speakers(self, q: str = "", limit: int = 20) -> list[dict]:
        """说话人搜索匹配（角色筛选下拉用）。

        q 为空：仅返回 26 位主要角色 + 特殊角色「无说话人」；
        q 非空：优先匹配主要角色（按中日全名/简称）与「无说话人」，再匹配语料说话人。
        """
        from domain.filtering import NARRATION_NAME
        if self._speakers is None:
            rows = self.db._con().execute(
                "SELECT speaker, COUNT(*) c FROM lines"
                " WHERE speaker IS NOT NULL AND speaker != ''"
                " GROUP BY speaker ORDER BY c DESC").fetchall()
            self._speakers = [(r["speaker"], r["c"]) for r in rows]
            self._narration_count = self.db._con().execute(
                "SELECT COUNT(*) FROM lines"
                " WHERE is_marker=0 AND (speaker IS NULL OR speaker = '')"
            ).fetchone()[0]
        q = (q or "").strip()
        # 简称 → 语料条数
        counts = {sp: c for sp, c in self._speakers}
        out: list[dict] = []
        from domain.filtering import _input_terms
        qterms = _input_terms(q) if q else set()
        ql = q.lower()
        ranked_mains: list[tuple[int, dict]] = []
        for mc in self.main_characters:
            if q:
                mc_fields = [mc["jp"], mc["cn"], mc["short"],
                             mc.get("reading", ""), mc.get("romaji", ""),
                             mc.get("abbr", "")]
                if not any(t in f or f in t for t in qterms for f in mc_fields if f):
                    continue
            # 匹配程度排序（0 最优先）：
            # 0 = 任一字段精确相等（含罗马音/简称精确命中）
            # 1 = 输入是中日全名/短名/读音的一部分（「白石」→白石杏）
            # 2 = 中日字段是输入的一部分（长输入包含，如「小豆泽心羽毛球」）
            # 3 = 输入是简称/罗马音的一部分（kohane ⊂ azusawa kohane）
            # 4 = 简称/罗马音是输入的一部分（「kohane」包含 an）——最后
            rank = 4
            if ql:
                cjk = [mc["jp"].lower(), mc["cn"].lower(),
                       mc["short"].lower(), mc.get("reading", "").lower()]
                ascii_f = [mc.get("romaji", "").lower(),
                           mc.get("abbr", "").lower()]
                if ql in cjk or ql in ascii_f:
                    rank = 0
                elif any(ql in f for f in cjk if f):
                    rank = 1
                elif any(f and f in ql for f in cjk):
                    rank = 2
                elif any(f and ql in f for f in ascii_f):
                    rank = 3
            ranked_mains.append((rank, {
                "speaker": mc["short"],
                "cn": mc["cn"],
                "jpFull": mc["jp"],
                "cnFull": mc["cn"],
                "count": counts.get(mc["short"], 0),
            }))
        ranked_mains.sort(key=lambda t: (t[0], -t[1]["count"]))
        out.extend(item for _, item in ranked_mains)
        # 特殊角色「无说话人」（speaker 为空的台词），别名：滚木、棍母
        if not q or q in (NARRATION_NAME, "滚木", "棍母"):
            out.append({
                "speaker": NARRATION_NAME,
                "cn": "无说话人台词",
                "jpFull": NARRATION_NAME,
                "cnFull": "无说话人台词",
                "count": self._narration_count,
            })
        if not q:
            return out[:limit]
        seen = {o["speaker"] for o in out}
        for sp, c in self._speakers:
            if sp in seen:
                continue
            cn = self.speaker_names.get(sp)
            if q not in sp and (not cn or q not in cn):
                continue
            out.append({"speaker": sp, "cn": cn, "count": c})
            if len(out) >= limit:
                break
        return out[:limit]

    # ---------- 公开入口 ----------

    def search(self, query: str, settings: dict, filters: dict | None = None,
               sort: SortSpec | None = None, page: int = 1, page_size: int = 50) -> dict:
        page = max(1, page)
        page_size = max(1, min(500, page_size))
        q = (query or "").strip()
        # 空查询（全通配符）：仅在带筛选时允许，SQL 直接按筛选条件取行，
        # 结果不超过 1000 条时不提示「结果过多」；无筛选时按输入校验拒绝
        effective = filters and any(filters.get(k) for k in (
            "storyTypes", "groups", "characters", "eventIds",
            "startDate", "endDate"))
        if (not q or all(ch in "〜～~∼…" for ch in q)) and not effective:
            raise InputError("请输入查询内容（设置筛选条件后可留空查询全部）")
        if filters and filters.get("eventIds"):
            filters = dict(filters)
            filters["eventWindows"] = self._event_windows(filters["eventIds"])
        if q in ("", "〜", "～", "~") and effective:
            return self._search_all(settings, filters, sort, page, page_size)
        scored = self._execute(q, settings, filters)  # [(score, MatchInfo)]
        # 排序
        sort = sort or SortSpec()
        if sort.key == "release":
            light = self.db.light_rows([m.line_id for _, m in scored])
            # 实装时间相同时按相关度从高到低（两步稳定排序）
            scored.sort(key=lambda t: t[0])
            scored.sort(key=lambda t: light[t[1].line_id]["release_order"],
                        reverse=(sort.order == "desc"))
        else:  # relevance：评分元组升序为最优在前，desc = 相关度从高到低
            # 同分时实装时间方向（设置）：desc=晚在前/asc=早在前，与主排序方向无关
            tie = settings.get("tiebreak_release_order") or "asc"
            if (tie == "desc") != (sort.order == "asc"):
                # 补正末层符号，抵消主排序反转对平局方向的影响
                scored = [(s[:-1] + (-s[-1],), m) for s, m in scored]
            scored.sort(key=lambda t: t[0], reverse=(sort.order == "asc"))
        total = len(scored)
        items = self._fetch_items(scored[(page - 1) * page_size: page * page_size],
                                  settings)
        return {"total": total, "page": page, "pageSize": page_size,
                "tooMany": total > 1000, "items": items}

    def get_detail(self, line_id: int, settings: dict) -> dict | None:
        line = self.db.get_line(line_id)
        if line is None:
            return None
        context = self.db.get_context(line_id)
        item = self.to_item_from_line(line, settings, spans=None)
        queries = self.favorites.queries_for([line_id]).get(line_id) or []
        item["favorite"] = bool(queries)
        item["favoriteQueries"] = list(queries)
        item["favoriteCategories"] = self.favorites.categories_for([line_id]).get(line_id) or []
        ids = [line_id] + [c.id for c in context]
        errs = self.translation_errors.contains(ids) if self.translation_errors else set()
        item["translationError"] = line_id in errs
        return {
            "line": item,
            "context": [{"lineId": c.id, "textRaw": c.text_raw, "speaker": c.speaker,
                         "textCn": c.text_cn,
                         "translationUncertain": bool(c.cn_inferred),
                         "translationError": c.id in errs,
                         "isCurrent": c.id == line_id} for c in context],
        }

    # ---------- 空查询（全通配符 + 筛选） ----------

    def _search_all(self, settings: dict, filters: dict | None,
                    sort: SortSpec | None, page: int, page_size: int) -> dict:
        """空查询：按筛选条件 SQL 取全部台词行（角色/团体/类型/活动号）。"""
        from domain.filtering import _VS_NAMES, _CHAR_GROUPS
        f = filters or {}
        conds = ["l.is_marker = 0"]
        params: list = []
        sts = f.get("storyTypes") or []
        if sts:
            conds.append("s.story_type IN (%s)" % ",".join("?" * len(sts)))
            params += sts
        eids = f.get("eventIds") or []
        if eids:
            wcond = ["s.event_id IN (%s)" % ",".join("?" * len(eids))]
            params += eids
            for ws, we in (f.get("eventWindows") or []):
                wcond.append("(s.story_type IN ('card','virtual_live')"
                             " AND s.release_date BETWEEN ? AND ?)")
                params += [ws, we]
            conds.append("(" + " OR ".join(wcond) + ")")
        sd = f.get("startDate") or None
        if sd:
            conds.append("s.release_date >= ?")
            params.append(sd)
        ed = f.get("endDate") or None
        if ed:
            conds.append("s.release_date <= ?")
            params.append(ed)
        chars = f.get("characters") or []
        char_ids = self._character_ids(chars) if chars else None
        if chars and char_ids is None:
            # 说话人索引未构建时的 SQL 兜底（LIKE 全表扫描）
            from domain.filtering import NARRATION_NAME
            cc = []
            for c in chars:
                if c in (NARRATION_NAME, "滚木", "棍母"):
                    # 特殊角色「无说话人」：匹配 speaker 为空的台词
                    cc.append("(l.speaker IS NULL OR l.speaker = '')")
                    continue
                spk = set()
                for sp, cn in self.speaker_names.items():
                    if c in sp or c in cn or sp in c or cn in c:
                        spk.add(sp)
                for mc in self.main_characters:
                    if (c in mc["jp"] or c in mc["cn"] or c in mc["short"]
                            or (mc.get("reading") and c in mc["reading"])
                            or (mc.get("romaji") and c.lower() in mc["romaji"])
                            or (mc.get("abbr") and c.lower() == mc["abbr"])):
                        spk.add(mc["short"])
                spk.add(c)
                parts = ["l.speaker IN (%s)" % ",".join("?" * len(spk))]
                p2 = list(spk)
                # 任意包含兜底（路人名等）
                parts.append("l.speaker LIKE ?")
                p2.append(f"%{c}%")
                cc.append("(" + " OR ".join(parts) + ")")
                params += p2
            conds.append("(" + " OR ".join(cc) + ")")
        elif char_ids is not None:
            # 说话人索引：行号集合 + 临时表（查询时 CROSS JOIN 强制以
            # 角色行为外层循环，避免 SQLite 对 140 万行 lines 反向扫描）
            con = self.db._con()
            con.execute("CREATE TEMP TABLE IF NOT EXISTS t_charids"
                        " (id INTEGER PRIMARY KEY)")
            con.execute("DELETE FROM t_charids")
            with con:   # 单事务批量插入
                con.executemany("INSERT INTO t_charids (id) VALUES (?)",
                                [(i,) for i in char_ids])
        gs = f.get("groups") or []
        if gs:
            gcond = ["l.unit IN (%s)" % ",".join("?" * len(gs))]
            params += gs
            gcond.append("s.group_name IN (%s)" % ",".join("?" * len(gs)))
            params += gs
            if "VS" in gs:
                vs = ["l.speaker LIKE ?" for _ in _VS_NAMES]
                gcond.append("(" + " OR ".join(vs) + ")")
                params += [f"{n}%" for n in _VS_NAMES]
            # 说话人所属团体（Mix 活动等）
            for g in gs:
                members = [n for n, grp in _CHAR_GROUPS.items() if grp == g]
                if members:
                    mp = ["l.speaker LIKE ?" for _ in members]
                    gcond.append("(" + " OR ".join(mp) + ")")
                    params += [f"%{m}%" for m in members]
            conds.append("(" + " OR ".join(gcond) + ")")
        where = " AND ".join(conds)
        con = self.db._con()
        if char_ids is not None:
            sql_where = ("FROM t_charids t CROSS JOIN lines l"
                         " JOIN stories s ON l.story_id = s.id"
                         " WHERE t.id = l.id AND " + where)
        else:
            sql_where = ("FROM lines l JOIN stories s ON l.story_id = s.id"
                         " WHERE " + where)
        sort = sort or SortSpec()
        if sort.key == "relevance" and chars:
            # 空检索 + 角色筛选 + 相关度排序：查询相关度均等（全通配符），
            # 与词检索同一套 character_match_rank 按角色匹配程度排序
            from domain.filtering import character_match_rank
            ranked = con.execute(
                "SELECT l.id, l.speaker, s.release_order " + sql_where,
                params).fetchall()
            total = len(ranked)
            cache: dict[str, int] = {}

            def rank_of(sp) -> int:
                key = sp or ""
                r = cache.get(key)
                if r is None:
                    r = character_match_rank(key, self.speaker_names,
                                             self.main_characters, chars)
                    cache[key] = r
                return r

            tie = settings.get("tiebreak_release_order") or "asc"
            if (tie == "desc") != (sort.order == "asc"):
                ranked.sort(key=lambda r: (rank_of(r["speaker"]), -r["release_order"]),
                            reverse=(sort.order == "asc"))
            else:
                ranked.sort(key=lambda r: (rank_of(r["speaker"]), r["release_order"]),
                            reverse=(sort.order == "asc"))
            start = (page - 1) * page_size
            ids = [r["id"] for r in ranked[start:start + page_size]]
        else:
            total = con.execute(
                "SELECT COUNT(*) " + sql_where, params).fetchone()[0]
            order = ("s.release_order DESC" if sort.key == "release" and sort.order == "desc"
                     else "s.release_order ASC" if sort.key == "release"
                     else "l.id DESC")
            rows = con.execute(
                "SELECT l.id " + sql_where + f" ORDER BY {order}"
                " LIMIT ? OFFSET ?", params + [page_size, (page - 1) * page_size]).fetchall()
            ids = [r["id"] for r in rows]
        recs = {r.id: r for r in self.db.query_lines(ids)}
        fav = self.favorites.queries_for(ids)
        fav_cats = self.favorites.categories_for(ids)
        errs = self.translation_errors.contains(ids) if self.translation_errors else set()
        items = []
        for lid in ids:
            r = recs.get(lid)
            if r is None:
                continue
            it = self.to_item_from_line(r, settings or {}, spans=None)
            qs = fav.get(lid) or []
            it["favorite"] = bool(qs)
            it["favoriteQueries"] = list(qs)
            it["favoriteCategories"] = fav_cats.get(lid) or []
            it["translationError"] = lid in errs
            items.append(it)
        return {"total": total, "page": page, "pageSize": page_size,
                "tooMany": total > 1000, "items": items}

    # ---------- 内部管线（清单归纳复用） ----------

    def _execute(self, query: str, settings: dict, filters: dict | None = None):
        """解析 + 匹配 + 轻量行评分 + 筛选，返回 [(score, MatchInfo)]。"""
        ps = ParseSettings(
            tolerance=settings.get("tolerance", "weak"),
            contraction_enabled=settings.get("contraction_enabled", True),
            kana_kanji_enabled=settings.get("kana_kanji_enabled", True),
            wildcard_symbol=settings.get("wildcard_symbol", "〜"),
        )
        plan = self.parser.parse(query, ps)  # InputError → 400
        matches = self.matcher.match(plan)
        if not matches:
            return []
        chars = (filters.get("characters") or []) if filters else []
        char_prefiltered = False
        if chars:
            cids = self._character_ids(chars)
            if cids is not None:
                # 角色筛选先行：用说话人索引行号集合预过滤，
                # 跳过无关行的轻量行取数与逐行筛选
                matches = [m for m in matches if m.line_id in cids]
                char_prefiltered = True
            if not matches:
                return []
        light = self.db.light_rows([m.line_id for m in matches])
        scored: list[tuple] = []
        for m in matches:
            row = light.get(m.line_id)
            if row is None:
                continue
            score = self.scorer.score(m, row["release_order"])
            scored.append((score, m, row))
        if filters:
            scored = self._apply_filters(scored, filters,
                                         skip_characters=char_prefiltered)
            chars = filters.get("characters") or []
            if chars:
                # 角色筛选 + 相关度排序：相关度同层（命中形式、覆盖率相同）时，
                # 按角色匹配程度（说话人与角色输入的贴合度）次级排序
                from domain.filtering import character_match_rank
                out = []
                for score, m, row in scored:
                    rank = character_match_rank(row["speaker"] or "",
                                                self.speaker_names,
                                                self.main_characters, chars)
                    h, cov, cnt, rel = score
                    out.append(((h, cov, rank, cnt, rel), m, row))
                scored = out
        return [(s, m) for s, m, _ in scored]

    def _apply_filters(self, scored: list, filters: dict,
                       skip_characters: bool = False) -> list:
        """skip_characters：角色维度已用说话人索引行号集合预过滤，无需逐行重复。"""
        criteria = DomainCriteria(
            story_types=filters.get("storyTypes") or [],
            groups=filters.get("groups") or [],
            characters=[] if skip_characters else (filters.get("characters") or []),
            event_ids=filters.get("eventIds") or [],
            event_windows=[tuple(w) for w in (filters.get("eventWindows") or [])],
            start_date=filters.get("startDate") or None,
            end_date=filters.get("endDate") or None,
        )
        if criteria.is_empty():
            return scored
        out = []
        for score, m, row in scored:
            if FilterEngine.apply(criteria, [row], self.speaker_names,
                                  self.main_characters):
                out.append((score, m, row))
        return out

    def _event_windows(self, event_ids: list[int]) -> list[tuple[str, str]]:
        """活动实装日 ~ +9 天的日期窗口（卡面/虚拟演唱会剧情按日期归入活动）。"""
        from datetime import date as _date, timedelta as _td
        out = []
        try:
            marks = ",".join("?" * len(event_ids))
            for r in self.db._con().execute(
                    f"SELECT event_id, MIN(release_date) d FROM stories"
                    f" WHERE story_type='event' AND event_id IN ({marks})"
                    f" AND release_date IS NOT NULL GROUP BY event_id",
                    event_ids):
                end = _date.fromisoformat(r["d"]) + _td(days=9)
                out.append((r["d"], end.isoformat()))
        except Exception:  # noqa: BLE001
            pass
        return out

    def event_list(self, q: str | None = None) -> list[dict]:
        """活动列表（活动号+日文名+国服译名+最早实装日期），供前端筛选。

        q 非空时过滤：活动号 / 日文名 / 国服译名 / 26 位主要角色
        （名称、假名读音、罗马音、英文简称——与角色筛选同一套数据，
        经角色名反查活动名中出现的角色）。
        """
        import re as _re
        try:
            con = self.db._con()
            cur = con.execute(
                "SELECT event_id, MIN(story_key) AS name, MIN(release_date) AS date"
                " FROM stories WHERE story_type='event' AND event_id IS NOT NULL"
                " GROUP BY event_id ORDER BY event_id DESC")
            cn_map: dict[int, str] = {}
            jp_map: dict[int, str] = {}
            for r in con.execute(
                    "SELECT event_id, file_jp, file_cn FROM stories"
                    " WHERE story_type='event'"):
                if r["event_id"] not in jp_map and r["file_jp"]:
                    jp_parts = r["file_jp"].replace("\\", "/").split("/")
                    if len(jp_parts) >= 2:
                        jp_map[r["event_id"]] = jp_parts[1]
                if r["event_id"] not in cn_map and r["file_cn"]:
                    parts = r["file_cn"].replace("\\", "/").split("/")
                    if len(parts) >= 2:
                        cn_map[r["event_id"]] = parts[1]
            evs = [{"eventId": r["event_id"], "name": r["name"],
                    "nameJp": jp_map.get(r["event_id"]),
                    "nameCn": cn_map.get(r["event_id"]),
                    "date": r["date"]} for r in cur]
            if q:
                evs = self._filter_events_by_q(evs, q)
            return evs
        except Exception:  # noqa: BLE001
            return []

    def _filter_events_by_q(self, evs: list[dict], q: str) -> list[dict]:
        """活动列表按输入过滤：活动号/名称/译名 + 角色名反查（只认名称
        括号内的角色后缀，避免 ルカ 误中 ペイルカラー 类子串）。
        """
        import re as _re
        ql = q.lower().strip()
        if not ql:
            return evs
        # 角色匹配分级：
        # 强角色 = 字段精确相等（含罗马音/简称精确）或中日字段包含（长输入包含受开关控制）
        # 弱角色 = 简称/罗马音与输入互相包含（kohane ⊂ azusawa kohane / an ⊂ kohane）
        # 命中活动时：强角色 → 最前；弱角色 → 排在文本与锚点命中之后
        chars_strong: set[str] = set()
        chars_weak3: set[str] = set()   # 输入 ⊂ 简称/罗马音（kohane ⊂ azusawa kohane）
        chars_weak4: set[str] = set()   # 简称/罗马音 ⊂ 输入（kohane 包含 an）
        for mc in self.main_characters:
            cjk = [mc.get("jp", ""), mc.get("cn", ""), mc.get("short", ""),
                   mc.get("reading", "")]
            ascii_f = [mc.get("romaji", ""), mc.get("abbr", "")]
            names = {x for x in (mc.get("short", ""), mc.get("jp", ""),
                                 mc.get("cn", "")) if x}
            if any(ql == f.lower() for f in cjk + ascii_f if f) \
               or any(f and ql in f.lower() for f in cjk) \
               or any(f and f.lower() in ql for f in cjk):
                chars_strong.update(names)
            elif any(f and ql in f.lower() for f in ascii_f):
                chars_weak3.update(names)
            elif any(f and f.lower() in ql for f in ascii_f):
                chars_weak4.update(names)
        # 节日关键词 → 实装日期锚点（月-日），容差 2 天；
        # 排除开服期恰好落在锚点附近的活动（12/15 期非情人节/白情活动）
        HOLIDAY_ANCHORS = {
            "周年": ([(9, 30)], set()),
            "新年": ([(12, 31)], set()),
            "情人节": ([(1, 31)], {12}),
            "白色情人节": ([(2, 28), (2, 29)], {15}),
            "白情": ([(2, 28), (2, 29)], {15}),
        }
        anchors = None
        for k in sorted(HOLIDAY_ANCHORS, key=len, reverse=True):
            if k in ql:
                anchors = (HOLIDAY_ANCHORS[k][0], HOLIDAY_ANCHORS[k][1])
                break
        ranked: list[tuple[int, dict]] = []  # (匹配程度: 0括号角色/1锚点/2文本, 活动)
        for e in evs:
            blob = (f"{e['eventId']} {e['name']} {e.get('nameJp') or ''} "
                    f"{e.get('nameCn') or ''}").lower()
            if ql in blob:
                ranked.append((2, e))
                continue
            brackets = " ".join(_re.findall(r"[（(]([^)）]*)[)）]",
                                           f"{e.get('nameJp') or ''} "
                                           f"{e.get('nameCn') or ''}"))
            # 强角色括号命中 → 最前（0）；弱3级 → 锚点之后（3）；弱4级 → 最后（4）
            if any(c and c in brackets for c in chars_strong):
                ranked.append((0, e))
                continue
            if any(c and c in brackets for c in chars_weak3):
                ranked.append((3, e))
                continue
            if any(c and c in brackets for c in chars_weak4):
                ranked.append((4, e))
                continue
            if anchors and e.get("date"):
                from datetime import date as _d
                try:
                    d = _d.fromisoformat(e["date"])
                except ValueError:
                    continue
                if e["eventId"] in anchors[1]:
                    continue
                doy = (d.month, d.day)
                if any(abs((doy[0] * 31 + doy[1]) - (a[0] * 31 + a[1])) <= 2
                       for a in anchors[0]):
                    ranked.append((1, e))
        # 匹配程度高者在前，同程度按活动号新在前
        ranked.sort(key=lambda t: (t[0], -t[1]["eventId"]))
        return [e for _, e in ranked]

    def _fetch_items(self, ranked: list[tuple], settings: dict | None = None) -> list[dict]:
        """仅对给定命中取完整行并组装条目（分页后的 50 条，或归纳的 top N）。"""
        if not ranked:
            return []
        rows = {r.id: r for r in self.db.query_lines([m.line_id for _, m in ranked])}
        ids = [m.line_id for _, m in ranked]
        fav = self.favorites.queries_for(ids)
        fav_cats = self.favorites.categories_for(ids)
        errs = self.translation_errors.contains(ids) if self.translation_errors else set()
        items = []
        for _, m in ranked:
            self.matcher.fill_spans(m)  # 短词形命中的高亮区间仅对当页条目回填
            r = rows.get(m.line_id)
            if r is None:
                continue
            it = self.to_item(m, r, settings or {})
            queries = fav.get(r.id) or []
            it["favorite"] = bool(queries)
            it["favoriteQueries"] = list(queries)
            it["favoriteCategories"] = fav_cats.get(r.id) or []
            it["translationError"] = r.id in errs
            items.append(it)
        return items

    # ---------- 条目组装 ----------

    def to_item(self, m: MatchInfo, r: DialogueRecord, settings: dict | None = None) -> dict:
        spans = None if m.spans == [(-1, -1)] else m.spans
        return self.to_item_from_line(r, settings or {}, spans=spans)

    def to_item_from_line(self, r: DialogueRecord, settings: dict,
                          spans=None) -> dict:
        item = {
            "lineId": r.id,
            "textRaw": r.text_raw,
            "speaker": r.speaker,
            "unit": r.unit,
            "source": r.source,
            "translation": r.text_cn,
            "translationUncertain": bool(r.cn_inferred),
            "translationError": False,
            "furigana": None,
            "hitSpans": spans,
            "favorite": False,
            "favoriteQueries": [],
        }
        if settings.get("furigana_enabled", True) and self.analyzer.available:
            item["furigana"] = self._furigana(r.text_raw)
        return item

    def _furigana(self, text: str) -> list[list[str]] | None:
        """汉字段 → 平假名注音（FR-11：仅标注含汉字的词汇，平假名/片假名词汇不标注）。"""
        from domain.normalizer import TextNormalizer
        segs = []
        for m in self.analyzer.analyze(text):
            if not any("一" <= ch <= "鿿" for ch in m.surface):
                continue  # 仅汉字词汇
            if not m.reading or m.reading == "*" or m.reading == m.surface:
                continue
            segs.append([m.surface, TextNormalizer.to_hiragana(m.reading)])
        return segs or None
