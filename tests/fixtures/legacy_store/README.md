# 合成旧版存储 fixtures（legacy_store）

供 `LegacyImporter` 与存储位置测试使用的旧版（`psychtool` 包）数据。**全部为合成内容**：占位姓名（如 "Test Child"、"Dr Example"）与虚构日期，不含真实个案、DSM 或商业测验内容。

由 `tests/fixtures/legacy_store/generate.py` 一次性生成，用旧版 `psychtool` 包写出旧版 SQLite 与 JSON 工作区。旧版包与生成脚本已在 casemoor-rename 任务 3.3 随旧版一并删除；仍含脚本与旧版包的最后一个提交是 `5e3f197`（`git show 5e3f197:tests/fixtures/legacy_store/generate.py`）。fixtures 是普通文件，已提交，说明以本文件为准。

## 文件

| 文件 | 内容 | 使用者 |
|---|---|---|
| `rich_wal.db` | 旧版 SQLite schema v9（`PRAGMA user_version = 9`），WAL 模式（文件头第 18、19 字节为 2），无 `-wal`/`-shm`。两个案例 `case-a`、`case-b`，各含：已知姓名、材料 m1（两个版本）与 dims 材料 m2、证据 e1/e2（含已确认维度与 superseded）、claim c1 两个版本及证据连结、四个 section（草稿→已核准、待审、空）、句子与句子证据、三个送出请求（invalidated / sent / approved，approved 带审核人）、审计行、遮罩对照表；另有一条不属于任何案例的审计行。 | `test_legacy_import.py` |
| `minimal_wal.db` | schema v9，WAL 模式，仅一个案例 `case-a`。 | `test_db_location.py` |
| `minimal_rollback.db` | schema v9，回滚日志模式（文件头第 18、19 字节为 1），仅一个案例 `case-a`。开启时若试图改成 WAL 会改写文件头。 | `test_db_location.py` |
| `json_workspace/` | 旧版 JSON 工作区，案例 `case-j`（`data_tier = synthetic`）：材料 m1（两段）、claim c1、section `intake-report/history`（已核准）。 | `test_legacy_import.py` |

## 使用规则

- 测试一律先复制到 `tmp_path` 再使用（`tests/next/legacy_fixtures.py` 的 `copy_db`、`copy_workspace`），不得原地打开：SQLite 可能写 `-wal`/`-shm` 或改文件头。
- `tests/next/conftest.py` 的会话级 fixture 在测试开始与结束各算一次本目录文件的 SHA-256，不一致即报错。
- 需要变体的测试（把 `data_tier` 改成 `real`、改 `user_version`、写入无处可放的栏位、损坏 JSON）在复制品上用标准库 `sqlite3`／`json` 修改。
- 不能再重新生成。需要新的变体时，在复制品上用标准库 `sqlite3`／`json` 修改；确需重录，须从提交 `5e3f197` 检出旧版包与脚本，且重录会改变时间戳与文件字节。
