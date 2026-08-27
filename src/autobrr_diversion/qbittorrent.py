from __future__ import annotations

import requests

from .downloaders import Downloader


class QbittorrentClient:
    def __init__(self, downloader: Downloader, session: requests.Session | None = None):
        self.downloader = downloader
        self.session = session or requests.Session()

    def active_downloads(self) -> int:
        self._login()
        response = self.session.get(
            f"{self.downloader.base_url}/api/v2/torrents/info",
            params={"filter": "downloading"},
            timeout=15,
        )
        response.raise_for_status()
        return len(response.json())

    def add_torrent(self, download_url: str, category: str) -> None:
        self._login()
        response = self.session.post(
            f"{self.downloader.base_url}/api/v2/torrents/add",
            data={"urls": download_url, "category": category},
            timeout=15,
        )
        response.raise_for_status()

    def _login(self) -> None:
        response = self.session.post(
            f"{self.downloader.base_url}/api/v2/auth/login",
            data={"username": self.downloader.username, "password": self.downloader.password},
            timeout=15,
        )
        response.raise_for_status()
