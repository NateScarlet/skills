package database

import (
	"context"
	"database/sql"
	"fmt"
)

type DB struct {
	db *sql.DB
}

func (d *DB) Migrate(ctx context.Context) (err error) {
	var version uint32
	err = d.db.QueryRowContext(ctx, `PRAGMA user_version;`).Scan(&version)
	if err != nil {
		return fmt.Errorf("query user_version: %w", err)
	}

	const maxVersion uint32 = 2
	if version > maxVersion {
		return fmt.Errorf("database version %d is newer than supported max version %d", version, maxVersion)
	}

	if version < 1 {
		_, err = d.db.ExecContext(ctx, `
			PRAGMA journal_mode = WAL;
			PRAGMA synchronous = NORMAL;
			CREATE TABLE IF NOT EXISTS "items" (
				"id" TEXT PRIMARY KEY,
				"name" TEXT NOT NULL,
				"created_at" INTEGER NOT NULL
			) WITHOUT ROWID;
			PRAGMA user_version = 1;
		`)
		if err != nil {
			return fmt.Errorf("migrate to v1: %w", err)
		}
	}

	if version < 2 {
		_, err = d.db.ExecContext(ctx, `
			CREATE TABLE IF NOT EXISTS "items_v2" (
				"id" TEXT PRIMARY KEY,
				"name" TEXT NOT NULL,
				"category" TEXT NOT NULL,
				"created_at" INTEGER NOT NULL
			) WITHOUT ROWID;
		`)
		if err != nil {
			return fmt.Errorf("create items_v2: %w", err)
		}

		var hasOldTable bool
		err = d.db.QueryRowContext(ctx, `
			SELECT count(*) FROM sqlite_master WHERE type='table' AND name='items';
		`).Scan(&hasOldTable)
		if err != nil {
			return fmt.Errorf("check old table: %w", err)
		}

		if hasOldTable {
			err = d.runInTransaction(ctx, func(tx *sql.Tx) error {
				_, err = tx.ExecContext(ctx, `
					INSERT OR IGNORE INTO items_v2 (id, name, category, created_at)
					SELECT id, name, 'general', created_at FROM items;
				`)
				if err != nil {
					return err
				}
				_, err = tx.ExecContext(ctx, `DROP TABLE items;`)
				return err
			})
			if err != nil {
				return fmt.Errorf("migrate old data: %w", err)
			}
		}

		_, err = d.db.ExecContext(ctx, `PRAGMA user_version = 2;`)
		if err != nil {
			return fmt.Errorf("update user_version to 2: %w", err)
		}
	}

	return nil
}

func (d *DB) runInTransaction(ctx context.Context, fn func(*sql.Tx) error) error {
	tx, err := d.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()

	if err := fn(tx); err != nil {
		return err
	}
	return tx.Commit()
}
