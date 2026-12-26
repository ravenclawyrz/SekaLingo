"""剧情数据导入脚本（M1 验证与正式导入共用）。

用法：.venv/bin/python backend/scripts/import_data.py <仓库路径> [选项]

- 默认增量导入：已导入的文件跳过，只解析新增文件并追加索引（数据更新快至分钟级）；
  --full 强制全量重建；
- 全量构建在 WSL 原生临时目录（/tmp）进行后搬入 data/，比直接在 /mnt/d 上构建快数倍；
  非 WSL 环境自动回退为在 data/.build_tmp 中构建。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from infra.analysis import FugashiAnalyzer  # noqa: E402
from infra.importer import MATCHING_VERSION, DataImporter  # noqa: E402
from infra.index import InvertedIndex  # noqa: E402
from infra.index_builder import IndexBuilder, META_INDEXED_MAX_LINE_ID  # noqa: E402
from infra.paths import AppPaths  # noqa: E402
from infra.story_db import StoryDatabase  # noqa: E402


def _wipe(path: Path) -> None:
    for p in [path, Path(str(path) + "-shm"), Path(str(path) + "-wal")]:
        if p.exists():
            p.unlink()


def _load_release_dates(paths: AppPaths):
    """加载实装日期表（resources/release_dates.json）。

    返回 (dates, git_set)：dates 为 {相对路径: 日期}，git_set 为真实日期文件集合。
    """
    import json
    f = paths.resources_dir() / "release_dates.json"
    if not f.exists():
        return None, None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d.get("files", {}), set(d.get("git", []))
    except Exception:
        return None, None


def _build_dir(paths: AppPaths) -> Path:
    native = Path("/tmp/pjsk_build")
    if native.parent.exists() and os.stat(str(native.parent)).st_dev != os.stat(
            str(paths.data_dir())).st_dev:
        native.mkdir(exist_ok=True)
        return native
    d = paths.data_dir() / ".build_tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", help="ProjectSekai-story 仓库路径")
    ap.add_argument("--limit", type=int, default=None, help="仅导入前 N 个文件（测试用）")
    ap.add_argument("--base", default=None, help="项目根目录（默认脚本上两级）")
    ap.add_argument("--full", action="store_true", help="强制全量重建（默认增量）")
    ap.add_argument("--skip-index", action="store_true")
    ap.add_argument("--no-reading", action="store_true",
                    help="不构建读音通道（跳过形态素解析，大幅加速；读音归一化查询降级）")
    args = ap.parse_args()

    paths = AppPaths(args.base)
    paths.data_dir().mkdir(parents=True, exist_ok=True)

    # 安全校验：先确认仓库有效，再做任何删除（防止仓库路径错误/缺失时清空旧数据）
    repo_path = Path(args.repo)
    if not (repo_path / "story_jp").is_dir() or not any(
            (repo_path / "story_jp").rglob("*.txt")):
        print(f"错误：{args.repo} 不是有效的剧情仓库（story_jp 下无 txt 文件），"
              "已取消操作，现有数据未改动。")
        sys.exit(1)

    incremental = (not args.full and not args.skip_index
                   and paths.story_db().exists() and paths.index_db().exists())
    if incremental:
        print("增量模式：已导入的文件将跳过，只处理新增文件（--full 可强制全量重建）")
    else:
        print("全量模式：清除旧数据后重建")
        _wipe(paths.story_db())
        _wipe(paths.index_db())

    bdir = _build_dir(paths)
    tmp_story = bdir / "story.db"
    tmp_index = bdir / "index.db"
    if not incremental:
        # 构建目录可能残留上次中止运行的产物，全量模式先清理
        _wipe(tmp_story)
        _wipe(tmp_index)

    existing: set[str] = set()
    only_after = 0
    if incremental:
        # 复制现有库与索引到构建目录，在副本上增量追加
        print(f"构建目录：{bdir}（复制现有数据后增量追加）")
        shutil.copy2(paths.story_db(), tmp_story)
        for suffix in ("-wal", "-shm"):
            src = Path(str(paths.story_db()) + suffix)
            if src.exists():
                shutil.copy2(src, Path(str(tmp_story) + suffix))
        shutil.copy2(paths.index_db(), tmp_index)
        for suffix in ("-wal", "-shm"):
            src = Path(str(paths.index_db()) + suffix)
            if src.exists():
                shutil.copy2(src, Path(str(tmp_index) + suffix))
        db0 = StoryDatabase(tmp_story)
        existing = {r["file_jp"] for r in db0._con().execute(
            "SELECT file_jp FROM stories WHERE file_jp IS NOT NULL")}
        db0.close()
        ix0 = InvertedIndex(tmp_index)
        only_after = int(ix0.get_meta(META_INDEXED_MAX_LINE_ID) or 0)
        ix0.close()
        print(f"已导入 {len(existing)} 个文件，索引至 line_id {only_after}")
    else:
        print(f"构建目录：{bdir}（构建完成后搬入 {paths.data_dir()}）")

    t0 = time.time()
    db = StoryDatabase(tmp_story)
    db.create_schema()
    db._con().execute("PRAGMA synchronous=OFF")
    dates, dates_git = _load_release_dates(paths)
    importer = DataImporter(args.repo, release_dates=dates,
                            release_dates_git=dates_git)
    stats = importer.import_to(
        db, limit=args.limit, progress_cb=_progress, skip_files=existing or None)
    reused = importer.reuse_translations(db)
    # 角色中日名对照表同步重新生成（与导入同一套配对逻辑）
    from infra.speaker_names import build_speaker_names
    name_map = build_speaker_names(args.repo,
                                   paths.resources_dir() / "speaker_names.json")
    print(f"角色中日名对照已更新：{len(name_map)} 个说话人对")
    db.set_meta("data_version", time.strftime("%Y-%m-%d %H:%M:%S"))
    db.set_meta("matching_version", MATCHING_VERSION)
    db.commit()
    db.close()
    print(f"\n导入完成：新增 {stats.stories} 个剧情文件，{stats.lines} 行"
          f"（标记 {stats.markers}，译文配对 {stats.cn_paired}），"
          f"同文回填 {reused} 行，耗时 {time.time() - t0:.1f}s")

    if not args.skip_index:
        index = InvertedIndex(tmp_index)
        index.create_schema()
        t0 = time.time()
        analyzer = None if args.no_reading else FugashiAnalyzer()
        if analyzer is None:
            print("已跳过读音通道构建（--no-reading，查询的读音归一化降级）")
        else:
            print(f"形态素分析器：{'可用' if analyzer.available else '不可用（降级：无读音通道/活用扩展）'}")
        n = IndexBuilder(analyzer).build(db, index, progress_cb=_progress,
                                         only_after=only_after)
        index.commit()
        index.close()
        print(f"\n索引构建完成：处理 {n} 行，耗时 {time.time() - t0:.1f}s")

    # 搬入 data/（跨文件系统时 shutil.move 自动 copy+delete）
    print("正在将构建产物搬入 data/ ...")
    t0 = time.time()
    if not args.skip_index:
        shutil.move(str(tmp_index), str(paths.index_db()))
    shutil.move(str(tmp_story), str(paths.story_db()))
    print(f"搬迁完成，耗时 {time.time() - t0:.1f}s。全部完成。")


def _progress(done: int, total: int) -> None:
    if total:
        sys.stdout.write(f"\r进度：{done}/{total} ({100 * done // total}%)")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
