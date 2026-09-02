from cryptography.fernet import Fernet

from autobrr_diversion.downloaders import DownloaderRepository
from autobrr_diversion.routing import RuleRepository, RoutingService


MiB = 1024**2
GiB = 1024**3


def make_router(tmp_path):
    database_path = tmp_path / "diversion.db"
    downloaders = DownloaderRepository(database_path, Fernet(Fernet.generate_key()))
    qb1 = downloaders.create("qb1", "http://qb1", "admin", "secret", 5)
    qb2 = downloaders.create("qb2", "http://qb2", "admin", "secret", 5)
    qb3 = downloaders.create("qb3", "http://qb3", "admin", "secret", 5)
    qb4 = downloaders.create("qb4", "http://qb4", "admin", "secret", 5)
    rules = RuleRepository(database_path)
    rules.create("small", 500 * MiB, 20 * GiB - 1, [qb1.id, qb2.id])
    rules.create("large", 20 * GiB, 280 * GiB, [qb3.id, qb4.id])
    return RoutingService(downloaders, rules)


def test_size_boundaries_use_the_expected_downloader_groups(tmp_path):
    router = make_router(tmp_path)

    assert router.select(500 * MiB, {"qb1": 0, "qb2": 1}).alias == "qb1"
    assert router.select(20 * GiB - 1, {"qb1": 0, "qb2": 1}).alias == "qb1"
    assert router.select(20 * GiB, {"qb3": 0, "qb4": 1}).alias == "qb3"
    assert router.select(280 * GiB, {"qb3": 0, "qb4": 1}).alias == "qb3"
    assert router.select(280 * GiB + 1, {}) is None


def test_full_downloader_falls_through_to_less_busy_peer(tmp_path):
    router = make_router(tmp_path)

    selected = router.select(2 * GiB, {"qb1": 5, "qb2": 2})

    assert selected.alias == "qb2"


def test_equal_active_counts_round_robin_between_rule_targets(tmp_path):
    router = make_router(tmp_path)

    assert router.select(2 * GiB, {"qb1": 0, "qb2": 0}).alias == "qb1"
    assert router.select(2 * GiB, {"qb1": 0, "qb2": 0}).alias == "qb2"
    assert router.select(2 * GiB, {"qb1": 0, "qb2": 0}).alias == "qb1"


def test_returns_none_when_every_matching_downloader_is_full(tmp_path):
    router = make_router(tmp_path)

    assert router.select(2 * GiB, {"qb1": 5, "qb2": 5}) is None


def test_rule_update_keeps_its_id_and_replaces_targets(tmp_path):
    database_path = tmp_path / "diversion.db"
    downloaders = DownloaderRepository(database_path, Fernet(Fernet.generate_key()))
    qb1 = downloaders.create("qb1", "http://qb1", "admin", "secret", 5)
    qb2 = downloaders.create("qb2", "http://qb2", "admin", "secret", 5)
    rules = RuleRepository(database_path)
    created = rules.create("small", 1, 100, [qb1.id])

    updated = rules.update(created.id, "renamed", 2, 200, [qb2.id])

    assert updated.id == created.id
    assert updated.name == "renamed"
    assert updated.min_size_bytes == 2
    assert updated.max_size_bytes == 200
    assert updated.downloader_ids == [qb2.id]


def test_rule_can_be_deleted(tmp_path):
    database_path = tmp_path / "diversion.db"
    downloaders = DownloaderRepository(database_path, Fernet(Fernet.generate_key()))
    qb1 = downloaders.create("qb1", "http://qb1", "admin", "secret", 5)
    rules = RuleRepository(database_path)
    created = rules.create("small", 1, 100, [qb1.id])

    rules.delete(created.id)

    assert rules.list() == []
