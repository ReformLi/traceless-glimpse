# Room schema 导出目录

`com.hpu.browseguard.data.history.BrowseGuardDatabase/` 下每个 JSON 对应一个数据库版本，
由 Room 的 KSP 参数 `room.schemaLocation` 生成（见 `app/build.gradle.kts`）。
它们同时是 `MigrationTestHelper` 的输入：androidTest 通过 `sourceSets.androidTest.assets`
把本目录挂进 assets，测试从 JSON 建出旧版本的库，再跑迁移并逐列校验结果。

## 哪些是导出的，哪些是补录的

| 文件 | 来源 |
| --- | --- |
| `5.json` | **Room 现场导出**，是唯一有权威性的文件 |
| `1.json`～`4.json` | **按 `BrowseGuardDatabase.kt` 里的迁移语句反推补录** |

补录的原因：开启 `exportSchema` 之前没人导出过历史版本，而 `MigrationTestHelper` 必须有旧版本
的建表语句才能造出「用户装的是老版本」这个前提。补录文件的 `identityHash` 是占位值
（`1111…`、`2222…` 等），不会被拿来和真实库比对——迁移测试校验的是表结构（列名、类型、
非空、主键、外键、索引），Room 在迁移成功后也会自己重写 `room_master_table` 的身份哈希。

## 改数据库时的规矩

1. 加一列/改一列必须同时新增 `MIGRATION_n_n+1` 并注册进 `BrowseGuardDatabase.ALL_MIGRATIONS`；
2. 构建一次让 Room 导出新的 `n+1.json`，**不要手改导出文件**；
3. 在 `BrowseGuardDatabaseMigrationTest` 里补一条 `migratesNToN+1…` 用例；
4. 补录文件的正确性由那条「v1 一步升到最新」的整链用例兜底：旧建表语句 + 全部迁移语句之后的
   列集合必须与最新导出文件全等。

测试只能在设备/模拟器上跑（没有 Robolectric）：

```
GRADLE_USER_HOME=D:/Android/GradleUserHome ./gradlew :android:app:connectedDebugAndroidTest
```