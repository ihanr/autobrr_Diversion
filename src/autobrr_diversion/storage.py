from __future__ import annotations

import sqlite3
from pathlib import Path


def initialize_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS releases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                release_name TEXT NOT NULL,
                download_url TEXT NOT NULL UNIQUE,
                indexer TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                target_alias TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                min_size_bytes INTEGER NOT NULL,
                max_size_bytes INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_selected_downloader_id INTEGER
            )
            """
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(rules)")}
        if "last_selected_downloader_id" not in columns:
            connection.execute("ALTER TABLE rules ADD COLUMN last_selected_downloader_id INTEGER")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rule_downloaders (
                rule_id INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
                downloader_id INTEGER NOT NULL REFERENCES downloaders(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                PRIMARY KEY (rule_id, downloader_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS downloaders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alias TEXT NOT NULL UNIQUE,
                base_url TEXT NOT NULL,
                username TEXT NOT NULL,
                encrypted_password TEXT NOT NULL,
                max_active_downloads INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1
            )
            """
        )
