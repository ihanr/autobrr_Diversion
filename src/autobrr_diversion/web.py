from __future__ import annotations

from functools import wraps
from decimal import Decimal
from pathlib import Path
import secrets

from cryptography.fernet import Fernet
from flask import Flask, abort, redirect, render_template, request, session, url_for

from .downloaders import DownloaderRepository
from .queue import QueueRepository
from .routing import RuleRepository
from .settings import Settings
from .sizes import UNITS, format_size, to_bytes
from .storage import initialize_database


def create_app(
    database_path: Path | None = None,
    admin_password: str | None = None,
    session_secret: str | None = None,
    webhook_token: str | None = None,
    fernet_key: bytes | None = None,
) -> Flask:
    settings = Settings.from_environment() if database_path is None else Settings(
        database_path=Path(database_path),
        admin_password=admin_password or "",
        session_secret=session_secret or "test-session-secret",
        fernet_key=(fernet_key or Fernet.generate_key()).decode(),
    )
    if not settings.admin_password:
        raise RuntimeError("An admin password is required")

    initialize_database(settings.database_path)

    app = Flask(__name__)
    app.config["SECRET_KEY"] = settings.session_secret
    app.config["DATABASE_PATH"] = settings.database_path
    app.config["WEBHOOK_TOKEN"] = webhook_token or _get_or_create_webhook_token(settings.database_path)
    cipher = Fernet(settings.fernet_key.encode())

    def downloaders() -> DownloaderRepository:
        return DownloaderRepository(settings.database_path, cipher)

    def rules() -> RuleRepository:
        return RuleRepository(settings.database_path)

    def editable_size(size_bytes: int) -> tuple[str, str]:
        for unit in ("GiB", "MiB"):
            if size_bytes % UNITS[unit] == 0:
                return str(size_bytes // UNITS[unit]), unit
        return str(Decimal(size_bytes) / UNITS["MiB"]), "MiB"

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("authenticated"):
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/webhook/<token>")
    def webhook(token: str):
        if not secrets.compare_digest(token, app.config["WEBHOOK_TOKEN"]):
            abort(404)
        payload = request.get_json(silent=True)
        required_fields = ("release_name", "download_url", "indexer", "size_bytes")
        if not isinstance(payload, dict) or any(field not in payload for field in required_fields):
            return {"error": "Missing required webhook fields"}, 400
        if not isinstance(payload["size_bytes"], int) or isinstance(payload["size_bytes"], bool):
            return {"error": "size_bytes must be an integer"}, 400
        release, created = QueueRepository(settings.database_path).enqueue(
            payload["release_name"],
            payload["download_url"],
            payload["indexer"],
            payload["size_bytes"],
        )
        return {"status": "queued", "release_id": release.id, "created": created}, 202

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            if secrets.compare_digest(request.form.get("password", ""), settings.admin_password):
                session.clear()
                session["authenticated"] = True
                return redirect(url_for("dashboard"))
            error = "密码不正确"
        return render_template("login.html", error=error)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def dashboard():
        return render_template(
            "dashboard.html",
            releases=QueueRepository(settings.database_path).list()[:10],
            webhook_path=f"/webhook/{app.config['WEBHOOK_TOKEN']}",
            format_size=format_size,
        )

    @app.route("/downloaders", methods=["GET", "POST"])
    @login_required
    def manage_downloaders():
        if request.method == "POST":
            downloaders().create(
                request.form["alias"], request.form["base_url"], request.form["username"],
                request.form["password"], int(request.form["max_active_downloads"]),
            )
            return redirect(url_for("manage_downloaders"))
        return render_template("downloaders.html", downloaders=downloaders().list())

    @app.route("/downloaders/<int:downloader_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_downloader(downloader_id: int):
        repository = downloaders()
        downloader = repository.get(downloader_id)
        if request.method == "POST":
            repository.update(
                downloader_id,
                alias=request.form["alias"],
                base_url=request.form["base_url"],
                username=request.form["username"],
                password=request.form["password"] or downloader.password,
                max_active_downloads=int(request.form["max_active_downloads"]),
                enabled=request.form.get("enabled") == "on",
            )
            return redirect(url_for("manage_downloaders"))
        return render_template("edit_downloader.html", downloader=downloader)

    @app.post("/downloaders/<int:downloader_id>/delete")
    @login_required
    def delete_downloader(downloader_id: int):
        downloaders().delete(downloader_id)
        return redirect(url_for("manage_downloaders"))

    @app.route("/rules", methods=["GET", "POST"])
    @login_required
    def manage_rules():
        if request.method == "POST":
            rules().create(
                request.form["name"],
                to_bytes(request.form["min_size"], request.form["min_unit"]),
                to_bytes(request.form["max_size"], request.form["max_unit"]),
                [int(item) for item in request.form.getlist("downloader_ids")],
            )
            return redirect(url_for("manage_rules"))
        return render_template(
            "rules.html",
            rules=rules().list(),
            downloaders=downloaders().list(),
            format_size=format_size,
        )

    @app.route("/rules/<int:rule_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_rule(rule_id: int):
        repository = rules()
        rule = repository.get(rule_id)
        if request.method == "POST":
            repository.update(
                rule_id,
                request.form["name"],
                to_bytes(request.form["min_size"], request.form["min_unit"]),
                to_bytes(request.form["max_size"], request.form["max_unit"]),
                [int(item) for item in request.form.getlist("downloader_ids")],
            )
            return redirect(url_for("manage_rules"))
        return render_template(
            "edit_rule.html",
            rule=rule,
            downloaders=downloaders().list(),
            min_size=editable_size(rule.min_size_bytes),
            max_size=editable_size(rule.max_size_bytes),
        )

    @app.post("/rules/<int:rule_id>/delete")
    @login_required
    def delete_rule(rule_id: int):
        rules().delete(rule_id)
        return redirect(url_for("manage_rules"))

    return app


def _get_or_create_webhook_token(database_path: Path) -> str:
    import sqlite3

    with sqlite3.connect(database_path) as connection:
        row = connection.execute("SELECT value FROM settings WHERE key = 'webhook_token'").fetchone()
        if row:
            return row[0]
        token = secrets.token_urlsafe(32)
        connection.execute("INSERT INTO settings (key, value) VALUES ('webhook_token', ?)", (token,))
        return token
