from autobrr_diversion.web import create_app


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
