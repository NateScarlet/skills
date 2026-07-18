---
name: sqlite-migration
description: Use when the user wants to add, modify, or update SQLite database schema, create database migration scripts, or write versioning logic for SQLite.
---

# SQLite 版本迁移规范

## Sequential Chain Steps

### Step 1: Initialize Fail-Fast Lock
- 从数据库读取当前版本号（查询 `PRAGMA user_version;`）。
- 声明当前代码支持的最大数据库版本常量（如 `maxVersion`）。
- 校验当前版本是否大于 `maxVersion`。如果是，立即报错中止流程。
- **Completion Criterion**: 代码中包含对 `PRAGMA user_version` 的读取，且有对 `version > maxVersion` 的抛错分支。

### Step 2: Construct Sequential Chain
- 始终使用顺序的 `if (version < X)` 语句块构建迁移路径。
- 每个语句块只负责把版本从 `X-1` 升级到 `X`。
- 每个语句块末尾更新版本号（`PRAGMA user_version = X;`）。
- **Completion Criterion**: 所有的迁移步骤都包裹在独立的、版本号递增的线性 `if` 结构中，且未混入 `switch` 结构。

### Step 3: Implement Idempotent Changes
- 所有 schema 变更的 SQL 必须是幂等的。
- DDL 必须包含 `IF NOT EXISTS`。
- 如果涉及数据迁移（跨表搬运数据），必须使用两阶段提交与延迟删除（Two-Step Commit with Deferred Drop）：
  - 首先：创建新版本的目标表。
  - 接着：使用幂等写入语句（如 `INSERT OR IGNORE` 或 `INSERT OR REPLACE`）把旧表数据导入目标表。**绝对不能假设目标表是空的**，因为中途断电可能会导致重新运行，目标表中可能已有部分数据。
  - 最后：数据迁移完成后，执行 `DROP TABLE` 销毁老表。
- **Completion Criterion**: 所有的 `CREATE TABLE`、`CREATE INDEX` 均包含 `IF NOT EXISTS`，数据迁移逻辑在重复执行时不会导致主键冲突或记录重复。

### Step 4: Ensure Crash-Resilience
- 不要把整个迁移步骤（包括 DDL 和更新 `user_version`）包裹在一个全局事务中。`PRAGMA user_version` 不支持在显式事务中写入，且大事务在断电或数据量大时有严重的性能与锁定风险。
- 如果需要应用层处理数据，按固定大小迁移并通过日志在 `matchedCount % chunkSize == 0` 时打印包含已处理数量的日志提供进度反馈。
- 初始化时开启 WAL 模式 (`PRAGMA journal_mode = WAL;`) 与 Normal 同步 (`PRAGMA synchronous = NORMAL;`)。
- **Completion Criterion**: 移除包装了整个 `Migrate` 函数或整个 `if version < X` 迁移块的显式全局事务。

---

Go template: [migrate.go](examples/migrate.go)

Python template: [migrate.py](examples/migrate.py)
