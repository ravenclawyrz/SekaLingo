"""DataImporter 单元测试：txt 解析与 CN 对齐（设计 9.3）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from infra.importer import DataImporter  # noqa: E402
from infra.story_db import StoryDatabase  # noqa: E402

JP = """教室のセカイのミク達は、今日も楽器の練習中。

vsleo_01_01 秘密の練習

(Character: 初音ミク, 巡音ルカ)

[教室のセカイ]

ミク (Ln): うん！　今度は最後までバッチリ弾けた
(White transition)
ルカ: ミク、音が走っているわ。
"""

CN = """教室「世界」中的未来等人，今天也在练习乐器。

vsleo_01_01 秘密练习

（登场角色：初音未来、巡音流歌）

【教室「世界」】

初音未来（Ln）：嗯！这次整首曲子都弹得很好。
（白屏转场）
巡音流歌：未来，节奏有点赶哦。
"""


def _make_repo(tmp_path: Path) -> Path:
    d = tmp_path / "repo"
    (d / "story_jp" / "main" / "1 テスト").mkdir(parents=True)
    (d / "story_cn" / "main" / "1 テスト").mkdir(parents=True)
    (d / "story_jp" / "main" / "1 テスト" / "vsleo_01_01 秘密の練習.txt").write_text(
        JP, encoding="utf-8")
    (d / "story_cn" / "main" / "1 テスト" / "vsleo_01_01 秘密の練習.txt").write_text(
        CN, encoding="utf-8")
    return d


def test_import_episode(tmp_path):
    repo = _make_repo(tmp_path)
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    stats = DataImporter(repo).import_to(db)
    assert stats.stories == 1
    assert stats.lines >= 3
    rows = list(db.iter_lines(exclude_markers=False))
    dialogues = [r for r in rows if not r.is_marker]
    markers = [r for r in rows if r.is_marker]
    assert len(dialogues) == 2
    assert dialogues[0].speaker == "ミク" and dialogues[0].unit == "Ln"
    assert dialogues[1].speaker == "ルカ" and dialogues[1].unit is None
    assert any("[教室のセカイ]" in m.text_raw for m in markers)
    assert any("White transition" in m.text_raw for m in markers)
    # CN 对齐：按台词序配对
    assert dialogues[0].text_cn is not None and "弹得很好" in dialogues[0].text_cn
    assert dialogues[1].text_cn is not None and "节奏" in dialogues[1].text_cn
    # 元数据
    assert dialogues[0].story_type == "main"
    assert dialogues[0].chapter == 1
    assert dialogues[0].episode_id == "vsleo_01_01"
    db.close()


CARD_JP = """カード紹介文。

card_01 テスト

(Character: 初音ミク)

<サイドストーリー（前編）>

ミク (Ln): 前編のセリフ。

<サイドストーリー（後編）>

ミク (Ln): 後編のセリフ。
"""


def test_card_parts_joined(tmp_path):
    """卡面文件同时含前编/后编：故事级 part 汇总为「前編＋後編」，行级保留各自标记。"""
    repo = tmp_path / "repo"
    (repo / "story_jp" / "card" / "01 VS").mkdir(parents=True)
    (repo / "story_jp" / "card" / "01 VS" / "card_01 テスト.txt").write_text(
        CARD_JP, encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(repo).import_to(db)
    row = db._con().execute("SELECT part FROM stories").fetchone()
    assert row["part"] == "サイドストーリー（前編）＋サイドストーリー（後編）"
    lines = list(db.iter_lines(exclude_markers=False))
    parts = {l.part for l in lines if not l.is_marker}
    assert parts == {"サイドストーリー（前編）", "サイドストーリー（後編）"}
    db.close()


def test_form_tags_vba_excludes_tara_nara():
    """[Vば] 只标动词ば形；たら/なら 是助动词仮定形，不得标 Vば。"""
    from domain.interfaces import Morpho
    from infra.index_builder import _form_tags

    # 行けば：行け(動詞 仮定形) + ば → 整段标 Vば（0,3）
    tags = _form_tags([Morpho("行け", "行く", "イケ", "動詞", "五段-カ行",
                              "仮定形-一般", 0, 2),
                       Morpho("ば", "ば", "バ", "助詞", "*", "*", 2, 3)])
    assert ("⟨Vば⟩", 0, 3) in tags

    # 行ったら：行っ(動詞 連用形) + たら(助動詞 仮定形) → 不标 Vば，标独立的 Vたら
    tags = _form_tags([Morpho("行っ", "行く", "イッ", "動詞", "五段-カ行",
                              "連用形-促音便", 0, 2),
                       Morpho("たら", "た", "タラ", "助動詞", "助動詞-タ",
                              "仮定形-一般", 2, 4)])
    assert not any(t[0] == "⟨Vば⟩" for t in tags), tags
    assert ("⟨Vたら⟩", 0, 4) in tags, tags
    # なら（助動詞だの仮定形）也不得标 Vば
    tags = _form_tags([Morpho("なら", "だ", "ナラ", "助動詞", "助動詞-ダ",
                              "仮定形-一般", 0, 2)])
    assert not any(t[0] == "⟨Vば⟩" for t in tags), tags


JP2 = """二つ目の紹介文。

