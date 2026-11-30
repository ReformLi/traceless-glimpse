"""PC 侧下载残片清扫：残片判定、7 天保留期、保护族、定向族与端点契约。

背景与安全边界见 ``partial_sweeper`` 模块 docstring。这里钉四件事：
1. **成品永远不删**——残片判定是白名单式，普通媒体名一律 False；
2. **活跃下载不误伤**——非终态任务的产物族受保护；
3. **定向只动自己那一族**——别的任务 / 别的起名不碰；
4. **端点两种模式**——全量（含 onlyStale）与定向（活动态跳过、查不到幂等、越界 400）。
"""
from __future__ import annotations

import time
from pathlib import Path

import main
import partial_sweeper
from partial_sweeper import (
    PARTIAL_STALE_SECONDS,
    is_partial_name,
    sweep_partials,
    sweep_task_families,
)


def _write(path: Path, size: int = 16) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


# ---------------------------------------------------------------------------
# 残片判定（纯函数）
# ---------------------------------------------------------------------------


def test_partial_suffixes_are_recognised():
    assert is_partial_name("x.mp4.part")
    assert is_partial_name("x.ytdl")
    assert is_partial_name("X.MP4.PART"), "后缀判定不区分大小写"
    assert is_partial_name("x.part-Frag12"), "HLS 分段残片"
    assert is_partial_name("bgv-t-1.bgv-video.m4a"), "引擎中间产物标签族"
    assert is_partial_name("bgv-t-1.bgv-audio-source.acc")


def test_finished_media_is_never_a_partial():
    for name in ("movie.mp4", "movie.m4a", "part.mp4", "ytdl.mkv", "bgv-report.mp4"):
        assert not is_partial_name(name), f"{name} 是用户的成品，绝不能判成残片"


# ---------------------------------------------------------------------------
# 全量清扫
# ---------------------------------------------------------------------------


def test_stale_only_sweeps_partials_older_than_seven_days(tmp_path):
    old = _write(tmp_path / "old.mp4.part")
    fresh = _write(tmp_path / "fresh.mp4.part")
    now = time.time()
    old_time = now - PARTIAL_STALE_SECONDS - 60
    fresh_time = now - 60
    import os

    os.utime(old, (old_time, old_time))
    os.utime(fresh, (fresh_time, fresh_time))

    report = sweep_partials([tmp_path], only_stale=True, now=now)

    assert report.deleted == [old]
    assert report.stale_skipped == 1
    assert not old.exists() and fresh.exists()


def test_manual_sweep_has_no_age_limit(tmp_path):
    fresh = _write(tmp_path / "fresh.mp4.part")

    report = sweep_partials([tmp_path], now=time.time())

    assert report.deleted == [fresh]
    assert not fresh.exists()


def test_active_task_family_is_protected(tmp_path):
    # 同一个起名、不同后缀算一族：锚是 .m4a，半成品是 .mp4.part。
    anchor = tmp_path / "audio_as_mp4.m4a"
    partial = _write(tmp_path / "audio_as_mp4.mp4.part")
    unrelated = _write(tmp_path / "other.mp4.part")

    report = sweep_partials(
        [tmp_path], protect_paths=[anchor], now=time.time() + 10 * 86400
    )

    assert report.protected == 1
    assert partial.exists(), "活跃任务的同族半成品不删"
    assert report.deleted == [unrelated]


def test_finished_media_survives_a_full_sweep(tmp_path):
    movie = _write(tmp_path / "movie.mp4")
    _write(tmp_path / "movie.mp4.part")

    report = sweep_partials([tmp_path], now=time.time() + 10 * 86400)

    assert movie.exists()
    assert len(report.deleted) == 1


def test_delete_failure_records_warning_and_keeps_going(tmp_path, monkeypatch):
    locked = _write(tmp_path / "locked.mp4.part")
    other = _write(tmp_path / "other.mp4.part")
    real_unlink = Path.unlink

    def fake_unlink(self, *args, **kwargs):
        if self == locked:
            raise PermissionError("被占用")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fake_unlink)
    report = sweep_partials([tmp_path], now=time.time() + 10 * 86400)

    assert locked.exists()
    assert report.deleted == [other], "一个删不掉不能挡住其余"


def test_missing_root_is_tolerated(tmp_path):
    report = sweep_partials([tmp_path / "nope"], now=time.time())
    assert report.deleted == [] and report.freed_bytes == 0


# ---------------------------------------------------------------------------
# 定向清扫
# ---------------------------------------------------------------------------


