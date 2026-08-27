from __future__ import annotations

import time

from cryptography.fernet import Fernet

from .downloaders import DownloaderRepository
from .qbittorrent import QbittorrentClient
from .queue import QueueRepository, QueueWorker
from .routing import RuleRepository, RoutingService
from .settings import Settings


def run_worker(settings: Settings) -> None:
    while True:
        downloaders = DownloaderRepository(settings.database_path, Fernet(settings.fernet_key.encode()))
        clients = {downloader.alias: QbittorrentClient(downloader) for downloader in downloaders.list()}

        def active_downloads() -> dict[str, int]:
            counts = {}
            for alias, client in clients.items():
                try:
                    counts[alias] = client.active_downloads()
                except Exception:
                    counts[alias] = 10**9
            return counts

        def add_torrent(downloader, release) -> None:
            clients[downloader.alias].add_torrent(release.download_url, category=release.indexer)

        worker = QueueWorker(QueueRepository(settings.database_path), RoutingService(downloaders, RuleRepository(settings.database_path)), active_downloads, add_torrent)
        worker.process_ready()
        time.sleep(10)
