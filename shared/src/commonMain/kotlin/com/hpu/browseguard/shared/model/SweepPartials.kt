package com.hpu.browseguard.shared.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * `POST /v1/maintenance/sweep-partials` 请求。PROTOCOL §6.9。
 *
 * 三个字段都留默认值：两个定位字段全空 = 让引擎全量扫输出目录（桌面端手动
 * 「清理下载残片」与引擎启动时的 7 天自动清扫都走这条）；给任一字段 = 定向
 * 只清这些任务/路径的残片族（手机端删失败/取消行时的联动走这条）。
 */
@Serializable
data class SweepPartialsRequest(
    /** 引擎任务 id：引擎按它查 tasks 记录里的产物路径定族。 */
    @SerialName("taskIds") val taskIds: List<String> = emptyList(),
    /** 手机侧已知的 PC 产物路径：任务行已被保留期清掉时的兜底锚点。 */
    @SerialName("paths") val paths: List<String> = emptyList(),
    /** 全量模式下只清 7 天前的残片；定向模式忽略。 */
    @SerialName("onlyStale") val onlyStale: Boolean = false,
)

/** `POST /v1/maintenance/sweep-partials` 响应。PROTOCOL §6.9。 */
@Serializable
data class SweepPartialsResponse(
    @SerialName("deletedCount") val deletedCount: Int,
    @SerialName("freedBytes") val freedBytes: Long,
    /** 因任务仍是活动态而被保护跳过的数量（不该出现，出现即客户端数据过期）。 */
    @SerialName("skippedActive") val skippedActive: Int,
)
