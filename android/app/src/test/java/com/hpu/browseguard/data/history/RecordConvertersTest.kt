package com.hpu.browseguard.data.history

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/**
 * 状态列的读写必须往返无损，且读到枚举外的值时不许抛。
 *
 * 抛的后果不是「这一行显示不对」，而是整条历史 Flow 崩掉、下载页打不开；
 * 兜底选 INTERRUPTED 是因为它既不会被复用成新一轮下载，也不在冷启动孤儿清扫范围内。
 */
class RecordConvertersTest {

    private val converters = RecordConverters()

    @Test
    fun everyStatusRoundTripsThroughTheColumn() {
        RecordStatus.entries.forEach { status ->
            assertEquals(status, converters.stringToStatus(converters.statusToString(status)))
        }
    }

    @Test
    fun unknownValueFallsBackToInterruptedInsteadOfThrowing() {
        assertEquals(RecordStatus.INTERRUPTED, converters.stringToStatus("SOME_FUTURE_STATUS"))
        assertEquals(RecordStatus.INTERRUPTED, converters.stringToStatus(""))
        // 大小写不同也算枚举外：库里存的一直是 `name`，宽松匹配会把脏值洗成合法态。
        assertEquals(RecordStatus.INTERRUPTED, converters.stringToStatus("done"))
    }

    @Test
    fun fallbackStatusIsNotOneThatGetsReused() {
        // 与 RoomHistoryRepository.REUSABLE_STATUSES 同表；那边是 private，这里钉住口径。
        val reusable = listOf(
            RecordStatus.SNIFFING,
            RecordStatus.READY,
            RecordStatus.FAILED,
            RecordStatus.CANCELLED,
        )
        assertFalse(RecordStatus.INTERRUPTED in reusable)
    }
}
