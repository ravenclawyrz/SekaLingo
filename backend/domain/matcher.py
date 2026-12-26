"""匹配引擎（对应设计 6.2 matcher.py 与 10.2）：n-gram posting 交集 + 位置验证 + 段间间距约束。

性能策略：
- 短词形快速通道（≤2 字，单 gram 无需位置验证）：只取行号不解码 BLOB；
  命中位置在分页后由 fill_spans 仅对当页条目回填；
- 多 gram 词形：用 gram_stats 选最稀有 gram 作种子（候选集最小），
  其余 gram 仅对候选行做过滤查询（postings_for_lines）；
- 形态标记通道（channel 3）不截断（高频标记如 ⟨用て⟩ 行数远超 2 万，截断会漏结果）。

坐标空间说明：通道2（读音）的位置是读音串空间，与原文坐标不一致——
读音命中与原文命中分开存放，仅原文命中参与展示与间距约束；
仅读音命中时展示为整行高亮（-1,-1）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import query as Q

SEED_CAP = 20000  # 普通通道种子候选行上限：超过则截断（高频虚词查询属已知可接受行为）


@dataclass
class MatchInfo:
    line_id: int
    spans: list[tuple[int, int]] = field(default_factory=list)  # (start, end)，-1 表示整行
    hit_type: int = Q.HIT_WILDCARD
    coverage: float = 0.0   # 命中固定段数 / 固定段总数
    hit_count: int = 0
    gram: str | None = None        # 短词形快速通道：spans 为空时按 gram 回填位置
    channel: int | None = None


class InvertedIndexReader:
    """索引读取接口（infra.InvertedIndex 实现）。"""

    def postings(self, gram: str, channel: int, cap: int | None = None) -> dict[int, list[int]]:
        raise NotImplementedError

    def line_ids(self, gram: str, channel: int, cap: int | None = None) -> list[int]:
        raise NotImplementedError

    def postings_for_lines(self, gram: str, channel: int,
                           line_ids: list[int]) -> dict[int, list[int]]:
        raise NotImplementedError

    def gram_counts(self, grams: list[str], channel: int) -> dict[str, int]:
        raise NotImplementedError

    def channel_empty(self, channel: int) -> bool:
        raise NotImplementedError


class Matcher:
    def __init__(self, index: InvertedIndexReader):
        self.index = index

    def match(self, plan: Q.QueryPlan) -> list[MatchInfo]:
        # 非标记 token 先处理（命中集小、解码便宜）；形态标记 token（如 ⟨N⟩）
        # 命中行数可达数十万且全量解码昂贵，放到最后用候选集过滤解码，
        # 避免 [N]とともに 类查询动辄数秒
        n = len(plan.tokens)
        order = sorted(range(n),
                       key=lambda i: 1 if plan.tokens[i].forms[0].channel == Q.CHANNEL_TAG else 0)
        token_hits: list[dict | None] = [None] * n
        candidates: set[int] | None = None
        for i in order:
            restrict = (candidates if plan.tokens[i].forms[0].channel == Q.CHANNEL_TAG
                        and candidates is not None else None)
            th = self._match_token(plan.tokens[i], restrict)
            token_hits[i] = th
            candidates = set(th.keys()) if candidates is None else (candidates & set(th.keys()))
            if not candidates:
                return []
        results: list[MatchInfo] = []
        total_tokens = len(plan.tokens)
        for lid in candidates:
            per = [token_hits[i][lid] for i in range(total_tokens)]
            best_type = min(t[0] for t in per)
            if total_tokens > 1:
                # 多 token 查询要求全部 token 都在原文通道命中：
                # 仅读音通道命中的 token 无法参与间距验证（坐标空间不同），
                # 直接跳过该行（此前会整体放弃间距约束，导致 そういえばいい
                # 这类仅读音命中「いい」的行被误收）
                if any(not (t[1] or t[3]) for t in per):
                    continue
                spans_lists = [self._ensure_spans(t, lid) for t in per]
                gaps2 = list(plan.gaps)
                chain = self._check_gaps(spans_lists, gaps2)
                if chain is None:
                    continue
                # 只展示实际参与匹配的那组区间（而非该行全部命中）
                spans = list(chain)
                hit_count = sum(len(c) for c in chain)
            else:
                spans = per[0][1]
                # 单 token 不回填位置（短词形的区间由 fill_spans 分页后按需处理）
                hit_count = (len(spans) or len(per[0][2]) or 1)
            # 展示区间：原文命中优先；仅读音命中则整行高亮
            display = self._merge(spans) if spans else [(-1, -1)]
            m = MatchInfo(
                line_id=lid,
                spans=display,
                hit_type=best_type,
                coverage=1.0,  # 通过 gap 检查即全部固定段命中
                hit_count=hit_count,
            )
            # 单 token 且命中为短词形时保留 gram 信息，供分页后回填高亮区间。
            # 只要原文通道有短词形命中（per[0][3] 非空）即可回填，不要求读音命中为空：
            # 同 surface 的读音形（如 整備→せいび）同命中时，原文位置才是正确高亮坐标
            # （读音通道 token 无 gram，其坐标空间与原文不一致，保持整行高亮）
            if total_tokens == 1 and per[0][1] == [] and per[0][3]:
                m.spans = []
                m.gram = per[0][3]
                m.channel = per[0][4]
            results.append(m)
        return results

    def fill_spans(self, m: MatchInfo) -> None:
        """回填短词形命中的高亮区间（仅对分页后的少量条目调用）。"""
        if not m.gram or m.spans:
            return
        pos = self.index.postings_for_lines(m.gram, m.channel, [m.line_id]).get(m.line_id)
        if pos:
            m.spans = [(p, p + len(m.gram)) for p in pos]

    # ---------- 内部 ----------

    def _match_token(self, token: Q.QueryToken,
                     restrict: set[int] | None = None):
        """合并该 token 下所有词形的命中。

        返回 {line_id: (hit_type, raw_spans, reading_spans, gram, channel)}：
        - raw_spans：原文空间命中区间（展示与间距约束用）；
        - reading_spans：读音空间命中区间（仅计数，不参与展示与间距）；
        - 短词形（≤2 字，非读音通道）命中时 raw_spans 为空，gram/channel 用于按需回填。
        restrict：仅返回这些行号的命中（形态标记 token 用候选集过滤解码，
        避免全量解码 ⟨N⟩ 等数十万行的 postings）。
        """
        best: dict[int, tuple[int, list, list, str | None, int | None]] = {}
        for form in token.forms:
            if form.channel == Q.CHANNEL_TAG and restrict is not None:
                hits = self.index.postings_for_lines(form.text, form.channel,
                                                     list(restrict))
            else:
                hits = self._match_form(form)
            reading = form.channel == Q.CHANNEL_READING
            fast = len(form.text) <= 2
            for lid, spans in hits.items():
                cur = best.get(lid)
                if cur is None or form.hit_type < cur[0]:
                    raw = [] if reading else list(spans)
                    rd = list(spans) if reading else []
                    gram = form.text if fast and not reading else None
                    ch = form.channel if fast and not reading else None
                    best[lid] = (form.hit_type, raw, rd, gram, ch)
                elif form.hit_type == cur[0]:
                    if reading:
                        cur[2].extend(spans)
                    else:
                        cur[1].extend(spans)
        return best

    def _match_form(self, form: Q.QueryForm) -> dict[int, list[tuple[int, int]]]:
        text, channel = form.text, form.channel
        if self.index.channel_empty(channel):
            return {}
        if channel == Q.CHANNEL_TAG:
            # 形态标记：postings 直接返回词的 (start,end) 区间。
            # 注意：不设 SEED_CAP——高频标记（如 ⟨用て⟩、⟨N⟩）行数远超 2 万，
            # 截断会按行号丢结果（此前 [用て]たまらない 漏行的根因）。
            return self.index.postings(text, channel)
        if len(text) <= 2:
            # 短词形快速通道：单 gram 无需位置验证，只取行号（不解码 BLOB）
            return {lid: [] for lid in self.index.line_ids(text, channel, cap=SEED_CAP)}
        grams = [text[i:i + 2] for i in range(len(text) - 1)]
        counts = self.index.gram_counts(grams, channel)
        # 选最稀有 gram 作种子（候选集最小）
        seed_idx = min(range(len(grams)), key=lambda i: counts.get(grams[i], 10 ** 9))
        seed = self.index.postings(grams[seed_idx], channel, cap=SEED_CAP)
        if not seed:
            return {}
        candidates = {lid: list(pos) for lid, pos in seed.items()}
        for gi, g in enumerate(grams):
            if gi == seed_idx:
                continue
            rel = gi - seed_idx  # 该 gram 相对种子 gram 的位置差
            rows = self.index.postings_for_lines(g, channel, list(candidates.keys()))
            keep: dict[int, list[int]] = {}
            for lid, starts in candidates.items():
                rp = rows.get(lid)
                if rp is None:
                    continue
                rset = set(rp)
                valid = [p for p in starts if p + rel in rset]
                if valid:
                    keep[lid] = valid
            candidates = keep
            if not candidates:
                break
        return {lid: [(p - seed_idx, p - seed_idx + len(text)) for p in starts]
                for lid, starts in candidates.items()}

    def _ensure_spans(self, t: tuple, lid: int) -> list[tuple[int, int]]:
        """多 token 场景下为短词形 token 回填位置（候选行少量，按需查询）。"""
        raw, gram, channel = t[1], t[3], t[4]
        if raw or not gram or channel is None:
            return raw
        pos = self.index.postings_for_lines(gram, channel, [lid]).get(lid, [])
        return [(p, p + len(gram)) for p in pos]

    @staticmethod
    def _check_gaps(spans_lists: list[list[tuple[int, int]]],
                    gaps: list[int]) -> list[tuple[int, int]] | None:
        """检查是否存在一组命中满足段间间距约束（gap=-1 不限，0 相邻）。

        返回实际参与匹配的区间链（每个 token 一个区间），无解返回 None。
        """

        def dfs(i: int, prev_end: int, acc: list) -> list | None:
            if i == len(spans_lists):
                return acc
            gap = gaps[i - 1]
            for s, e in spans_lists[i]:
                if s < prev_end:
                    continue
                if gap >= 0 and s - prev_end > gap:
                    continue
                r = dfs(i + 1, e, acc + [(s, e)])
                if r is not None:
                    return r
            return None

        for s, e in spans_lists[0]:
            r = dfs(1, e, [(s, e)])
            if r is not None:
                return r
        return None

    @staticmethod
    def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
        spans = sorted(set(spans))
        merged: list[tuple[int, int]] = []
        for s, e in spans:
            if s < 0:
                return [(-1, -1)]
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        return merged
