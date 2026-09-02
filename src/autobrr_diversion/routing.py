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

    def update(
        self,
        rule_id: int,
        name: str,
        min_size_bytes: int,
        max_size_bytes: int,
        downloader_ids: list[int],
    ) -> Rule:
        if min_size_bytes > max_size_bytes:
            raise ValueError("The minimum size cannot be greater than the maximum size")
        if not downloader_ids:
            raise ValueError("A rule needs at least one downloader")

        with sqlite3.connect(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE rules
                SET name = ?, min_size_bytes = ?, max_size_bytes = ?, last_selected_downloader_id = NULL
                WHERE id = ?
                """,
                (name, min_size_bytes, max_size_bytes, rule_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Rule {rule_id} was not found")
            connection.execute("DELETE FROM rule_downloaders WHERE rule_id = ?", (rule_id,))
            connection.executemany(
                "INSERT INTO rule_downloaders (rule_id, downloader_id, position) VALUES (?, ?, ?)",
                [(rule_id, downloader_id, position) for position, downloader_id in enumerate(downloader_ids)],
            )
        return self.get(rule_id)

    def delete(self, rule_id: int) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("DELETE FROM rule_downloaders WHERE rule_id = ?", (rule_id,))
            cursor = connection.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
        if cursor.rowcount != 1:
            raise KeyError(f"Rule {rule_id} was not found")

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

    def last_selected(self, rule_id: int) -> int | None:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT last_selected_downloader_id FROM rules WHERE id = ?", (rule_id,)
            ).fetchone()
        return row[0] if row else None

    def record_selected(self, rule_id: int, downloader_id: int) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "UPDATE rules SET last_selected_downloader_id = ? WHERE id = ?",
                (downloader_id, rule_id),
            )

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
        if not eligible:
            return None
        lowest_count = min(active_downloads.get(downloader.alias, 0) for downloader in eligible)
        candidates = [
            downloader
            for downloader in eligible
            if active_downloads.get(downloader.alias, 0) == lowest_count
        ]
        selected = self._next_candidate(rule, candidates)
        self.rules.record_selected(rule.id, selected.id)
        return selected

    def _next_candidate(self, rule: Rule, candidates: list[Downloader]) -> Downloader:
        candidate_ids = {downloader.id for downloader in candidates}
        last_selected = self.rules.last_selected(rule.id)
        if last_selected in rule.downloader_ids:
            start = (rule.downloader_ids.index(last_selected) + 1) % len(rule.downloader_ids)
            ordered_ids = rule.downloader_ids[start:] + rule.downloader_ids[:start]
            for downloader_id in ordered_ids:
                if downloader_id in candidate_ids:
                    return next(downloader for downloader in candidates if downloader.id == downloader_id)
        return candidates[0]
