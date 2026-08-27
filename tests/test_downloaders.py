import sqlite3

from cryptography.fernet import Fernet

from autobrr_diversion.downloaders import Downloader, DownloaderRepository


def test_downloader_password_is_encrypted_at_rest(tmp_path):
    database_path = tmp_path / "diversion.db"
    repository = DownloaderRepository(database_path, Fernet(Fernet.generate_key()))
    downloader = repository.create(
        alias="qb1",
        base_url="http://qb1:8080",
        username="admin",
        password="plain-text-password",
        max_active_downloads=5,
    )

    with sqlite3.connect(database_path) as connection:
        stored_password = connection.execute(
            "SELECT encrypted_password FROM downloaders WHERE id = ?", (downloader.id,)
        ).fetchone()[0]

    assert stored_password != "plain-text-password"
    assert "plain-text-password" not in stored_password


def test_downloader_can_be_created_and_listed(tmp_path):
    repository = DownloaderRepository(tmp_path / "diversion.db", Fernet(Fernet.generate_key()))
    created = repository.create(
        alias="qb1",
        base_url="http://qb1:8080/",
        username="admin",
        password="secret",
        max_active_downloads=5,
    )

    assert created == Downloader(
        id=1,
        alias="qb1",
        base_url="http://qb1:8080",
        username="admin",
        password="secret",
        max_active_downloads=5,
        enabled=True,
    )
    assert repository.list() == [created]


def test_downloader_can_be_updated_and_deleted(tmp_path):
    repository = DownloaderRepository(tmp_path / "diversion.db", Fernet(Fernet.generate_key()))
    created = repository.create("qb1", "http://qb1:8080", "admin", "secret", 5)

    updated = repository.update(
        created.id,
        alias="qb1-fast",
        base_url="http://qb1:8081",
        username="new-admin",
        password="new-secret",
        max_active_downloads=3,
        enabled=False,
    )

    assert updated == Downloader(1, "qb1-fast", "http://qb1:8081", "new-admin", "new-secret", 3, False)
    repository.delete(created.id)
    assert repository.list() == []
