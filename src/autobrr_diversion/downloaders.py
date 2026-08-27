from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet

from .storage import initialize_database


@dataclass(frozen=True)
class Downloader:
    id: int
    alias: str
    base_url: str
    username: str
    password: str
    max_active_downloads: int
    enabled: bool


class DownloaderRepository:
    def __init__(self, database_path: Path, cipher: Fernet):
        self.database_path = Path(database_path)
        self.cipher = cipher
        initialize_database(self.database_path)

    def create(
        self,
        alias: str,
        base_url: str,
        username: str,
        password: str,
        max_active_downloads: int,
    ) -> Downloader:
        with sqlite3.connect(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO downloaders
                    (alias, base_url, username, encrypted_password, max_active_downloads, enabled)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (alias, self._normalize_url(base_url), username, self._encrypt(password), max_active_downloads),
            )
        return self.get(cursor.lastrowid)

    def list(self) -> list[Downloader]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute("SELECT * FROM downloaders ORDER BY id").fetchall()
        return [self._from_row(row) for row in rows]

    def get(self, downloader_id: int) -> Downloader:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM downloaders WHERE id = ?", (downloader_id,)).fetchone()
        if row is None:
            raise KeyError(f"Downloader {downloader_id} was not found")
        return self._from_row(row)

    def update(
        self,
        downloader_id: int,
        *,
        alias: str,
        base_url: str,
        username: str,
        password: str,
        max_active_downloads: int,
        enabled: bool,
    ) -> Downloader:
        with sqlite3.connect(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE downloaders
                SET alias = ?, base_url = ?, username = ?, encrypted_password = ?,
                    max_active_downloads = ?, enabled = ?
                WHERE id = ?
                """,
                (
                    alias,
                    self._normalize_url(base_url),
                    username,
                    self._encrypt(password),
                    max_active_downloads,
                    int(enabled),
                    downloader_id,
                ),
            )
        if cursor.rowcount != 1:
            raise KeyError(f"Downloader {downloader_id} was not found")
        return self.get(downloader_id)

    def delete(self, downloader_id: int) -> None:
        with sqlite3.connect(self.database_path) as connection:
            cursor = connection.execute("DELETE FROM downloaders WHERE id = ?", (downloader_id,))
        if cursor.rowcount != 1:
            raise KeyError(f"Downloader {downloader_id} was not found")

    def _encrypt(self, password: str) -> str:
        return self.cipher.encrypt(password.encode()).decode()

    def _from_row(self, row: tuple) -> Downloader:
        return Downloader(
            id=row[0],
            alias=row[1],
            base_url=row[2],
            username=row[3],
            password=self.cipher.decrypt(row[4].encode()).decode(),
            max_active_downloads=row[5],
            enabled=bool(row[6]),
        )

    @staticmethod
    def _normalize_url(base_url: str) -> str:
        return base_url.rstrip("/")
