package com.hpu.browseguard.data.privacy

import android.content.Context
import android.webkit.WebStorage
import android.webkit.WebViewDatabase
import com.hpu.browseguard.data.AuditLogger
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * 「一键清理」的第三件事：抹掉内置浏览器的站点痕迹。
 *
 * 只触发多重清理，不是底层粉碎，三条边界刻意写死：
 * - **不销毁常驻 WebView**（退出/清理不该掐断正在播放的视频），所以已加载页面的
 *   内存态会话——JS 变量、尚未落盘的 DOM storage——会留到下次刷新；
 * - **不碰下载产物**：沙盒产物归「清空历史」管，公开目录按封板裁决一律不动；
 * - **不碰引擎侧数据**：`tasks.db` 在电脑上，归引擎启动时的保留期清理。
 */
interface BrowsingTraceSweeper {
    /** 返回实际清掉的项数；0 也照常返回，调用方据此给结果与审计。 */
    suspend fun sweep(): Int
}

class WebViewTraceSweeper(
    private val context: Context,
    private val audit: AuditLogger,
) : BrowsingTraceSweeper {

    override suspend fun sweep(): Int {
        val stores = withContext(Dispatchers.Main) { sweepWebViewStores() }
        val cache = withContext(Dispatchers.IO) { sweepCacheDir() }
        audit.log("audit_traces_cleared", mapOf("stores" to stores.toString(), "cacheEntries" to cache.toString()))
        return stores + cache
    }

    /**
     * 站点存储 / 表单自动填充 / 保存的 HTTP 认证——WebView 的这几个入口只认主线程。
     *
     * `clearFormData()` 在 API 33 起标记弃用，官方替代是 `WebView.clearFormData()`（实例方法）；
     * 但本应用刻意不销毁常驻 WebView，手上没有可安全借用的实例，所以继续用这个静态入口。
     */
    @Suppress("DEPRECATION")
    private fun sweepWebViewStores(): Int {
        val steps: List<() -> Unit> = listOf(
            { WebStorage.getInstance().deleteAllData() },
            { WebViewDatabase.getInstance(context).clearFormData() },
            { WebViewDatabase.getInstance(context).clearHttpAuthUsernamePassword() },
        )
        return steps.count { step -> runCatching { step() }.isSuccess }
    }

    /**
     * 只清 `cacheDir` 的一级子项。**不碰 `codeCacheDir`**：那是 ART/JIT 的产物，
     * 系统自己管，运行期删它只会让之后的启动变慢，还会在部分 ROM 上留下半截状态。
     * 不存在的目录直接算 0，不当失败——缓存本来就是可缺的。
     */
    private fun sweepCacheDir(): Int {
        val roots = listOfNotNull(context.cacheDir, context.externalCacheDir)
        return roots.sumOf { root -> root.listFiles()?.count { child -> child.deleteQuietly() } ?: 0 }
    }
}

/** 删不掉不算错：文件可能正被 WebView / 图片加载器持有，下次清理还会再遇到它。 */
private fun File.deleteQuietly(): Boolean = runCatching { deleteRecursively() }.getOrDefault(false)