def test_targeted_sweep_only_touches_the_anchor_family(tmp_path):
    anchor = tmp_path / "done.mp4"
    _write(anchor)
    same_family = _write(tmp_path / "done.mp4.part")
    _write(tmp_path / "done.ytdl")
    other = _write(tmp_path / "other.mp4.part")

    report = sweep_task_families([anchor], [tmp_path])

    assert set(report.deleted) == {same_family, tmp_path / "done.ytdl"}
    assert anchor.exists(), "成品锚本身绝不删"
    assert other.exists(), "别的任务不碰"


def test_targeted_sweep_never_deletes_the_anchor_even_if_it_is_a_partial(tmp_path):
    anchor = _write(tmp_path / "half.mp4.part")

    report = sweep_task_families([anchor], [tmp_path])

    assert report.deleted == []
    assert anchor.exists()


def test_targeted_sweep_ignores_none_anchors(tmp_path):
    partial = _write(tmp_path / "x.mp4.part")
    report = sweep_task_families([None], [tmp_path])
    assert report.deleted == [] and partial.exists()


# ---------------------------------------------------------------------------
# 端点
# ---------------------------------------------------------------------------


def _task(task_id: str, status: main.TaskStatus, output: str | None) -> main.Task:
    return main.Task(
        id=task_id,
        sourceUrl="https://example.com/v",
        mode=main.TaskMode.DOWNLOAD,
        cookiePolicy=main.CookiePolicy.LAZY,
        outputDir=str(Path(output).parent) if output else "C:/tmp",
        status=status,
        createdAt="2026-01-01T00:00:00Z",
        updatedAt="2026-01-01T00:00:00Z",
        outputPath=output,
    )


def _register(task: main.Task) -> None:
    main.TASKS[task.id] = main.TaskRecord(task, "normal", None)


def test_endpoint_full_mode_sweeps_whole_allowlist(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path)])
    partial = _write(tmp_path / "a.mp4.part")
    movie = _write(tmp_path / "a.mp4")

    response = client.post("/v1/maintenance/sweep-partials", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["deletedCount"] == 1 and body["freedBytes"] == 16
    assert body["skippedActive"] == 0
    assert not partial.exists() and movie.exists()


def test_endpoint_full_mode_protects_active_task(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path)])
    anchor = tmp_path / "run.mp4"
    partial = _write(tmp_path / "run.mp4.part")
    _register(_task("t-run", main.TaskStatus.DOWNLOADING, str(anchor)))

    body = client.post("/v1/maintenance/sweep-partials", json={}).json()

    assert body["deletedCount"] == 0
    assert body["skippedActive"] == 1
    assert partial.exists()


def test_endpoint_targeted_by_task_id(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path)])
    done_anchor = tmp_path / "done.mp4"
    _write(done_anchor)
    leftover = _write(tmp_path / "done.ytdl")
    other = _write(tmp_path / "other.mp4.part")
    _register(_task("t-done", main.TaskStatus.FAILED, str(done_anchor)))

    body = client.post(
        "/v1/maintenance/sweep-partials", json={"taskIds": ["t-done", "t-gone"]}
    ).json()

    assert body["deletedCount"] == 1
    assert not leftover.exists()
    assert other.exists(), "查不到的 taskId 幂等跳过，且不误伤别的族"
    assert done_anchor.exists()


def test_endpoint_targeted_skips_active_task(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path)])
    anchor = tmp_path / "run.mp4"
    partial = _write(tmp_path / "run.mp4.part")
    _register(_task("t-run", main.TaskStatus.QUEUED, str(anchor)))

    body = client.post(
        "/v1/maintenance/sweep-partials", json={"taskIds": ["t-run"]}
    ).json()

    assert body == {"deletedCount": 0, "freedBytes": 0, "skippedActive": 1}
    assert partial.exists()


def test_endpoint_rejects_paths_outside_allowlist(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path / "ok")])
    outside = _write(tmp_path / "outside" / "x.mp4.part")

    response = client.post(
        "/v1/maintenance/sweep-partials", json={"paths": [str(outside)]}
    )

    assert response.status_code == 400
    assert outside.exists(), "越界路径绝不能成为删文件的入口"


def test_endpoint_only_stale_flag_is_honoured(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR_ALLOWLIST", [str(tmp_path)])
    fresh = _write(tmp_path / "fresh.mp4.part")

    body = client.post(
        "/v1/maintenance/sweep-partials", json={"onlyStale": True}
    ).json()

    assert body["deletedCount"] == 0
    assert fresh.exists()


def test_stale_constant_matches_the_documented_week():
    assert partial_sweeper.PARTIAL_STALE_DAYS == 7
    assert PARTIAL_STALE_SECONDS == 7 * 24 * 3600
