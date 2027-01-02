"""剧情数据更新（对应设计 6.3 updater.py 与 10.5）。

- 增量更新：对比已导入文件清单，只解析新增文件追加到现有库与索引（仓库只增不改）；
- 下载源：GitHub 优先，失败自动回退 Gitee 镜像（国内稳定）；
- 内容守卫：远端文件数少于本地时不执行更新（镜像过旧则不覆盖）；
- 进度：下载(5%~45%) → 导入(50%~80%) → 索引(82%~100%) 分阶段上报。
"""
from __future__ import annotations

import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests

from infra.analysis import FugashiAnalyzer
from infra.importer import MATCHING_VERSION, DataImporter
from infra.index import InvertedIndex
from infra.index_builder import (IndexBuilder, META_INDEXED_MAX_LINE_ID,
                                 META_SPEAKER_INDEXED_MAX_LINE_ID)
from infra.story_db import StoryDatabase


@dataclass
class UpdateResult:
    state: str          # success / failed / in_progress
    message: str = ""


class RepositoryClient:
    """仓库下载（FR-12 途径②；超时与重试）。"""

    def __init__(self, timeout: int = 60, retries: int = 2):
        self.timeout = timeout
        self.retries = retries

    def download(self, url: str, dest: Path, progress_cb=None) -> Path:
        last_err: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with requests.get(url, stream=True, timeout=(10, self.timeout)) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("Content-Length", 0))
                    done = 0
                    with open(dest, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 16):
                            f.write(chunk)
                            done += len(chunk)
                            if progress_cb and total:
                                progress_cb(min(1.0, done / total))
                return dest
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < self.retries:
                    continue
        raise RuntimeError(f"下载失败：{last_err}")


