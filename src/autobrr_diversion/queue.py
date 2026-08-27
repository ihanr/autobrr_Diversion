from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from pathlib import Path
from typing import Callable

from .downloaders import Downloader
from .routing import RoutingService
from .storage import initialize_database


@dataclass(frozen=True)
class QueuedRelease:
    id: int
    release_name: str
    download_url: str
    indexer: str
    size_bytes: int
    status: str
    target_alias: str | None
    attempts: int
    last_error: str | None


class QueueRepository:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        initialize_database(self.database_path)

    def enqueue(self, release_name: str, download_url: str, indexer: str, size_bytes: int) -> tuple[QueuedRelease, bool]:
        try:
            with sqlite3.connect(self.database_path) as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO releases (release_name, download_url, indexer, size_bytes)
                    VALUES (?, ?, ?, ?)
                    """,
                    (release_name, download_url, indexer, size_bytes),
                )
            return self.get(cursor.lastrowid), True
        except sqlite3.IntegrityError:
            return self.get_by_url(download_url), False

    def list(self) -> list[QueuedRelease]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute("SELECT * FROM releases ORDER BY id DESC").fetchall()
        return [self._from_row(row) for row in rows]

    def get(self, release_id: int) -> QueuedRelease:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
        if row is None:
            raise KeyError(f"Release {release_id} was not found")
        return self._from_row(row)

    def get_by_url(self, download_url: str) -> QueuedRelease:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM releases WHERE download_url = ?", (download_url,)).fetchone()
        if row is None:
            raise KeyError(f"Release URL {download_url} was not found")
        return self._from_row(row)

    def ready(self) -> list[QueuedRelease]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute("SELECT * FROM releases WHERE status = 'queued' ORDER BY id").fetchall()
        return [self._from_row(row) for row in rows]

    def mark_sent(self, release_id: int, target_alias: str) -> None:
        self._update(release_id, "sent", target_alias=target_alias)

    def defer(self, release_id: int, error: str) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                UPDATE releases
                SET attempts = attempts + 1, last_error = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (error, release_id),
            )

    def _update(self, release_id: int, status: str, target_alias: str | None = None) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                UPDATE releases
                SET status = ?, target_alias = ?, last_error = NULL, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, target_alias, release_id),
            )

    @staticmethod
    def _from_row(row: tuple) -> QueuedRelease:
        return QueuedRelease(
            id=row[0],
            release_name=row[1],
            download_url=row[2],
            indexer=row[3],
            size_bytes=row[4],
            status=row[5],
            target_alias=row[6],
            attempts=row[7],
            last_error=row[8],
        )


class QueueWorker:
    def __init__(
        self,
        queue: QueueRepository,
        router: RoutingService,
        active_downloads: Callable[[], dict[str, int]],
        add_torrent: Callable[[Downloader, QueuedRelease], None],
    ):
        self.queue = queue
        self.router = router
        self.active_downloads = active_downloads
        self.add_torrent = add_torrent

    def process_ready(self) -> None:
        active_downloads = self.active_downloads()
        for release in self.queue.ready():
            downloader = self.router.select(release.size_bytes, active_downloads)
            if downloader is None:
                continue
            try:
                self.add_torrent(downloader, release)
            except Exception as error:
                self.queue.defer(release.id, str(error))
                continue
            self.queue.mark_sent(release.id, downloader.alias)
            active_downloads[downloader.alias] = active_downloads.get(downloader.alias, 0) + 1
