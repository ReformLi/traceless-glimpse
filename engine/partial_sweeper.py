"""PC 侧下载残片清扫：清理下载失败 / 取消留在输出目录里的中间文件。

背景（为什么需要这个模块）
--------------------------
下载链路（services/downloader.py）会在 OUTPUT_DIR_ALLOWLIST 里落这些中间产物：

* ``X.part``        —— yt-dlp / 直链下载的半成品（续传靠它）；
* ``X.ytdl``        —— yt-dlp 的续传状态文件；
* ``X.part-FragN``  —— HLS 分段下载的分片残片；
* ``bgv-<taskId>.bgv-video*`` / ``.bgv-audio*`` / ``bgv-<taskId>.bgv-audio-source*``
  —— 引擎分离轨 / 直链剥轨的中间文件标签（downloader.TRACK_TAG_*）。

成功路径上这些文件会被逐个回收（drop_track_files / drop_audio_source_leftovers），
但 ``try/finally`` 挡不住 Taskkill / 断电，失败 / 取消的任务也会留下孤儿残片，
而且此前**没有任何清理入口**——输出目录（用户自己的 Videos 目录）里越攒越多。

本模块提供两个动作：

* :func:`sweep_partials`   —— 全量模式：扫各输出根整棵树，按残片判定 + 保留期
  + 非终态任务保护集决定删谁；
* :func:`sweep_task_families` —— 定向模式：只删与给定锚（成品 / 半成品路径）
  同目录同起名的残片，锚本身与任何非残片文件绝不删。

安全边界（比「删得干净」更重要的三件事）
--------------------------------------
1. **成品文件是用户的东西，绝不能删**：残片判定是白名单式（只认 .part / .ytdl /
   .part-frag / bgv-* 标签族），普通媒体文件名一律不判残片；
2. **非终态任务保护**：仍在跑的任务的 outputPath 族（同目录同起名、不同后缀
   都算同族，见 downloader._stray_part_names 的族概念）跳过不删；
3. **删除失败不抛**：被占用 / 无权限只记 warning，绝不让清理挡住业务。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable

logger = logging.getLogger("bgv.engine")

# 残片保留期：lifespan 自动扫只清「7 天前」的残片（活跃下载的 .part 都是新鲜
# mtime，不会误伤）；手动触发（桌面端按钮 / 全量端点）默认不限龄。
PARTIAL_STALE_DAYS = 7
PARTIAL_STALE_SECONDS = PARTIAL_STALE_DAYS * 24 * 3600

# 小写后缀直判的残片后缀：yt-dlp 半成品与续传状态文件。
_PARTIAL_SUFFIXES = frozenset({".part", ".ytdl"})

# 引擎中间产物命名空间：bgv-<taskId>.bgv-video* / .bgv-audio* / .bgv-audio-source*。
# 这族名字由 downloader 的 TRACK_TAG_* / AUDIO_SOURCE_TAG 拼出，用户自己的成品
# 不可能撞上（taskId 是引擎生成的唯一 id）。
_BGV_TAG_PATTERN = "bgv-*.bgv-*"


def is_partial_name(name: str) -> bool:
    """残片判定（纯函数）：文件名是否属于下载中间产物。

    判定口径（协议已与手机端约定，不得偏离）：

    * 小写后缀 ``.part`` 或 ``.ytdl``；
    * 名字含 ``.part-frag``（HLS 分段残片 ``X.part-FragN``）；
    * 名字匹配 ``bgv-*.bgv-*``（引擎中间产物命名空间）。

    普通成品名（``movie.mp4``）一律返回 False——成品是用户的东西。
    """
    lowered = name.lower()
    if Path(lowered).suffix in _PARTIAL_SUFFIXES:
        return True
    if ".part-frag" in lowered:
        return True
    return fnmatch(lowered, _BGV_TAG_PATTERN)


def _family_key(path: Path) -> tuple[str, str]:
    """残片「族」键：(所在目录, 起名)。

    起名取第一个点之前的段——与 downloader._stray_part_names 同口径：
    ``audio_as_mp4.mp4.part`` 与 ``audio_as_mp4.m4a.part`` 的起名都是
    ``audio_as_mp4``，属同族。族是用来保护的：非终态任务的 outputPath 锚
    指向哪一族，哪一族的残片就跳过不删。
    """
    return (str(path.parent), path.name.split(".", 1)[0])


@dataclass
class SweepReport:
    """一次清扫的结果台账（端点与测试都按它断言）。"""

    #: 已删除的残片完整路径
    deleted: list[Path] = field(default_factory=list)
    #: 删除释放的字节数
    freed_bytes: int = 0
    #: 因非终态任务保护而跳过的残片数
    protected: int = 0
    #: 因未到保留期（only_stale 模式下太新鲜）而跳过的残片数
    stale_skipped: int = 0


def _collect_candidates(root: Path) -> list[Path]:
    """收集一个输出根下整棵树里的残片候选（只认残片名，排序保证结果稳定）。

    目录不存在 / 扫描失败只记 warning 返回空——白名单里可能有还没创建的目录。
    """
    try:
        return sorted(
            item
            for item in root.rglob("*")
            if is_partial_name(item.name)
        )
    except OSError as exc:
        logger.warning(
            "partial_sweep_scan_failed root=%s reason=%s", root, type(exc).__name__
        )
        return []


def _unlink_if_file(path: Path) -> int | None:
    """删除前再判一次 ``is_file()``：是文件则删并返回字节数，否则返回 None。

    OSError（被占用 / 无权限 / stat 竞态）一律抛给调用方记 warning，不静默吞。
    """
    if not path.is_file():
        return None
    size = path.stat().st_size
    path.unlink()
    return size


def sweep_partials(
    output_roots: Iterable[str | Path],
    *,
    protect_paths: Iterable[str | Path | None] = (),
    only_stale: bool = False,
    stale_seconds: int = PARTIAL_STALE_SECONDS,
    now: float | None = None,
) -> SweepReport:
    """全量清扫：扫各输出根整棵树，删除满足条件的下载残片。

    - ``protect_paths``：非终态任务的 outputPath 锚列表。候选与某个锚**同目录
      且同起名**（族概念：``x.mp4.part`` 与锚 ``x.m4a`` 同族）→ 跳过并计入
      ``protected``；
    - ``only_stale=True``：mtime 不早于 ``now - stale_seconds`` 的候选跳过并
      计入 ``stale_skipped``（太新鲜，可能是活跃下载正在写的文件）；
    - 删除失败的残片（OSError）记 warning 不抛；每删一个记
      ``partial_deleted name=… size=…`` 审计行。

    时间判定全部用 epoch 秒（time.time / st_mtime），与系统时区无关。
    """
    current = time.time() if now is None else now
    cutoff = current - stale_seconds
    families = {
        _family_key(Path(anchor))
        for anchor in protect_paths
        if anchor
    }
    report = SweepReport()
    for root in output_roots:
        for candidate in _collect_candidates(Path(root)):
            if _family_key(candidate) in families:
                report.protected += 1
                continue
            if only_stale:
                try:
                    mtime = candidate.stat().st_mtime
                except OSError as exc:
                    logger.warning(
                        "partial_stat_failed name=%s reason=%s",
                        candidate.name,
                        type(exc).__name__,
                    )
                    continue
                if mtime >= cutoff:
                    report.stale_skipped += 1
                    continue
            try:
                size = _unlink_if_file(candidate)
            except OSError as exc:
                logger.warning(
                    "partial_delete_failed name=%s reason=%s",
                    candidate.name,
                    type(exc).__name__,
                )
                continue
            if size is None:
                continue
            report.deleted.append(candidate)
            report.freed_bytes += size
            logger.info("partial_deleted name=%s size=%s", candidate.name, size)
    return report


def sweep_task_families(
    anchors: Iterable[str | Path | None],
    output_roots: Iterable[str | Path],
) -> SweepReport:
    """定向清扫：只删与锚同目录同起名的残片。

    ``anchors`` 是成品 / 半成品的完整路径（通常是终态任务的 outputPath，或
    查不到任务时的兜底路径）。安全边界：

    * 锚本身绝不删（即使锚自己就是个 ``.part`` 半成品）；
    * 任何非残片文件绝不删——即使与锚同名（``*.part`` 之外的成品同名）；
    * 别的任务 / 别的起名的残片不动——定向模式只对锚的族负责。

    删除失败记 warning 不抛，审计行与 :func:`sweep_partials` 同口径。
    """
    anchor_paths = {Path(anchor) for anchor in anchors if anchor}
    families = {_family_key(anchor) for anchor in anchor_paths}
    report = SweepReport()
    for root in output_roots:
        for candidate in _collect_candidates(Path(root)):
            if _family_key(candidate) not in families:
                continue
            if candidate in anchor_paths:
                continue  # 锚本身（可能是 .part 半成品）：绝不删
            try:
                size = _unlink_if_file(candidate)
            except OSError as exc:
                logger.warning(
                    "partial_delete_failed name=%s reason=%s",
                    candidate.name,
                    type(exc).__name__,
                )
                continue
            if size is None:
                continue
            report.deleted.append(candidate)
            report.freed_bytes += size
            logger.info("partial_deleted name=%s size=%s", candidate.name, size)
    return report
