package com.hpu.browseguard.data.history

import androidx.room.testing.MigrationTestHelper
import androidx.sqlite.db.SupportSQLiteDatabase
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Room 迁移回归（P2-13）：每一段迁移都必须把老库带到 Room 自己认可的形状。
 *
 * `runMigrationsAndValidate` 会拿 androidTest assets 里导出的 schema 与实际建出来的表逐列对账，
 * 对不上就抛——所以这里断言的是「迁移语句与实体定义一致」，不是「SQL 没报错」。
 *
 * v5 是 Room 现场导出的；v1–v4 是按迁移语句反推补录的（见 `android/app/schemas/README.md`），
 * 前者的正确性由 1→5 那条整链兜底：v1 建表 + 全部 ALTER 之后的列集合必须与 v5 全等。
 *
 * 只能跑在设备/模拟器上（没有 Robolectric）：
 * `./gradlew :android:app:connectedDebugAndroidTest`。
 */
@RunWith(AndroidJUnit4::class)
class BrowseGuardDatabaseMigrationTest {

    @get:Rule
    val helper = MigrationTestHelper(
        InstrumentationRegistry.getInstrumentation(),
        BrowseGuardDatabase::class.java,
    )

    @Test
    fun migrates1To2WithoutLosingRows() {
        seedVersion1Row()
        val db = helper.runMigrationsAndValidate(DB, 2, true, MIGRATIONS[0])
        assertRowSurvives(db)
        assertEquals(0L, scalar(db, "SELECT downloadedBytes FROM download_records"))
        assertTrue(db.query("SELECT sizeBytes FROM download_records").use { it.moveToFirst(); it.isNull(0) })
        db.close()
    }

    @Test
    fun migrates2To3AddingErrorMessage() {
        seedVersion1Row()
        helper.runMigrationsAndValidate(DB, 2, true, MIGRATIONS[0]).close()
        val db = helper.runMigrationsAndValidate(DB, 3, true, MIGRATIONS[1])
        assertRowSurvives(db)
        assertTrue(db.query("SELECT errorMessage FROM download_records").use { it.moveToFirst(); it.isNull(0) })
        db.close()
    }

    @Test
    fun migrates3To4AddingNote() {
        seedVersion1Row()
        helper.runMigrationsAndValidate(DB, 2, true, MIGRATIONS[0]).close()
        helper.runMigrationsAndValidate(DB, 3, true, MIGRATIONS[1]).close()
        val db = helper.runMigrationsAndValidate(DB, 4, true, MIGRATIONS[2])
        assertRowSurvives(db)
        assertTrue(db.query("SELECT note FROM download_records").use { it.moveToFirst(); it.isNull(0) })
        db.close()
    }

    @Test
    fun migrates4To5AddingPlaybackColumns() {
        seedVersion1Row()
        helper.runMigrationsAndValidate(DB, 2, true, MIGRATIONS[0]).close()
        helper.runMigrationsAndValidate(DB, 3, true, MIGRATIONS[1]).close()
        helper.runMigrationsAndValidate(DB, 4, true, MIGRATIONS[2]).close()
        val db = helper.runMigrationsAndValidate(DB, 5, true, MIGRATIONS[3])
        assertRowSurvives(db)
        // 默认 0 = 「没看过」，老记录不该被误判成「看完了」而从头播放。
        assertEquals(0L, scalar(db, "SELECT lastPlayedPositionMs FROM download_records"))
        assertEquals(0L, scalar(db, "SELECT mediaDurationMs FROM download_records"))
        db.close()
    }

    /** 一步到位：真实用户的库很可能是 v1 装上来的，中间没人逐段升过。 */
    @Test
    fun migrates1To5InOneHop() {
        seedVersion1Row()
        val db = helper.runMigrationsAndValidate(DB, 5, true, *MIGRATIONS)
        assertRowSurvives(db)
        assertEquals(0L, scalar(db, "SELECT downloadedBytes FROM download_records"))
        assertEquals(0L, scalar(db, "SELECT mediaDurationMs FROM download_records"))
        db.close()
    }

    private fun seedVersion1Row() {
        helper.createDatabase(DB, 1).apply {
            execSQL(
                "INSERT INTO download_records (id, url, title, status, createdAt, updatedAt) " +
                    "VALUES ('row-1', 'https://example.com/a', '老记录', 'DONE', 1000, 2000)",
            )
            close()
        }
    }

    private fun assertRowSurvives(db: SupportSQLiteDatabase) {
        db.query("SELECT id, url, title, status, createdAt FROM download_records").use { cursor ->
            assertEquals(1, cursor.count)
            cursor.moveToFirst()
            assertEquals("row-1", cursor.getString(0))
            assertEquals("https://example.com/a", cursor.getString(1))
            assertEquals("老记录", cursor.getString(2))
            assertEquals("DONE", cursor.getString(3))
            assertEquals(1000L, cursor.getLong(4))
        }
    }

    private fun scalar(db: SupportSQLiteDatabase, sql: String): Long =
        db.query(sql).use { cursor ->
            cursor.moveToFirst()
            cursor.getLong(0)
        }

    private companion object {
        const val DB = "migration-test.db"
        val MIGRATIONS = BrowseGuardDatabase.ALL_MIGRATIONS
    }
}