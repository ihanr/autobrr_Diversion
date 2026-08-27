from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from pathlib import Path

from .downloaders import Downloader, DownloaderRepository
from .storage import initialize_database


@dataclass(frozen=True)
class Rule:
    id: int
    name: str
    min_size_bytes: int
    max_size_bytes: int
    downloader_ids: list[int]
    enabled: bool


class RuleRepository:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        initialize_database(self.database_path)

    def create(self, name: str, min_size_bytes: int, max_size_bytes: int, downloader_ids: list[int]) -> Rule:
        if min_size_bytes > max_size_bytes:
            raise ValueError("The minimum size cannot be greater than the maximum size")
        if not downloader_ids:
            raise ValueError("A rule needs at least one downloader")

        with sqlite3.connect(self.database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO rules (name, min_size_bytes, max_size_bytes) VALUES (?, ?, ?)",
                (name, min_size_bytes, max_size_bytes),
            )
            rule_id = cursor.lastrowid
            connection.executemany(
                "INSERT INTO rule_downloaders (rule_id, downloader_id, position) VALUES (?, ?, ?)",
                [(rule_id, downloader_id, position) for position, downloader_id in enumerate(downloader_ids)],
            )
        return self.get(rule_id)

    def list(self) -> list[Rule]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute("SELECT * FROM rules ORDER BY id").fetchall()
        return [self._from_row(row) for row in rows]

    def get(self, rule_id: int) -> Rule:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone()
        if row is None:
            raise KeyError(f"Rule {rule_id} was not found")
        return self._from_row(row)

    def matching(self, size_bytes: int) -> Rule | None:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT * FROM rules
                WHERE enabled = 1 AND min_size_bytes <= ? AND max_size_bytes >= ?
                ORDER BY id LIMIT 1
                """,
                (size_bytes, size_bytes),
            ).fetchone()
        return self._from_row(row) if row else None

    def _from_row(self, row: tuple) -> Rule:
        with sqlite3.connect(self.database_path) as connection:
            downloader_ids = [
                downloader_id
                for (downloader_id,) in connection.execute(
                    "SELECT downloader_id FROM rule_downloaders WHERE rule_id = ? ORDER BY position",
                    (row[0],),
                ).fetchall()
            ]
        return Rule(row[0], row[1], row[2], row[3], downloader_ids, bool(row[4]))


class RoutingService:
    def __init__(self, downloaders: DownloaderRepository, rules: RuleRepository):
        self.downloaders = downloaders
        self.rules = rules

    def select(self, size_bytes: int, active_downloads: dict[str, int]) -> Downloader | None:
        rule = self.rules.matching(size_bytes)
        if rule is None:
            return None

        configured = {downloader.id: downloader for downloader in self.downloaders.list()}
        eligible = [
            downloader
            for downloader_id in rule.downloader_ids
            if (downloader := configured.get(downloader_id))
            and downloader.enabled
            and active_downloads.get(downloader.alias, 0) < downloader.max_active_downloads
        ]
        return min(eligible, key=lambda downloader: (active_downloads.get(downloader.alias, 0), downloader.id)) if eligible else None
