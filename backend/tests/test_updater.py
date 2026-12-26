"""更新器单元测试：zip 地址构造、内容守卫、镜像回退逻辑（纯逻辑部分）。"""
from infra.updater import DataUpdater, UpdateResult


def test_github_zip_urls():
    urls = DataUpdater._zip_urls("https://github.com/ci-ke/ProjectSekai-story",
                                 mirror=False)
    assert urls[0].endswith("/archive/refs/heads/main.zip")
    assert urls[1].endswith("/archive/refs/heads/master.zip")


def test_gitee_zip_urls():
    urls = DataUpdater._zip_urls("https://gitee.com/ci-ke/ProjectSekai-story",
                                 mirror=True)
    assert urls[0].endswith("/repository/archive/main.zip")
    assert urls[1].endswith("/repository/archive/master.zip")


def test_content_guard_blocks_when_remote_less():
    r = DataUpdater._check_content("Gitee镜像", remote_count=100, local_count=4282)
    assert r is not None and r.state == "failed"
    assert "少于本地" in r.message and "不覆盖" in r.message


def test_content_guard_allows_when_remote_equal_or_more():
    assert DataUpdater._check_content("GitHub", 4282, 4282) is None
    assert DataUpdater._check_content("GitHub", 4297, 4282) is None


def test_count_story_files(tmp_path):
    repo = tmp_path / "repo"
    (repo / "story_jp" / "main" / "1").mkdir(parents=True)
    (repo / "story_jp" / "main" / "1" / "a.txt").write_text("x", encoding="utf-8")
    (repo / "story_jp" / "event" / "1").mkdir(parents=True)
    (repo / "story_jp" / "event" / "1" / "b.txt").write_text("x", encoding="utf-8")
    (repo / "README.md").write_text("x", encoding="utf-8")
    assert DataUpdater.count_story_files(repo) == 2
    assert DataUpdater.count_story_files(tmp_path / "empty") == 0