class DataUpdater:
    def __init__(self, paths, analyzer: FugashiAnalyzer | None = None):
        self.paths = paths
        self.analyzer = analyzer if analyzer is not None else FugashiAnalyzer()

    def run(self, repo_url: str, mirror_url: str | None = None,
            progress_cb=None) -> UpdateResult:
        tmp = self.paths.update_tmp_dir()

        def _p(fraction: float) -> None:
            if progress_cb:
                progress_cb(round(min(1.0, max(0.0, fraction)), 3))

        try:
            if tmp.exists():
                shutil.rmtree(tmp)
            tmp.mkdir(parents=True, exist_ok=True)
            _p(0.0)

            # ---------- 下载（GitHub → Gitee 镜像回退） ----------
            sources = [("GitHub", repo_url, False)]
            if mirror_url:
                sources.append(("Gitee镜像", mirror_url, True))
            repo_dir: Path | None = None
            source_label = ""
            last_err: Exception | None = None
            for label, url, is_mirror in sources:
                archive = tmp / "story.zip"
                try:
                    for z in self._zip_urls(url, mirror=is_mirror):
                        try:
                            # 下载阶段 5% ~ 45%
                            RepositoryClient().download(
                                z, archive,
                                progress_cb=lambda f: _p(0.05 + f * 0.40))
                            last_err = None
                            break
                        except RuntimeError as e:  # noqa: BLE001
                            last_err = e
                    if last_err is not None:
                        raise last_err
                    extracted = tmp / "extracted"
                    extracted.mkdir(exist_ok=True)
                    self._extract_zip(archive, extracted)
                    repo_dir = self._find_repo_root(extracted)
                    source_label = label
                    break
                except Exception as e:  # noqa: BLE001
                    last_err = e
                    if archive.exists():
                        archive.unlink(missing_ok=True)
                    shutil.rmtree(tmp / "extracted", ignore_errors=True)
                    continue
            if repo_dir is None:
                return UpdateResult("failed", f"下载失败：{last_err}"
                                             "（GitHub 与 Gitee 镜像均不可用）")
            _p(0.50)

            # ---------- 内容守卫：远端少于本地则不更新（不覆盖） ----------
            remote_count = self.count_story_files(repo_dir)
            db = StoryDatabase(self.paths.story_db())
            db.create_schema()
            local_count = int(db._con().execute(
                "SELECT COUNT(*) FROM stories").fetchone()[0])
            guard = self._check_content(source_label, remote_count, local_count)
            if guard is not None:
                db.close()
                return guard
            _p(0.52)

            # ---------- 仓库提交日期（50% ~ 54%） ----------
            # 日期不自动推断：新文件的实装日期 = GitHub 仓库的提交日期。
            # 严格按提交历史取每个文件的首现提交日期（长时间未更新时，
            # 中途各次提交的先后顺序得以保留）
            db._con().execute("PRAGMA synchronous=OFF")
            existing = {r["file_jp"] for r in db._con().execute(
                "SELECT file_jp FROM stories WHERE file_jp IS NOT NULL")}
            new_files = set()
            for root, _dirs, files in os.walk(repo_dir / "story_jp"):
                for fn in files:
                    if fn.endswith(".txt"):
                        new_files.add(
                            str(Path(root).relative_to(repo_dir / "story_jp") / fn)
                            .replace("\\", "/"))
            new_files -= existing
            commit_dates = self._extract_commit_dates(repo_url, mirror_url,
                                                      include=new_files)
            update_date = self._repo_update_date(repo_url, mirror_url) \
                or time.strftime("%Y-%m-%d")
            _p(0.56)
            return self._import_and_index(repo_dir, source_label, update_date,
                                          commit_dates, _p, tmp)
        except Exception as e:  # noqa: BLE001
            return UpdateResult("failed", str(e))
        finally:
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)

    def _import_and_index(self, repo_dir: Path, source_label: str,
                          update_date: str | None,
                          commit_dates: dict[str, str] | None,
                          _p, tmp: Path | None = None) -> UpdateResult:
        """导入 + 索引构建（下载更新与本地导入共用）。"""
        try:
            # ---------- 增量导入（56% ~ 80%） ----------
            db = StoryDatabase(self.paths.story_db())
            db.create_schema()
            prev_interrupted = db.get_meta("update_in_progress") == "1"
            db.set_meta("update_in_progress", "1")
            db.commit()
            existing = {r["file_jp"] for r in db._con().execute(
                "SELECT file_jp FROM stories WHERE file_jp IS NOT NULL")}
            db._con().execute("PRAGMA synchronous=OFF")
            dates, dates_git = self._load_dates()
            preserved: dict[str, str] = {}
            if reimport:
                for r in db._con().execute(
                        "SELECT file_jp, release_date FROM stories"
                        " WHERE file_jp IS NOT NULL"):
                    if r["file_jp"] in reimport:
                        preserved[r["file_jp"]] = r["release_date"]
            importer = DataImporter(repo_dir, release_dates=dates,
                                    release_dates_git=dates_git,
                                    update_date=update_date,
                                    commit_dates=commit_dates,
                                    preserved_dates=preserved)
            # 内容签名变化检测：已导入文件的 JP/CN 内容有更新（如国服仓库
            # 给老剧情补上翻译）时重导该文件，重新执行全套配对逻辑；
            # 配对逻辑版本升级（MATCHING_VERSION）时对全部文件重配，
            # 保证老数据始终按最新最准确的逻辑匹配
            reimport: set[str] = set()
            if db.get_meta("matching_version") != MATCHING_VERSION:
                reimport = set(existing)
            for r in db._con().execute(
                    "SELECT file_jp, sig, release_date, story_type FROM stories"
                    " WHERE file_jp IS NOT NULL"):
                jp = importer.jp_root / r["file_jp"]
                if not jp.exists():
                    continue
                try:
                    cn = importer.resolve_cn(r["story_type"], jp)
                    if importer.content_sig(jp, cn) != r["sig"]:
                        reimport.add(r["file_jp"])
                    # 实装日期变化（新日期补上/被修正）也触发重导，
                    # 避免日期表更新后库内旧时间带不刷新
                    elif dates.get(r["file_jp"]) not in (None, r["release_date"]):
                        reimport.add(r["file_jp"])
                except OSError:
                    continue
            # 重导前记录将删除的旧行号：重导 = 删旧行插新行（新行号更大），
            # 索引增量构建不会移除旧行号，残留陈旧 posting 会让角色行号集合
            # 与 n-gram 命中集合虚胖（light_rows 会跳过，但浪费解码）
            reimport_ids: list[int] = []
            if reimport:
                marks = ",".join("?" * len(reimport))
                reimport_ids = [r[0] for r in db._con().execute(
                    f"SELECT l.id FROM lines l JOIN stories s ON l.story_id=s.id"
                    f" WHERE s.file_jp IN ({marks})", list(reimport))]
            stats = importer.import_to(
                db, skip_files=existing, reimport_files=reimport,
                progress_cb=lambda done, total: _p(
                    0.56 + 0.24 * (done / max(total, 1))))
            reused = importer.reuse_translations(db)
            # 角色中日名对照表同步重新生成（国服新剧情更新后自动补全）；
            # 资源目录只读时跳过（不影响更新主流程）
            try:
                from infra.speaker_names import build_speaker_names
                build_speaker_names(repo_dir,
                                    self.paths.resources_dir() / "speaker_names.json")
            except OSError:
                pass
            db.set_meta("data_version", time.strftime("%Y-%m-%d %H:%M:%S"))
            db.set_meta("matching_version", MATCHING_VERSION)
            db.commit()
            db.close()
            _p(0.82)

            # ---------- 增量索引（82% ~ 100%） ----------
            # 上次更新被中断时，先清理指向已删除行的陈旧 posting
            # （重导删旧插新后行号失效；残留会让说话人行号集合虚胖）
            index = InvertedIndex(self.paths.index_db())
            index.create_schema()
            # 陈旧 posting 检测：说话人通道行数超过现有台词数即存在
            # 指向已删行的残留（中断的重导遗留），清理一次（幂等）
            stale = int(index._con().execute(
                "SELECT COUNT(*) FROM postings WHERE channel=4").fetchone()[0]) \
                > int(db._con().execute(
                    "SELECT COUNT(*) FROM lines"
                    " WHERE speaker IS NOT NULL AND speaker != ''").fetchone()[0])
            if prev_interrupted or stale:
                _p(0.80)
                con = index._con()
                con.execute("ATTACH DATABASE ? AS storydb",
                            (str(self.paths.story_db()),))
                con.execute(
                    "DELETE FROM postings WHERE line_id NOT IN"
                    " (SELECT id FROM storydb.lines)")
                con.commit()   # 先提交再 DETACH（事务未提交时 DETACH 会报 locked）
                con.execute("DETACH DATABASE storydb")
                index.commit()
            # 有新增文件，或索引不完整（如上次更新被中断：通道1-3缺失/
            # indexed_max_line_id 落后于剧情行数）时必须构建
            indexed_to = int(index.get_meta(META_INDEXED_MAX_LINE_ID) or 0) \
                if index.has_rows() else 0
            analyzer_ok = self.analyzer is not None and self.analyzer.available
            analyzer_marked = index.get_meta("analyzer_available") == \
                ("1" if analyzer_ok else "0")
            max_line_id = int(db._con().execute(
                "SELECT COALESCE(MAX(id), 0) FROM lines").fetchone()[0])
            need_index = stats.stories > 0 or indexed_to < max_line_id \
                or indexed_to > max_line_id \
                or not analyzer_marked
            if need_index:
                only_after = indexed_to if indexed_to > 0 else 0
                # 通道1-3 未建过（indexed_to=0）或分析器可用性变化（fugashi
                # 刚装好/损坏）时全量重建，保证读音与形态通道与实际能力一致
                IndexBuilder(self.analyzer).build(
                    db, index, only_after=only_after,
                    progress_cb=lambda done, total: _p(
                        0.82 + 0.18 * (done / max(total, 1))))
            index.close()
            # ---------- 说话人索引（角色筛选加速，通道4） ----------
            # 独立增量构建：老索引无通道4时首次全量补建；已最新时零行快进
            index = InvertedIndex(self.paths.index_db())
            index.create_schema()
            sp_after = (int(index.get_meta(META_SPEAKER_INDEXED_MAX_LINE_ID) or 0)
                        if index.speaker_available() else 0)
            IndexBuilder(self.analyzer).build_speakers(
                db, index, only_after=sp_after,
                progress_cb=lambda done, total: _p(
                    0.99 + 0.01 * (done / max(total, 1))))
            # 清理重导残留的陈旧 posting（所有通道；新行号大于旧行号，不冲突）
            if reimport_ids:
                for i in range(0, len(reimport_ids), 500):
                    chunk = reimport_ids[i:i + 500]
                    marks = ",".join("?" * len(chunk))
                    index._con().execute(
                        f"DELETE FROM postings WHERE line_id IN ({marks})", chunk)
                index.commit()
            index.close()
            _p(1.0)
            if stats.stories == 0:
                total_local = int(db._con().execute(
                    "SELECT COUNT(*) FROM stories").fetchone()[0])
                if total_local == 0:
                    return UpdateResult(
                        "failed",
                        "导入后剧情库为空：压缩包中没有可导入的剧情文件"
                        "（下载不完整或结构异常），请重试")
                return UpdateResult("success",
                                    f"已是最新（{source_label} 与本地一致）")
            new_count = max(0, stats.stories - len(reimport))
            msg = (f"更新完成（来源：{source_label}）：新增 {new_count} 个剧情文件、"
                   f"{stats.lines} 行台词")
            if reimport:
                msg += f"；重导 {min(len(reimport), stats.stories)} 个已更新文件（重新配对译文）"
            if reused:
                msg += f"；同文回填 {reused} 行翻译"
            db.set_meta("update_in_progress", "0")
            db.commit()
            return UpdateResult("success", msg)
        except Exception as e:  # noqa: BLE001
            return UpdateResult("failed", str(e))
        finally:
            if tmp is not None and tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)

    # ---------- 本地数据导入（更新途径3：手动放入数据文件后一键导入） ----------

    def import_local(self) -> UpdateResult:
        """从数据目录导入手动放入的剧情数据（story_jp 目录或 zip 压缩包）。"""
        dd = self.paths.data_dir()
        repo_dir: Path | None = None
        tmp: Path | None = None
        if (dd / "story_jp").is_dir():
            repo_dir = dd
        else:
            zips = sorted(dd.glob("*.zip"))
            if zips:
                tmp = self.paths.update_tmp_dir() / "local_extract"
                shutil.rmtree(tmp, ignore_errors=True)
                tmp.mkdir(parents=True, exist_ok=True)
                try:
                    self._extract_zip(zips[0], tmp)
                    repo_dir = self._find_repo_root(tmp)
                except Exception as e:  # noqa: BLE001
                    return UpdateResult("failed", f"压缩包解析失败：{e}")
        if repo_dir is None:
            return UpdateResult(
                "failed",
                "数据目录中未找到剧情数据（请放入 story_jp 目录或仓库 zip 压缩包）")
        return self._import_and_index(repo_dir, "本地数据文件",
                                      time.strftime("%Y-%m-%d"), None,
                                      None, tmp)

    # ---------- 内部 ----------

    @staticmethod
    def _extract_commit_dates(repo_url: str, mirror_url: str | None = None,
                              include: set[str] | None = None) -> dict[str, str]:
        """仓库提交历史中每个文件的首现提交日期（git log --diff-filter=A）。

        通过无工作树的元数据克隆获取历史（GitHub → Gitee），
        只返回 include 中的路径；失败时返回空字典（调用方回退到最新提交日期）。
        """
        import subprocess
        import tempfile
        if include is not None and not include:
            return {}   # 没有新文件时跳过克隆（更新无新内容时省 2 分钟）
        sources = [repo_url]
        if mirror_url:
            sources.append(mirror_url)
        for src in sources:
            tmp = tempfile.mkdtemp(prefix="pjsk-hist-")
            try:
                r = subprocess.run(
                    ["git", "clone", "--filter=blob:none", "--no-checkout",
                     "--quiet", src, tmp],
                    capture_output=True, timeout=300)
                if r.returncode != 0:
                    continue
                r = subprocess.run(
                    ["git", "-C", tmp, "-c", "core.quotepath=false", "log",
                     "--diff-filter=A", "--name-only", "--pretty=%cs", "--",
                     "story_jp"],
                    capture_output=True, timeout=180)
                out: dict[str, str] = {}
                date = None
                for line in r.stdout.decode("utf-8", "replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", line):
                        date = line
                    elif line.endswith(".txt") and date:
                        rel = line[len("story_jp/"):] if line.startswith("story_jp/") else line
                        if include is None or rel in include:
                            out.setdefault(rel, date)
                return out
            except Exception:  # noqa: BLE001
                continue
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return {}

    @staticmethod
    def _repo_update_date(repo_url: str, mirror_url: str | None = None) -> str | None:
        """仓库最新提交日期（GitHub API → Gitee API）；失败时返回 None（用今天）。"""
        import json as _json
        import urllib.request
        apis = []
        m = re.match(r"https?://(?:www\.)?github\.com/([^/]+)/([^/]+)", repo_url)
        if m:
            apis.append(f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}"
                        "/commits?per_page=1")
        m = re.match(r"https?://(?:www\.)?gitee\.com/([^/]+)/([^/]+)", mirror_url or "")
        if m:
            apis.append(f"https://gitee.com/api/v5/repos/{m.group(1)}/{m.group(2)}"
                        "/commits?per_page=1")
        for u in apis:
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "SekaLingo"})
                data = _json.loads(urllib.request.urlopen(req, timeout=15).read())
                return data[0]["commit"]["committer"]["date"][:10]
            except Exception:  # noqa: BLE001
                continue
        return None

    def _load_dates(self):
        import json
        f = self.paths.resources_dir() / "release_dates.json"
        if not f.exists():
            return None, None
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            return d.get("files", {}), set(d.get("git", []))
        except Exception:
            return None, None

    @staticmethod
    def _zip_urls(repo_url: str, mirror: bool = False) -> list[str]:
        base = repo_url.rstrip("/")
        if mirror:  # Gitee 归档地址格式
            return [f"{base}/repository/archive/main.zip",
                    f"{base}/repository/archive/master.zip"]
        return [f"{base}/archive/refs/heads/main.zip",
                f"{base}/archive/refs/heads/master.zip"]

    @staticmethod
    def count_story_files(repo_dir: Path) -> int:
        jp = repo_dir / "story_jp"
        if not jp.is_dir():
            return 0
        return sum(1 for _ in jp.rglob("*.txt"))

    @staticmethod
    def _check_content(source_label: str, remote_count: int,
                       local_count: int) -> UpdateResult | None:
        """内容守卫：远端文件数少于本地时不更新（镜像过旧不覆盖）。"""
        if remote_count < local_count:
            return UpdateResult(
                "failed",
                f"{source_label} 数据（{remote_count} 个文件）少于本地"
                f"（{local_count} 个文件），已跳过更新（不覆盖）")
        return None

    @staticmethod
    def _extract_zip(archive: Path, dest: Path) -> None:
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                name = info.filename
                # GitHub zip 文件名编码修复（cp437 → utf-8）
                try:
                    name = name.encode("cp437").decode("utf-8")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
                target = dest / name
                if not str(target.resolve()).startswith(str(dest.resolve())):
                    continue  # 防目录穿越
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    open_path = target
                    if os.name == "nt":
                        # Windows 长路径（>260 字符）需 \?\ 前缀，否则解压中途 OSError
                        open_path = Path("\\\\?\\" + str(target.resolve()))
                    with zf.open(info) as src, open(open_path, "wb") as f:
                        shutil.copyfileobj(src, f)

    @staticmethod
    def _find_repo_root(extracted: Path) -> Path:
        for d in extracted.iterdir():
            if d.is_dir() and (d / "story_jp").is_dir():
                return d
        raise RuntimeError("压缩包中未找到 story_jp 目录")
