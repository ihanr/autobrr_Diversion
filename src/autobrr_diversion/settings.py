from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    admin_password: str
    session_secret: str
    fernet_key: str

    @classmethod
    def from_environment(cls) -> "Settings":
        password = os.environ.get("ADMIN_PASSWORD")
        session_secret = os.environ.get("SESSION_SECRET")
        fernet_key = os.environ.get("FERNET_KEY")
        if not password or not session_secret or not fernet_key:
            raise RuntimeError("ADMIN_PASSWORD, SESSION_SECRET and FERNET_KEY must be set")

        return cls(
            database_path=Path(os.environ.get("DATABASE_PATH", "data/diversion.db")),
            admin_password=password,
            session_secret=session_secret,
            fernet_key=fernet_key,
        )
