package com.hpu.browseguard.data.history

/**
 * 引擎侧下载残片的定向清扫口（`POST /v1/maintenance/sweep-partials`）。
 *
 * 手机端删除「失败 / 取消 / 中断」且产物落在电脑上的行时联动调用：这些行在 PC
 * 的输出目录里留着 `.part` / `.ytdl` 之类的中间残片，行删了它们就成了没人认领
 * 的孤儿。成品文件（DONE 行的产物）不属于这个接口的射程——那是用户的东西。
 *
 * best-effort 契约：引擎没开机、网络不通都允许失败，调用方吞掉即可——
 * PC 侧还有引擎启动时的 7 天自动清扫与桌面端手动清理兜底。
 */
fun interface EnginePartialSweeper {
    suspend fun sweep(taskIds: List<String>, paths: List<String>)
}

/** 测试与「引擎能力尚未接线」时的空实现。 */
val NoopEnginePartialSweeper: EnginePartialSweeper = EnginePartialSweeper { _, _ -> }
