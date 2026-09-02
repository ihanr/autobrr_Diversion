from autobrr_diversion.web import create_app
from autobrr_diversion.queue import QueueRepository


def test_health_is_public_and_reports_ok(tmp_path):
    app = create_app(database_path=tmp_path / "diversion.db", admin_password="test-password")
    response = app.test_client().get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_dashboard_requires_login(tmp_path):
    app = create_app(database_path=tmp_path / "diversion.db", admin_password="test-password")
    response = app.test_client().get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_dashboard_shows_copyable_autobrr_webhook_payload(tmp_path):
    app = create_app(database_path=tmp_path / "diversion.db", admin_password="test-password")
    client = app.test_client()
    client.post("/login", data={"password": "test-password"})

    response = client.get("/")

    assert response.status_code == 200
    assert b'"release_name": "{{ .TorrentName }}"' in response.data
    assert b'"size_bytes": {{ .Size }}' in response.data
    assert "种子发布名称".encode() in response.data
    assert "字节数".encode() in response.data
    assert "MiB / GiB".encode() in response.data
    assert "你设定的同时下载任务数".encode() in response.data


def test_downloader_can_be_edited_without_changing_its_id(tmp_path):
    app = create_app(database_path=tmp_path / "diversion.db", admin_password="test-password")
    client = app.test_client()
    client.post("/login", data={"password": "test-password"})
    client.post(
        "/downloaders",
        data={
            "alias": "qb1",
            "base_url": "http://qb1:8080",
            "username": "admin",
            "password": "secret",
            "max_active_downloads": "5",
        },
    )

    response = client.post(
        "/downloaders/1/edit",
        data={
            "alias": "qb1-new",
            "base_url": "http://qb1:8081",
            "username": "admin2",
            "password": "",
            "max_active_downloads": "3",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"<th>ID</th>" in response.data
    assert b"qb1-new" in response.data
    assert b"http://qb1:8081" in response.data


def test_dashboard_formats_queue_sizes_as_mib_or_gib(tmp_path):
    database_path = tmp_path / "diversion.db"
    app = create_app(database_path=database_path, admin_password="test-password")
    QueueRepository(database_path).enqueue("Example", "https://tracker.example/torrent/1", "IPT", 500 * 1024**2)
    client = app.test_client()
    client.post("/login", data={"password": "test-password"})

    response = client.get("/")

    assert b'class="queue-table"' in response.data
    assert b'class="release-name"' in response.data
    assert b"<td>500 MiB</td>" in response.data


def test_rule_can_be_edited_from_the_web_ui(tmp_path):
    app = create_app(database_path=tmp_path / "diversion.db", admin_password="test-password")
    client = app.test_client()
    client.post("/login", data={"password": "test-password"})
    for alias in ("qb1", "qb2"):
        client.post(
            "/downloaders",
            data={
                "alias": alias,
                "base_url": f"http://{alias}:8080",
                "username": "admin",
                "password": "secret",
                "max_active_downloads": "5",
            },
        )
    client.post(
        "/rules",
        data={
            "name": "small",
            "min_size": "500",
            "min_unit": "MiB",
            "max_size": "20",
            "max_unit": "GiB",
            "downloader_ids": "1",
        },
    )

    response = client.post(
        "/rules/1/edit",
        data={
            "name": "small-updated",
            "min_size": "1",
            "min_unit": "GiB",
            "max_size": "30",
            "max_unit": "GiB",
            "downloader_ids": "2",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"small-updated" in response.data
    assert b">2</td>" in response.data