vsleo_01_02 二つ目

(Character: 初音ミク)

[教室のセカイ]

ミク (Ln): 二つ目のファイルのセリフ。
"""


def test_cn_translated_paths_lookup(tmp_path):
    """CN 目录/文件名为中文翻译 + 短编号标题行：按剧情编号定位并正确对齐。

    曾因 CN 路径对不上而整篇无翻译；JP 容错兜底把短编号标题行
    （1-1 ひとりぼっちの雨模様）误当台词导致整体错位。
    """
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "event" / "001 雨上がりの一番星 (Ln_天馬咲希)"
    cn_dir = d / "story_cn" / "event" / "001 雨过天晴的启明星 (Ln_天马咲希)"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    jp_file = jp_dir / "001-01 ひとりぼっちの雨模様.txt"
    cn_file = cn_dir / "001-01 孤独的雨.txt"   # 文件名翻译，路径对不上
    jp_file.write_text("""ひとりぼっちの雨模様。

1-1 ひとりぼっちの雨模様

(Character: 星乃一歌)

[雨のセカイ]

一歌: うん、大丈夫。
一歌: ありがとう。
""", encoding="utf-8")
    cn_file.write_text("""孤独的雨。

1-1 孤独的雨

（登场角色：星乃一歌）

【雨的世界】

一歌：嗯，没事的。
一歌：谢谢。
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert len(dialogues) == 2, "短编号标题行不得误当台词"
    assert all(r.text_cn is not None for r in dialogues), "全部台词应配到翻译"
    assert "没事" in dialogues[0].text_cn and "谢谢" in dialogues[1].text_cn
    db.close()


def test_cn_lookup_simplified_chars_and_part_lines(tmp_path):
    """卡面剧情：角色名繁简差异（桃井愛莉→桃井爱莉）+ CN 分篇标记《》不得误当台词。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "card" / "07 MMJ_桃井愛莉"
    cn_dir = d / "story_cn" / "card" / "07 MMJ_桃井爱莉"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "1060_桃井愛莉_R4 おそろいコーデ♥ (event_153).txt").write_text(
        """おそろいコーデ。

1060_桃井愛莉_R4 おそろいコーデ♥ (event_153)

(Character: 桃井愛莉, 東雲絵名)

<サイドストーリー（前編）>

[隣町のショッピングモール]

愛莉: えええ！？　なんでまた凶なのー！
絵名: あなた、新年早々ついてるじゃない！

<サイドストーリー（後編）>

愛莉: いいわよ～！
絵名: 愛莉……
""", encoding="utf-8")
    (cn_dir / "1060_桃井爱莉_R4 同款的穿搭♥ (event_153).txt").write_text(
        """同款的穿搭。

1060_桃井爱莉_R4 同款的穿搭♥ (event_153)

（登场角色：桃井爱莉、东云绘名）

《卡牌剧情（上篇）》

【隔壁街区的购物中心】

爱莉：咦咦咦咦？！怎、怎么又是凶啊————？！
绘名：你新年一开始就挺走运的嘛！

《卡牌剧情（下篇）》

爱莉：很好～！
绘名：爱莉……
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert len(dialogues) == 4, "《》分篇标记不得误当台词"
    assert all(r.text_cn is not None for r in dialogues), "繁简差异也应按数字签名找到 CN 文件"
    assert "咦咦咦咦" in dialogues[0].text_cn
    assert "爱莉……" in dialogues[3].text_cn
    db.close()


