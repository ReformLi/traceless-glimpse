"""P1-7 · engine.log 覆盖式轮转：总量恒定两个文件，轮转失败不拦启动。

日志里就有任务来源域名，跨运行无限累积等于把用户看过什么长期留在盘上；
但纯截断会毁掉上一次崩溃的现场——那往往正是这一次起不来时唯一要看的东西。
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import launcher as L  # noqa: E402


def test_no_log_yet_is_a_noop(monkeypatch, tmp_path):
    log_path = tmp_path / "engine.log"
    monkeypatch.setattr(L, "LOG_PATH", log_path)

    L.rotate_log()

    assert not log_path.exists()
    assert not (tmp_path / "engine.log.1").exists()


def test_existing_log_is_moved_aside(monkeypatch, tmp_path):
    log_path = tmp_path / "engine.log"
    log_path.write_text("上一轮的现场\n", encoding="utf-8")
    monkeypatch.setattr(L, "LOG_PATH", log_path)

    L.rotate_log()

    assert not log_path.exists()
    assert (tmp_path / "engine.log.1").read_text(encoding="utf-8") == "上一轮的现场\n"


def test_rotation_keeps_exactly_two_generations(monkeypatch, tmp_path):
    """第二次轮转覆盖 .1：留 1 份不是留 N 份，总量必须有界。"""
    log_path = tmp_path / "engine.log"
    monkeypatch.setattr(L, "LOG_PATH", log_path)

    log_path.write_text("第一代\n", encoding="utf-8")
    L.rotate_log()
    log_path.write_text("第二代\n", encoding="utf-8")
    L.rotate_log()

    backup = tmp_path / "engine.log.1"
    assert backup.read_text(encoding="utf-8") == "第二代\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["engine.log.1"]


def test_rotation_failure_does_not_block_startup(monkeypatch, tmp_path):
    """文件被占用时降级成原地截断，绝不让引擎因为写不了日志而起不来。"""
    log_path = tmp_path / "engine.log"
    log_path.write_text("锁住的旧日志\n", encoding="utf-8")
    monkeypatch.setattr(L, "LOG_PATH", log_path)

    def _boom(*_args, **_kwargs):
        raise OSError(32, "Sharing violation")

    monkeypatch.setattr(L.os, "replace", _boom)
    messages: list[str] = []
    monkeypatch.setattr(L, "log", messages.append)

    L.rotate_log()

    assert log_path.read_text(encoding="utf-8") == "锁住的旧日志\n"
    assert len(messages) == 1 and "轮转失败" in messages[0]
    # 调用方随后以 "w" 打开同一个路径，这就是「降级成原地截断」那一半
    with open(log_path, "w", encoding="utf-8") as handle:
        handle.write("新一轮\n")
    assert log_path.read_text(encoding="utf-8") == "新一轮\n"


def test_start_rotates_then_opens_in_write_mode():
    """护栏：生产路径必须先轮转再以 "w" 打开，否则轮转完又被追加回去。

    只查 :meth:`EngineProcess.start`——模块里另有一处 ``open(LOG_PATH, "a")``
    在 ``--self-test`` 的闪退模拟中，那是故意追加标记好让就绪探测读到日志尾，
    不是生产写日志的路径，按整文件扫会把它误判成回归。
    """
    source = inspect.getsource(L.EngineProcess.start)
    assert "rotate_log()" in source
    assert 'open(LOG_PATH, "w"' in source
    assert 'open(LOG_PATH, "a"' not in source
