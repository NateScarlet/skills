import sqlite3
import logging

logger = logging.getLogger(__name__)


class DatabaseManager:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path)
        self._init_db()

    def _init_db(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")

        cursor = self.conn.cursor()
        cursor.execute("PRAGMA user_version;")
        version = cursor.fetchone()[0]

        SUPPORTED_VERSION = 2
        if version > SUPPORTED_VERSION:
            raise RuntimeError(
                f"Database version error: The database version is {version}, "
                f"but the current code only supports up to version {SUPPORTED_VERSION}."
            )

        if version < 1:
            try:
                self.conn.execute("""
                    CREATE TABLE IF NOT EXISTS "items" (
                        "id" TEXT PRIMARY KEY,
                        "name" TEXT NOT NULL,
                        "created_at" INTEGER NOT NULL
                    )
                """)
                self.conn.execute("PRAGMA user_version = 1;")
                self.conn.commit()
                version = 1
            except Exception as e:
                logger.error(f"Failed to migrate to version 1: {e}")
                raise

        if version < 2:
            try:
                self.conn.execute("""
                    CREATE TABLE IF NOT EXISTS "items_v2" (
                        "id" TEXT PRIMARY KEY,
                        "name" TEXT NOT NULL,
                        "category" TEXT NOT NULL,
                        "created_at" INTEGER NOT NULL
                    )
                """)

                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='items';"
                )
                old_table_exists = cursor.fetchone() is not None

                if old_table_exists:
                    logger.info(
                        "📦 Found legacy 'items' table. Migrating data to 'items_v2'..."
                    )
                    with self.conn:
                        self.conn.execute("""
                            INSERT OR REPLACE INTO items_v2 (id, name, category, created_at)
                            SELECT id, name, 'general', created_at FROM items;
                        """)
                        self.conn.execute("DROP TABLE items;")
                    logger.info("✅ Legacy data migration completed.")

                self.conn.execute("PRAGMA user_version = 2;")
                self.conn.commit()
                version = 2
            except Exception as e:
                logger.error(f"Failed to migrate to version 2: {e}")
                raise

    def close(self) -> None:
        self.conn.close()