def test_cn_section_anchored_pairing(tmp_path):
    """分段锚定配对：小节内 CN 缺行只影响该小节，后续小节在标记处重新对齐。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "card" / "07 MMJ_桃井愛莉"
    cn_dir = d / "story_cn" / "card" / "07 MMJ_桃井爱莉"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "1060_桃井愛莉_R4 おそろいコーデ♥ (event_153).txt").write_text(
        """おそろいコーデ。

1060_桃井愛莉_R4 おそろいコーデ♥ (event_153)

(Character: 桃井愛莉, 東雲絵名)

<サイドストーリー（前編）>

[隣町のショッピングモール]

愛莉: えええ！？　なんでまた凶なのー！
絵名: あなた、新年早々ついてるじゃない！
(Black transition)

<サイドストーリー（後編）>

愛莉: いいわよ～！
絵名: 愛莉……
""", encoding="utf-8")
    # CN：前編缺一行（絵名），后编完整 → 前編尾部行不配对，后编仍正确对齐
    (cn_dir / "1060_桃井爱莉_R4 同款的穿搭♥ (event_153).txt").write_text(
        """同款的穿搭。

1060_桃井爱莉_R4 同款的穿搭♥ (event_153)

（登场角色：桃井爱莉、东云绘名）

《卡牌剧情（上篇）》

【隔壁街区的购物中心】

爱莉：咦咦咦咦？！怎、怎么又是凶啊————？！
（黑屏转场）

《卡牌剧情（下篇）》

爱莉：很好～！
绘名：爱莉……
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert len(dialogues) == 4
    assert dialogues[0].text_cn == "咦咦咦咦？！怎、怎么又是凶啊————？！"
    assert dialogues[1].text_cn is None, "前編缺行：该小节尾部行应留空而非错位"
    assert dialogues[2].text_cn == "很好～！", "后编应在标记处重新对齐"
    assert dialogues[3].text_cn == "爱莉……"
    db.close()


def test_area_header_internal_id_offset(tmp_path):
    """区域对话小节头内部 id 在中日文件中可能偏移（1359 vs 1358）：
    序列号与内部 id 都不可靠，只有小节名两侧一致，须按小节名配对。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "area"
    cn_dir = d / "story_cn" / "area"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "talk_aprilfool2022.txt").write_text("""エイプリルフール。

1 1359:areatalk_aprilfool2022_001

[宮益坂女子学園]

(Character: 星乃一歌, 天馬咲希)

咲希: わー！　久しぶりのフェニランだー！
一歌: あ、咲希！　勝手に行ったら迷子になっちゃうよ！

2 1360:areatalk_aprilfool2022_002

[宮益坂女子学園]

(Character: 星乃一歌, 東雲絵名)

絵名: ほんと……。愛莉ってば、めちゃくちゃスパルタなんだから……
一歌: そうですね。
""", encoding="utf-8")
    (cn_dir / "talk_aprilfool2022.txt").write_text("""愚人节。

1 1358:areatalk_aprilfool2022_001

【宫益坂女子学园】

（登场角色：星乃一歌、天马咲希）

咲希：哇——！好久没参加凤凰乐园巡游了——！
一歌：啊，咲希！一个人乱跑会迷路的！

2 1359:areatalk_aprilfool2022_002

【宫益坂女子学园】

（登场角色：星乃一歌、东云绘名）

绘名：真是的……爱莉也太严格了吧……
一歌：是呀。
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert len(dialogues) == 4
    assert all(r.text_cn for r in dialogues), "内部 id 偏移不应影响配对"
    assert "凤凰乐园" in dialogues[0].text_cn
    assert "爱莉也太严格" in dialogues[2].text_cn
    db.close()


def test_special_codename_matching(tmp_path):
    """special 按第 1 行代码名配对：编号不可靠（CN 编号自成一系），
    无代码名匹配时不得回落编号错配（JP 愚人节2022 不应配 CN 愚人节2023）。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "special"
    cn_dir = d / "story_cn" / "special"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    # JP：sp010 = 愚人节2022；sp022 = 愚人节2023
    (jp_dir / "sp010 エイプリルフール2022導入ムービー.txt").write_text(
        """sp10 エイプリルフール2022導入ムービー (aprilfool_2022_01)

(Character: 初音ミク)

[セカイの狭間]

ミク: 2022年のエイプリルフールだよ。
""", encoding="utf-8")
    (jp_dir / "sp022 エイプリルフール2023導入ムービー.txt").write_text(
        """sp22 エイプリルフール2023導入ムービー (aprilfool_2023_01)

