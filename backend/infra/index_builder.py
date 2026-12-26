"""索引构建（对应设计 6.3 index_builder.py 与 10.2/7.2）。

每行生成三个检索通道：
- 通道1：规范化原文（1/2-gram + 位置）；
- 通道2：全假名读音（分析器可用时）；
- 通道3：形态标记（分析器可用时）——每个活用词按其形态打标 [Vて][Vた][Vない]
  [Vます][Vば][V基本][A1]，存储词的 (start,end) 区间，供形态类通配符精确匹配。

构建提速：批量解析（多行拼接一次调用分析器）；增量构建（only_after）只处理新行。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain import query as Q  # noqa: E402
from domain.normalizer import TextNormalizer  # noqa: E402
from infra.analysis import FugashiAnalyzer  # noqa: E402
from infra.index import (CHANNEL_SPEAKER, META_SPEAKER_LIST,  # noqa: E402
                         InvertedIndex, pack_positions, pack_spans)
from infra.story_db import StoryDatabase  # noqa: E402

BATCH = 2000          # postings 批量写大小
CHUNK = 1000          # 批量解析的行数
META_INDEXED_MAX_LINE_ID = "indexed_max_line_id"
META_SPEAKER_INDEXED_MAX_LINE_ID = "speaker_indexed_max_line_id"

TAG_V_TE, TAG_V_TA, TAG_V_NAI, TAG_V_NAI_FORM, TAG_V_MASU, TAG_V_BA, TAG_V_BASE = (
    "⟨Vて⟩", "⟨Vた⟩", "⟨Vない⟩", "⟨Vない形⟩", "⟨Vます⟩", "⟨Vば⟩", "⟨V基本⟩")
TAG_V_TARI = "⟨Vたり⟩"   # 动词たり形（行っ+たり，〜たり〜たりする 用）
TAG_V_IMP, TAG_V_VOL, TAG_V_POT, TAG_V_PAS, TAG_V_CAU, TAG_V_TARA = (
    "⟨V命令⟩", "⟨V意向⟩", "⟨V可能⟩", "⟨V受身⟩", "⟨V使役⟩", "⟨Vたら⟩")
TAG_A1, TAG_A1_KU, TAG_A1_TA, TAG_A1_NAI, TAG_A_TE, TAG_A2, TAG_N = (
    "⟨A1⟩", "⟨A1く⟩", "⟨A1た⟩", "⟨A1ない⟩", "⟨Aて⟩", "⟨A2⟩", "⟨N⟩")
TAG_A1_STEM = "⟨A1語幹⟩"
TAG_A2_TA = "⟨A2た⟩"     # な形容词た形（静かだった）
TAG_A2_NAI = "⟨A2ない⟩"  # な形容词ない形（静かじゃない / 静かで(は)ない）
TAG_V_MASU_FORM = "⟨Vます形⟩"
TAG_V_CAU_PAS = "⟨V使役受身⟩"  # 动词使役受身形（行かせられる＝未然形+せる+られる）
TAG_V_RENTAI = "⟨V連体⟩"  # 动词连体形（连接名词：行く人）
TAG_A_RENTAI = "⟨A連体⟩"  # 形容词连体形（い：高い山 / な：静かな場所）
TAG_A_TARA = "⟨Aたら⟩"     # 形容词たら形（い：高かったら / な：静かだったら）
TAG_A_BA = "⟨Aば⟩"         # 形容词ば形（い：高ければ / な：静かなら(ば)）
TAG_A = "⟨A⟩"  # 形容词统一标记：い形容词基本形 + な形容词词干
TAG_A2_NI = "⟨A2に⟩"  # な形容词连用形（静かに）
# 用言合并标记：同时匹配动词与形容词（A1/A2）
TAG_U_TE, TAG_U_RENTAI, TAG_U_TA = ("⟨用て⟩", "⟨用連体⟩", "⟨用た⟩")

_NAI_AUX = ("ない", "ぬ", "ん")
_VOL_AUX = ("う", "よう")
_POT_PAS_AUX = ("れる", "られる")
_CAU_AUX = ("せる", "させる")
# 句末标点与收尾括号（句末零宽位置 = 其后全为这些字符或文本结尾）
_SENT_CLOSERS = set("。．.!！?？…〜～♪♥☆★」』】）)〕〉》\"]}>")
# 真正的句终标点（句子边界判定：闭合串需含其中之一，或延续到行尾）
_SENT_TERMINALS = set("。．.!！?？…")
# unidic-lite 的 pos1 为粗粒度「名詞」（无细分）；保留细分值以兼容其他词典
_NOUN_POS = ("名詞", "普通名詞", "固有名詞", "数詞", "代名詞")


def _form_tags(morphos: list) -> list[tuple[str, int, int]]:
    """按形态给词打标（近似规则，覆盖常见形式）。

    标记集：Vて Vた Vない Vます Vば V基本 V命令 V意向 V可能 V受身 V使役
           A1 A1く A1た A1ない A2 N
    """
    tags: list[tuple[str, int, int]] = []
    n = len(morphos)
    for i, m in enumerate(morphos):
        nxt = morphos[i + 1] if i + 1 < n else None
        nxt2 = morphos[i + 2] if i + 2 < n else None
        aux = nxt.lemma if nxt and nxt.pos.startswith("助動詞") else None
        cf = m.conj_form or ""
        t = m.conj_type
        # 通用て形：任何连用形（含助动词 たく/なく 等）+ て/で → 用て
        if "連用形" in cf and nxt is not None and nxt.surface in ("て", "で"):
            tags.append((TAG_U_TE, m.start, nxt.end))
        # 名词 / 形容动词（形状詞）
        if not t or t == "*":
            if m.pos in _NOUN_POS:
                tags.append((TAG_N, m.start, m.end))
                # 名词 + 助动词だ的连用形に（元気に）→ A2に（格助词に不命中）
                if nxt is not None and nxt.pos.startswith("助動") \
                        and nxt.lemma == "だ" and nxt.surface == "に":
                    tags.append((TAG_A2_NI, m.start, nxt.end))
                # コピュラで（名词 + で，unidic-lite 标为助词）→ 用て
                if nxt is not None and nxt.pos.startswith("助詞") \
                        and nxt.surface == "で":
                    tags.append((TAG_U_TE, m.start, nxt.end))
            elif m.pos == "形状詞":
                is_da = nxt is not None and nxt.pos.startswith("助動詞") and nxt.lemma == "だ"
                if nxt is not None and nxt.surface == "で" and (
                        is_da or nxt.pos.startswith("助詞")):   # な形容词て形（静かで）
                    tags.append((TAG_A_TE, m.start, nxt.end))
                    tags.append((TAG_U_TE, m.start, nxt.end))
                elif is_da and nxt.surface == "なら":   # な形容词ば形（静かなら(ば)）
                    end = nxt2.end if nxt2 is not None and nxt2.surface == "ば" else nxt.end
                    tags.append((TAG_A_BA, m.start, end))
                elif nxt is not None and nxt.surface == "だっ" \
                        and nxt2 is not None and nxt2.surface == "たら":
                    # な形容词たら形（静かだったら）
                    tags.append((TAG_A_TARA, m.start, nxt2.end))
                elif is_da and nxt.surface == "に":    # な形容词连用形（静かに）
                    tags.append((TAG_A2_NI, m.start, nxt.end))
                elif is_da and nxt.surface == "な":    # な形容词连体形（静かな）
                    tags.append((TAG_A_RENTAI, m.start, nxt.end))
                    tags.append((TAG_U_RENTAI, m.start, nxt.end))
                elif is_da and nxt.surface == "だっ" and nxt2 is not None \
                        and nxt2.lemma in ("た", "だ"):   # な形容词た形（静かだった）
                    tags.append((TAG_A2_TA, m.start, nxt2.end))
                    tags.append((TAG_U_TA, m.start, nxt2.end))
                elif is_da and nxt.surface in ("じゃ", "で"):
                    # な形容词ない形（静かじゃない / 静かで(は)ない）
                    end_tok = nxt2
                    if end_tok is not None and end_tok.surface == "は":
                        end_tok = morphos[i + 3] if i + 3 < n else None
                    if end_tok is not None and end_tok.surface == "ない":
                        tags.append((TAG_A2_NAI, m.start, end_tok.end))
                else:
                    tags.append((TAG_A2, m.start, m.end))
                    tags.append((TAG_A, m.start, m.end))   # 统一形容词标记
            continue
        # い形容词
        if t.startswith(("形容詞", "形容词")):
            if "語幹" in cf:              # 形容词词干（楽し+そうだ 等様态用法）
                tags.append((TAG_A1_STEM, m.start, m.end))
            elif "仮定形" in cf:
                # い形容词ば形（高けれ+ば → 高ければ；なけれ+ば → なければ）
                end = nxt.end if nxt is not None and nxt.surface == "ば" else m.end
                tags.append((TAG_A_BA, m.start, end))
            elif "連体形" in cf:
                tags.append((TAG_A1, m.start, m.end))
                tags.append((TAG_A_RENTAI, m.start, m.end))  # い形容词连体形（高い山）
                tags.append((TAG_U_RENTAI, m.start, m.end))
                tags.append((TAG_A, m.start, m.end))        # 统一形容词标记
            elif "終止形" in cf or m.surface == m.lemma:
                tags.append((TAG_A1, m.start, m.end))
                tags.append((TAG_A, m.start, m.end))        # 统一形容词标记
            elif "連用形" in cf:
                if nxt is not None and nxt.surface in ("て", "で"):
                    # い形容词て形（欲しく＋て）→ [Aて] 与 [用て]
                    tags.append((TAG_A_TE, m.start, nxt.end))
                    tags.append((TAG_U_TE, m.start, nxt.end))
                elif nxt is not None and nxt.surface == "ない" and (
                        nxt.pos.startswith(("形容", "助動"))):
                    # い形容词ない形（高く＋ない，ない 可能标为形容词無い或助动词）→ [A1ない] 整段
                    tags.append((TAG_A1_NAI, m.start, nxt.end))
                elif m.surface.endswith("く"):
                    tags.append((TAG_A1_KU, m.start, m.end))
                elif m.surface.endswith("かっ"):
                    tags.append((TAG_A1_TA, m.start, m.end))
                    if aux == "たら":
                        tags.append((TAG_A_TARA, m.start, nxt.end))
                    end = nxt.end if nxt is not None and aux in ("た", "だ") else m.end
                    tags.append((TAG_U_TA, m.start, end))
            elif "未然形" in cf:
                tags.append((TAG_A1_NAI, m.start, m.end))
            continue
        # 动词（按词性判定；助动词 たら/なら/た/だ 等不算——其仮定形不标 Vば）
        if not m.pos.startswith(("動詞", "动词")):
            continue
        if "意志推量形" in cf:
            tags.append((TAG_V_VOL, m.start, m.end))
        elif "終止形" in cf or m.surface == m.lemma:
            tags.append((TAG_V_BASE, m.start, m.end))
        elif "未然形" in cf:
            if aux in _NAI_AUX:
                # 未然形 + ない/ぬ/ん → 整段标 [Vない形]；词干同时标 [Vない]（未然形）
                tags.append((TAG_V_NAI, m.start, m.end))
                tags.append((TAG_V_NAI_FORM, m.start, nxt.end))
            elif aux in _VOL_AUX:
                tags.append((TAG_V_VOL, m.start, nxt.end))
            elif aux in _POT_PAS_AUX:
                tags.append((TAG_V_POT, m.start, nxt.end))
                tags.append((TAG_V_PAS, m.start, nxt.end))
            elif aux in _CAU_AUX:
                tags.append((TAG_V_CAU, m.start, nxt.end))
                # 使役受身：未然形 + せる/させる（未然形）+ られる/れる（未然形）
                # 如 行かせられる = 行か + せ + られ + る；整段标记含后续 る
                if nxt2 is not None and nxt2.pos.startswith("助動") \
                        and nxt2.lemma in ("られる", "れる") and nxt2.surface != nxt2.lemma:
                    end = nxt2.end
                    # 后续 る（終止形/基本形）纳入标记区间
                    nxt3 = morphos[i + 3] if i + 3 < n else None
                    if nxt3 is not None and nxt3.surface == "る":
                        end = nxt3.end
                    tags.append((TAG_V_CAU_PAS, m.start, end))
            else:
                tags.append((TAG_V_NAI, m.start, m.end))   # 裸未然形（ず/ぬ/ん/よう 前）
        elif "仮定形" in cf:
            end = nxt.end if nxt is not None and nxt.surface == "ば" else m.end
            tags.append((TAG_V_BA, m.start, end))   # 动词ば形（すれ+ば → すれば）
        elif "命令形" in cf:
            tags.append((TAG_V_IMP, m.start, m.end))
        elif "連用形" in cf:
            if aux in ("た", "だ") and nxt.surface in ("たら", "だら"):
                # 动词たら形（行ったら）：独立通配符 [Vたら]
                tags.append((TAG_V_TARA, m.start, nxt.end))
            elif aux in ("た", "だ") and nxt.surface in ("た", "だ"):
                # 仅 た/だ 本体；たら/だら 是助动词仮定形，不属于た形区间
                tags.append((TAG_V_TA, m.start, nxt.end))
                tags.append((TAG_U_TA, m.start, nxt.end))
            elif aux in ("て", "で"):
                tags.append((TAG_V_TE, m.start, nxt.end))
                tags.append((TAG_U_TE, m.start, nxt.end))
            elif nxt is not None and nxt.surface == "たり" and nxt.pos == "助詞":
                tags.append((TAG_V_TARI, m.start, nxt.end))
            elif aux == "ます":
                tags.append((TAG_V_MASU, m.start, nxt.end))
                tags.append((TAG_V_MASU_FORM, m.start, nxt.end))  # 严格ます形（行きます）
            elif (nxt is not None and nxt.surface in ("て", "で") and "音便" in cf) \
                    or m.surface.endswith(("て", "で")):
                # て形：促音便/イ音便 + て/で（行っ て → 行って），或て/で结尾的连用形（捨て）。
                # 撥音便（むくん 等）后不接 て/で，不得标记为て形（修复「おや、
                # えむくんまで…」被 [Vて] 命中：むくん 的連用形-撥音便含「音便」子串）
                end = m.end
                if nxt is not None and nxt.surface in ("て", "で"):
                    end = nxt.end
                tags.append((TAG_V_TE, m.start, end))
                tags.append((TAG_U_TE, m.start, end))
            else:
                tags.append((TAG_V_MASU, m.start, m.end))
        elif "連体形" in cf:
            tags.append((TAG_V_RENTAI, m.start, m.end))  # 动词连体形（行く人）
            tags.append((TAG_U_RENTAI, m.start, m.end))
            if m.surface.endswith(("た", "だ")):
                tags.append((TAG_V_TA, m.start, m.end))
                tags.append((TAG_U_TA, m.start, m.end))
            else:
                tags.append((TAG_V_BASE, m.start, m.end))
    return tags


class IndexBuilder:
    def __init__(self, analyzer: FugashiAnalyzer | None = None):
        self.analyzer = analyzer  # None = 不构建通道2/3（查询读音归一化与形态通配符降级）

    def build(self, db: StoryDatabase, index: InvertedIndex, progress_cb=None,
              only_after: int = 0) -> int:
        """构建（或增量追加）索引。only_after>0 时仅处理 line_id > only_after 的行。"""
        total = db.count_lines(exclude_markers=True)
        # 构建期提速：关闭同步与日志（一次性批量写入，不要求崩溃安全）
        index._con().execute("PRAGMA synchronous=OFF")
        index._con().execute("PRAGMA journal_mode=OFF")

        incremental = only_after > 0
        if not incremental and index.has_rows():
            index.clear_all()  # 全量重建：清空旧 postings 与统计

        batch: list[tuple] = []
        counts: dict[tuple[str, int], int] = {}
        done = 0
        max_id = only_after
        chunk: list = []
        for rec in db.iter_lines(exclude_markers=True, after_id=only_after):
            chunk.append(rec)
            if len(chunk) >= CHUNK:
                done, max_id = self._process(chunk, index, batch, counts,
                                             done, max_id, progress_cb, total)
                chunk = []
        if chunk:
            done, max_id = self._process(chunk, index, batch, counts,
                                         done, max_id, progress_cb, total)
        if batch:
            index.insert_rows(batch)
            batch.clear()
        if counts:
            if incremental:
                index.upsert_gram_counts(counts)
            else:
                index.replace_gram_counts(counts)
        index.set_meta(META_INDEXED_MAX_LINE_ID, str(max_id))
        index.set_meta("analyzer_available",
                       "1" if self.analyzer is not None and self.analyzer.available
                       else "0")
        index.commit()
        if progress_cb:
            progress_cb(done, total)
        return done

    def build_speakers(self, db: StoryDatabase, index: InvertedIndex,
                       progress_cb=None, only_after: int = 0) -> int:
        """构建通道4（说话人索引）：说话人 → 台词行 id（角色筛选加速）。

        独立于通道1-3构建：不触发全量重建，仅重写通道4；
        only_after>0 时只增量处理新行。
        """
        total = db.count_lines(exclude_markers=True)
        if only_after == 0:
            index._con().execute(
                f"DELETE FROM postings WHERE channel={CHANNEL_SPEAKER}")
            index._con().execute(
                f"DELETE FROM gram_stats WHERE channel={CHANNEL_SPEAKER}")
        batch: list[tuple] = []
        counts: dict[tuple[str, int], int] = {}
        done = 0
        max_id = only_after
        for rec in db.iter_lines(exclude_markers=True, after_id=only_after):
            sp = rec.speaker or ""
            batch.append((sp, CHANNEL_SPEAKER, rec.id, b""))
            counts[(sp, CHANNEL_SPEAKER)] = counts.get((sp, CHANNEL_SPEAKER), 0) + 1
            done += 1
            max_id = max(max_id, rec.id)
            if len(batch) >= BATCH:
                index.insert_rows(batch)
                batch.clear()
                if progress_cb:
                    progress_cb(done, total)
        if batch:
            index.insert_rows(batch)
        if counts:
            index.upsert_gram_counts(counts)
            # 去重说话人列表写入 meta（查询侧免全表 DISTINCT 扫描）
            import json
            new_keys = {k[0] for k in counts}
            if only_after == 0:
                keys = sorted(new_keys)
            else:
                old = json.loads(index.get_meta(META_SPEAKER_LIST) or "[]")
                keys = sorted(set(old) | new_keys)
            index.set_meta(META_SPEAKER_LIST, json.dumps(keys))
        index.set_meta(META_SPEAKER_INDEXED_MAX_LINE_ID, str(max_id))
        index.commit()
        if progress_cb:
            progress_cb(done, total)
        return done

    def build_readings(self, db: StoryDatabase, index: InvertedIndex,
                       progress_cb=None) -> int:
        """仅重建通道2（读音）：人名读音硬编码修正后无需重做其他通道。"""
        index._con().execute(f"DELETE FROM postings WHERE channel={Q.CHANNEL_READING}")
        index._con().execute(f"DELETE FROM gram_stats WHERE channel={Q.CHANNEL_READING}")
        total = db.count_lines(exclude_markers=True)
        batch: list[tuple] = []
        counts: dict[tuple[str, int], int] = {}
        done = 0
        chunk: list = []
        for rec in db.iter_lines(exclude_markers=True):
            chunk.append(rec)
            if len(chunk) >= CHUNK:
                done, _ = self._process(chunk, index, batch, counts, done, 0,
                                        progress_cb, total, readings_only=True)
                chunk = []
        if chunk:
            done, _ = self._process(chunk, index, batch, counts, done, 0,
                                    progress_cb, total, readings_only=True)
        if batch:
            index.insert_rows(batch)
        if counts:
            index.upsert_gram_counts(counts)   # 仅累加通道2
        index.commit()
        if progress_cb:
            progress_cb(done, total)
        return done

    def build_tags(self, db: StoryDatabase, index: InvertedIndex,
                   progress_cb=None) -> int:
        """仅重建通道3（形态标记）：新增标记时无需重做通道1/2 的 n-gram。

        清空通道3 的 postings 与 gram_stats 后按当前标记逻辑全量重建；
        通道1/2 及说话人通道（4）不受影响。
        """
        index._con().execute(f"DELETE FROM postings WHERE channel={Q.CHANNEL_TAG}")
        index._con().execute(f"DELETE FROM gram_stats WHERE channel={Q.CHANNEL_TAG}")
        total = db.count_lines(exclude_markers=True)
        batch: list[tuple] = []
        counts: dict[tuple[str, int], int] = {}
        done = 0
        max_id = 0
        chunk: list = []
        for rec in db.iter_lines(exclude_markers=True):
            chunk.append(rec)
            if len(chunk) >= CHUNK:
                done, max_id = self._process(chunk, index, batch, counts,
                                             done, max_id, progress_cb, total,
                                             tags_only=True)
                chunk = []
        if chunk:
            done, max_id = self._process(chunk, index, batch, counts,
                                         done, max_id, progress_cb, total,
                                         tags_only=True)
        if batch:
            index.insert_rows(batch)
        if counts:
            index.upsert_gram_counts(counts)   # 仅累加通道3（其余通道统计未动）
        index.commit()
        if progress_cb:
            progress_cb(done, total)
        return done

    # ---------- 内部 ----------

    def _process(self, recs: list, index: InvertedIndex, batch: list, counts: dict,
                 done: int, max_id: int, progress_cb, total: int,
                 tags_only: bool = False,
                 readings_only: bool = False) -> tuple[int, int]:
        """批量解析一个分块并产出 postings 行（tags_only：仅通道3；
        readings_only：仅通道2 读音）。"""
        morpho_batch = None
        if self.analyzer is not None and self.analyzer.available:
            morpho_batch = self.analyzer.analyze_batch([r.text_raw for r in recs])
        for rec, morphos in zip(recs, morpho_batch or [[]] * len(recs)):
            t1 = TextNormalizer.normalize(rec.text_raw)
            if len(t1) != len(rec.text_raw):
                t1 = rec.text_raw  # 位置保护：NFKC 长度变化时回退原文（设计 6.3 说明）
            # 通道 1/2：1-gram + 2-gram（tags_only 跳过；readings_only 仅通道2）
            if not tags_only:
                channels = ((Q.CHANNEL_READING,)
                            if readings_only else (1, Q.CHANNEL_READING))
                t2 = ""
                if morphos:
                    t2 = TextNormalizer.to_hiragana("".join(m.reading for m in morphos))
                for channel, text in ((1, t1), (2, t2)):
                    if channel not in channels:
                        continue
                    if not text:
                        continue
                    per_gram: dict[str, list[int]] = {}
                    for p, ch in enumerate(text):
                        per_gram.setdefault(ch, []).append(p)
                        if p + 1 < len(text):
                            per_gram.setdefault(text[p:p + 2], []).append(p)
                    for gram, positions in per_gram.items():
                        batch.append((gram, channel, rec.id, pack_positions(positions)))
                        counts[(gram, channel)] = counts.get((gram, channel), 0) + 1
            # 通道 3：形态标记（词区间；同一行多个同标记聚合为一行多区间）
            if morphos and not readings_only:
                tag_spans: dict[str, list[tuple[int, int]]] = {}
                for tag, s, e in _form_tags(morphos):
                    tag_spans.setdefault(tag, []).append((s, e))
                for tag, spans in tag_spans.items():
                    batch.append((tag, Q.CHANNEL_TAG, rec.id, pack_spans(spans)))
                    counts[(tag, Q.CHANNEL_TAG)] = counts.get((tag, Q.CHANNEL_TAG), 0) + len(spans)
            done += 1
            max_id = max(max_id, rec.id)
            if len(batch) >= BATCH:
                index.insert_rows(batch)
                batch.clear()
                if progress_cb:
                    progress_cb(done, total)
        return done, max_id
