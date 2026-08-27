from autobrr_diversion.downloaders import Downloader
from autobrr_diversion.qbittorrent import QbittorrentClient


class Response:
    def __init__(self, payload=None):
        self.payload = payload or []

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class Session:
    def __init__(self):
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("post", url, kwargs))
        return Response()

    def get(self, url, **kwargs):
        self.calls.append(("get", url, kwargs))
        return Response([{"hash": "one"}, {"hash": "two"}])


def test_qbittorrent_client_counts_downloads_and_adds_url():
    session = Session()
    downloader = Downloader(1, "qb1", "http://qb1:8080", "admin", "secret", 5, True)
    client = QbittorrentClient(downloader, session=session)

    assert client.active_downloads() == 2
    client.add_torrent("https://tracker.example/torrent/1", category="IPT")

    assert session.calls == [
        ("post", "http://qb1:8080/api/v2/auth/login", {"data": {"username": "admin", "password": "secret"}, "timeout": 15}),
        ("get", "http://qb1:8080/api/v2/torrents/info", {"params": {"filter": "downloading"}, "timeout": 15}),
        ("post", "http://qb1:8080/api/v2/auth/login", {"data": {"username": "admin", "password": "secret"}, "timeout": 15}),
        ("post", "http://qb1:8080/api/v2/torrents/add", {"data": {"urls": "https://tracker.example/torrent/1", "category": "IPT"}, "timeout": 15}),
    ]