(Character: 初音ミク)

[セカイの狭間]

ミク: 2023年のエイプリルフールだよ。
""", encoding="utf-8")
    # CN：sp010 = 愚人节2023（编号错位！）；sp022 = 愚人节2022 内容
    (cn_dir / "sp010 愚人节2023前导动画.txt").write_text(
        """sp10 愚人节2023前导动画 (aprilfool_2023_01)

（登场角色：初音未来）

【「世界」的狭缝】

未来：2023年的愚人节哦。
""", encoding="utf-8")
    (cn_dir / "sp022 愚人节2022前导动画.txt").write_text(
        """sp22 愚人节2022前导动画 (aprilfool_2022_01)

（登场角色：初音未来）

【「世界」的狭缝】

未来：2022年的愚人节哦。
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    rows = {r.episode_id: r for r in db.iter_lines(exclude_markers=False)
            if not r.is_marker}
    # JP sp010（aprilfool_2022_01）→ CN sp022 的译文（代码名配对），而非 CN sp010（2023）
    assert "2022" in rows["sp010"].text_cn, rows["sp010"].text_cn
    assert "2023" in rows["sp022"].text_cn
    db.close()


def test_virtual_live_codename_matching(tmp_path):
    """虚拟演唱会严格按小节头代码名配对：CN 标题年份滞后（圣诞2025=日服2024）、
    文件编号可不同；缺失小节整节留空，不影响其他小节。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "virtual_live"
    cn_dir = d / "story_cn" / "virtual_live"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "343 クリスマス2024ライブ.txt").write_text(
        """343 クリスマス2024ライブ

1 [mc_timeline] mc_2024christmas_1

(Enter: 初音ミク)

ミク: メリークリスマス！

2 [mc_timeline] mc_2024christmas_2

(Enter: 初音ミク)

ミク: それじゃあまたね！
""", encoding="utf-8")
    # CN：编号不同（999）、标题年份滞后；缺最后一节 mc_2024christmas_2
    (cn_dir / "999 圣诞节2025演唱会.txt").write_text(
        """999 圣诞节2025演唱会

1 [mc_timeline] mc_2024christmas_1

（登场：初音未来）

未来：圣诞快乐！
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert len(dialogues) == 2
    assert dialogues[0].text_cn == "圣诞快乐！", "按代码名配对（编号与标题不可靠）"
    assert dialogues[1].text_cn is None, "CN 缺最后一节：该节留空，不影响其他小节"
    db.close()


def test_section_repeat_reuse(tmp_path):
    """国服字幕合并齐声行：JP 小节内重复原文复用首个译文，不消耗 CN 行，
    后续行不错位（372 演唱会齐声行案例）。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "virtual_live"
    cn_dir = d / "story_cn" / "virtual_live"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "372 Choices for the future アフターライブ (event_164).txt").write_text(
        """372 Choices for the future アフターライブ (event_164)

1 [mc_timeline] mc_test_1

(Enter: えむ)

えむ: うん！　あたしもやってみたい！
寧々: 『オレもだ！』 『わたしも！』 『いいね』
司: 『オレもだ！』 『わたしも！』 『いいね』
類: 『オレもだ！』 『わたしも！』 『いいね』
えむ: ——『オールセーブチャレンジ』！
""", encoding="utf-8")
    # CN 把三句齐声合并成一句
    (cn_dir / "372 Choices for the future 后日谈·演唱会 (event_164).txt").write_text(
        """372 Choices for the future 后日谈·演唱会 (event_164)

1 [mc_timeline] mc_test_1

（登场：笑梦）

