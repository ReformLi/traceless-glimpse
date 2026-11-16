package com.hpu.browseguard.shared.schema

import com.hpu.browseguard.shared.model.DownloadRequest
import com.hpu.browseguard.shared.model.ErrorEnvelope
import com.hpu.browseguard.shared.model.ErrorPayload
import com.hpu.browseguard.shared.model.FormatInfo
import com.hpu.browseguard.shared.model.FormatSelector
import com.hpu.browseguard.shared.model.FormatsResponse
import com.hpu.browseguard.shared.model.HealthResponse
import com.hpu.browseguard.shared.model.PostAction
import com.hpu.browseguard.shared.model.SelfcheckResponse
import com.hpu.browseguard.shared.model.SniffResult
import com.hpu.browseguard.shared.model.SniffResultsResponse
import com.hpu.browseguard.shared.model.Task
import com.hpu.browseguard.shared.model.TaskCreateRequest
import com.hpu.browseguard.shared.model.TaskListResponse
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import java.io.File

/** schema 文件落盘格式化专用；不用于模型序列化（模型一律走 BgvJson）。 */
private val PrettyJson = Json { prettyPrint = true }

/**
 * 需导出的协议模型全集（与 engine 侧对账基准一致，阶段 4 scripts/check_schema.py 逐一对账）。
 *
 * 14 个 = 6 个核心实体 + 2 个请求体 + 2 个只读端点响应 + 4 个响应信封。
 * P2-12 前这里只有前 6 个：请求体与响应在客户端有模型、引擎侧却是手搓 dict，
 * 合同只有一边签字。三处清单（本文件、engine/export_schema.py、scripts/check_schema.py）
 * 必须同步改，少一处 check_schema 就按缺文件报错。
 *
 * 文件名统一小写蛇形，与 engine/schema/ 一一对应，命名风格见两侧 README。
 */
val EXPORTED_MODELS: List<Pair<String, KSerializer<*>>> = listOf(
    "task" to Task.serializer(),
    "sniff_result" to SniffResult.serializer(),
    "format_info" to FormatInfo.serializer(),
    "format_selector" to FormatSelector.serializer(),
    "post_action" to PostAction.serializer(),
    "error_payload" to ErrorPayload.serializer(),
    "task_create_request" to TaskCreateRequest.serializer(),
    "download_request" to DownloadRequest.serializer(),
    "health_response" to HealthResponse.serializer(),
    "selfcheck_response" to SelfcheckResponse.serializer(),
    "sniff_results_response" to SniffResultsResponse.serializer(),
    "formats_response" to FormatsResponse.serializer(),
    "task_list_response" to TaskListResponse.serializer(),
    "error_envelope" to ErrorEnvelope.serializer(),
)

/** 契约产物入口：由 gradle task :shared:exportSchemas 触发，勿手工改 JSON。 */
fun main(args: Array<String>) {
    val outDir = File(args.getOrElse(0) { "schema" })
    outDir.mkdirs()
    for ((name, serializer) in EXPORTED_MODELS) {
        val schema = SchemaExporter.schemaOf(serializer)
        File(outDir, "$name.json").writeText(PrettyJson.encodeToString(schema) + "\n")
    }
    println("Exported ${EXPORTED_MODELS.size} schemas to ${outDir.absolutePath}")
}
