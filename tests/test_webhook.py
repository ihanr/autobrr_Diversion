from autobrr_diversion.queue import QueueRepository
from autobrr_diversion.web import create_app


def test_webhook_requires_its_token(tmp_path):
    app = create_app(
        database_path=tmp_path / "diversion.db",
        admin_password="test-password",
        webhook_token="expected-token",
    )

    response = app.test_client().post("/webhook/wrong-token", json={})

    assert response.status_code == 404


def test_webhook_queues_a_release(tmp_path):
    database_path = tmp_path / "diversion.db"
    app = create_app(
        database_path=database_path,
        admin_password="test-password",
        webhook_token="expected-token",
    )

    response = app.test_client().post(
        "/webhook/expected-token",
        json={
            "release_name": "Example Release",
            "download_url": "https://tracker.example/torrent/1",
            "indexer": "IPT",
            "size_bytes": 500,
        },
    )

    releases = QueueRepository(database_path).list()
    assert response.status_code == 202
    assert response.get_json()["status"] == "queued"
    assert len(releases) == 1
    assert releases[0].download_url == "https://tracker.example/torrent/1"