笑梦：我也想试试！
司：我也是 我也是 好主意
笑梦：“全垒打挑战”
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    importer = DataImporter(d)
    importer.import_to(db)
    importer.reuse_translations(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert dialogues[0].text_cn == "我也想试试！"
    # 国服只留司的齐声行：说话人对齐后，寧々/類的齐声由同文回填补上
    assert dialogues[1].text_cn == "我也是 我也是 好主意"
    assert dialogues[2].text_cn == "我也是 我也是 好主意"
    assert dialogues[3].text_cn == "我也是 我也是 好主意"
    assert dialogues[4].text_cn == "“全垒打挑战”", "对齐后歌名报幕应正确配对"
    # 小节行数不等（JP 5 行 vs CN 3 行）→ 全部译文标记为推断（可能有误）
    assert all(r.cn_inferred for r in dialogues), "行数不等的小节译文应标记推测"
    db.close()


def test_vl_dp_alignment_scattered(tmp_path):
    """DNA 式 DP 对齐：小节内多点散布差异（CN 漏一行 + 多一行重复）仍全局最优。"""
    d = tmp_path / "repo"
    jp_dir = d / "story_jp" / "virtual_live"
    cn_dir = d / "story_cn" / "virtual_live"
    jp_dir.mkdir(parents=True)
    cn_dir.mkdir(parents=True)
    (jp_dir / "999 DP测试ライブ.txt").write_text(
        """999 DPテストライブ

1 [mc_timeline] mc_dp_test_1

(Enter: ミク)

ミク: あいう
リン: かきく
レン: さしす
ミク: たちつ
ルカ: なにぬ
""", encoding="utf-8")
    (cn_dir / "999 DP测试演唱会.txt").write_text(
        """999 DP测试演唱会

1 [mc_timeline] mc_dp_test_1

（登场：未来）

未来：阿伊呜
连：卡其库
未来：塔其粗
未来：塔其粗
未来：塔其粗
流歌：那伊奴
""", encoding="utf-8")
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    DataImporter(d).import_to(db)
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert [r.text_cn for r in dialogues] == ["阿伊呜", None, "卡其库", "塔其粗", "那伊奴"], \
        [r.text_cn for r in dialogues]
    assert all(r.cn_inferred for r in dialogues if r.text_cn), "行数不等小节译文应标记推测"
    db.close()


def test_reimport_on_content_change(tmp_path):
    """内容签名变化 → 重导：国服仓库给老剧情补翻译后，更新能重新配对。"""
    repo = _make_repo(tmp_path)
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    importer = DataImporter(repo)
    stats1 = importer.import_to(db)
    assert stats1.stories == 1
    cn_file = repo / "story_cn" / "main" / "1 テスト" / "vsleo_01_01 秘密の練習.txt"
    # 国服仓库更新了 CN 文件（补翻译）
    cn_file.write_text("""教室「世界」中的未来等人，今天也在练习乐器。

vsleo_01_01 秘密练习

（登场角色：初音未来、巡音流歌）

【教室「世界」】

初音未来（Ln）：嗯！这次整首曲子都弹得很好。（新翻译）
（白屏转场）
巡音流歌：未来，节奏有点赶哦。（新翻译）
""", encoding="utf-8")
    # 签名变化检测 → 重导该文件
    sig_before = db._con().execute(
        "SELECT sig FROM stories WHERE file_jp LIKE '%vsleo_01_01%'").fetchone()[0]
    assert importer.content_sig(
        repo / "story_jp" / "main" / "1 テスト" / "vsleo_01_01 秘密の練習.txt",
        cn_file) != sig_before, "CN 内容变化应导致签名不同"
    stats2 = importer.import_to(db, skip_files={r["file_jp"] for r in db._con().execute(
        "SELECT file_jp FROM stories WHERE file_jp IS NOT NULL")},
        reimport_files={"main/1 テスト/vsleo_01_01 秘密の練習.txt"})
    assert stats2.stories == 1
    dialogues = [r for r in db.iter_lines(exclude_markers=False) if not r.is_marker]
    assert dialogues[0].text_cn is not None and "新翻译" in dialogues[0].text_cn, \
        "重导后应使用新的 CN 译文"
    db.close()


def test_incremental_import(tmp_path):
    """增量导入：已导入文件跳过，只追加新文件（增量索引基础）。"""
    repo = _make_repo(tmp_path)
    db = StoryDatabase(tmp_path / "story.db")
    db.create_schema()
    importer = DataImporter(repo)
    stats1 = importer.import_to(db)
    assert stats1.stories == 1
    # 新增一个文件
    jp2 = repo / "story_jp" / "main" / "1 テスト" / "vsleo_01_02 二つ目.txt"
    jp2.write_text(JP2, encoding="utf-8")
    existing = {r["file_jp"] for r in db._con().execute(
        "SELECT file_jp FROM stories WHERE file_jp IS NOT NULL")}
    stats2 = importer.import_to(db, skip_files=existing)
    assert stats2.stories == 1          # 只导入新增的 1 个
    assert db.count_lines(exclude_markers=True) == 3  # 2 + 1
    db.close()
