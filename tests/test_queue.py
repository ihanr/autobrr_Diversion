from cryptography.fernet import Fernet

from autobrr_diversion.downloaders import DownloaderRepository
from autobrr_diversion.queue import QueueRepository, QueueWorker
from autobrr_diversion.routing import RuleRepository, RoutingService


def make_worker(tmp_path, active_downloads):
    database_path = tmp_path / "diversion.db"
    downloaders = DownloaderRepository(database_path, Fernet(Fernet.generate_key()))
    qb1 = downloaders.create("qb1", "http://qb1", "admin", "secret", 5)
    rules = RuleRepository(database_path)
    rules.create("all", 1, 10_000, [qb1.id])
    sent = []
    worker = QueueWorker(
        QueueRepository(database_path),
        RoutingService(downloaders, rules),
        active_downloads=lambda: active_downloads,
        add_torrent=lambda downloader, release: sent.append((downloader.alias, release.download_url)),
    )
    return worker, sent


def test_full_downloader_keeps_release_queued(tmp_path):
    worker, sent = make_worker(tmp_path, {"qb1": 5})
    release, created = worker.queue.enqueue("Example", "https://tracker/torrent/1", "IPT", 100)

    worker.process_ready()

    assert created is True
    assert sent == []
    assert worker.queue.get(release.id).status == "queued"


def test_queue_worker_sends_once_and_deduplicates_webhook_urls(tmp_path):
    worker, sent = make_worker(tmp_path, {"qb1": 0})
    release, created = worker.queue.enqueue("Example", "https://tracker/torrent/1", "IPT", 100)
    duplicate, duplicate_created = worker.queue.enqueue("Example", "https://tracker/torrent/1", "IPT", 100)

    worker.process_ready()

    assert created is True
    assert duplicate_created is False
    assert duplicate.id == release.id
    assert sent == [("qb1", "https://tracker/torrent/1")]
    assert worker.queue.get(release.id).status == "sent"
