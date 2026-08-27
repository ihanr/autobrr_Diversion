# autobrr_Diversion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Docker-deployed Web UI and Webhook router that sends Autobrr releases to eligible qBittorrent instances by size rule and active-download capacity.

**Architecture:** A Flask application serves the authenticated UI, health endpoint, and tokenised webhook endpoint. SQLite stores all operational data in a mounted data directory; `cryptography.Fernet` encrypts qB passwords with a deployment-only key. A background worker polls configured qB instances, retains full-cap releases in SQLite, and sends each queued release to the least-loaded eligible target in its matching rule.

**Tech Stack:** Python 3.13, Flask, requests, cryptography, SQLite (`sqlite3`), pytest, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-08-27-autobrr-diversion-design.md`

## Global Constraints

- Implement independently; do not copy source or Git history from `autobrr_loadbalance`.
- Public Git must never contain qB URLs, qB credentials, webhook tokens, SQLite data, logs, `.env`, or generated configuration.
- Autobrr payload requires `release_name`, `download_url`, `indexer`, and positive integer `size_bytes`.
- Initial rules are 500 MiB <= size < 20 GiB to `qb1,qb2`, and 20 GiB <= size <= 280 GiB to `qb3,qb4`.
- Each downloader defaults to five active downloads; a full or unreachable downloader is skipped.
- A release with no eligible target remains queued and is retried; never clear it merely because all targets are full.
- UI authentication uses deployment-only `ADMIN_PASSWORD`; stored qB passwords use deployment-only `FERNET_KEY`.

---

## File Structure

- `pyproject.toml`: Python metadata, runtime dependencies, pytest configuration.
- `src/autobrr_diversion/config.py`: required environment settings and safe startup validation.
- `src/autobrr_diversion/crypto.py`: Fernet credential encryption/decryption.
- `src/autobrr_diversion/storage.py`: SQLite schema and all persistence operations.
- `src/autobrr_diversion/routing.py`: size-rule matching and target selection.
- `src/autobrr_diversion/qb.py`: minimal qB Web API client.
- `src/autobrr_diversion/worker.py`: polling and queue-delivery loop.
- `src/autobrr_diversion/web.py`: Flask factory, login, dashboard, CRUD, webhook, and health routes.
- `src/autobrr_diversion/templates/`: small server-rendered pages for the six UI views.
- `tests/`: unit and route tests with a fake qB client.
- `Dockerfile`, `docker-compose.yml`, `.env.example`, `.gitignore`, `README.md`: safe deployment artifact set.

### Task 1: Bootstrap the application, environment validation, and protected shell

**Files:**
- Create: `pyproject.toml`, `src/autobrr_diversion/__init__.py`, `src/autobrr_diversion/config.py`, `src/autobrr_diversion/web.py`, `src/autobrr_diversion/templates/login.html`, `src/autobrr_diversion/templates/base.html`, `tests/test_web.py`

**Interfaces:**
- Produces `Settings.from_env() -> Settings` and `create_app(settings: Settings | None = None) -> Flask`.
- Later tasks register authenticated routes on the returned Flask app.

- [ ] **Step 1: Write the failing route tests**

```python
def test_health_is_public(client):
    assert client.get('/health').get_json() == {'status': 'ok'}

def test_dashboard_requires_login(client):
    response = client.get('/', follow_redirects=False)
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')

def test_login_accepts_deployment_password(client):
    response = client.post('/login', data={'password': 'test-password'}, follow_redirects=False)
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/')
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `py -3.13 -m pytest tests/test_web.py -v`

Expected: FAIL because `autobrr_diversion.web` does not exist.

- [ ] **Step 3: Implement the minimal app factory and login session**

```python
@dataclass(frozen=True)
class Settings:
    admin_password: str
    fernet_key: str
    data_dir: Path
    session_secret: str

    @classmethod
    def from_env(cls) -> 'Settings':
        return cls(
            admin_password=os.environ['ADMIN_PASSWORD'],
            fernet_key=os.environ['FERNET_KEY'],
            data_dir=Path(os.environ.get('DATA_DIR', './data')),
            session_secret=os.environ['SESSION_SECRET'],
        )

def create_app(settings: Settings | None = None) -> Flask:
    app = Flask(__name__)
    app.secret_key = (settings or Settings.from_env()).session_secret
    # GET /health is public; POST /login checks ADMIN_PASSWORD with compare_digest.
    return app
```

Use `hmac.compare_digest`; redirect unauthenticated UI requests to `/login`; never protect `/health` or the later webhook path with the browser session.

- [ ] **Step 4: Run tests to verify they pass**

Run: `py -3.13 -m pytest tests/test_web.py -v`

Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src/autobrr_diversion tests/test_web.py
git commit -m "feat: add protected web application shell"
```

### Task 2: Add encrypted SQLite persistence and downloader management

**Files:**
- Create: `src/autobrr_diversion/crypto.py`, `src/autobrr_diversion/storage.py`, `src/autobrr_diversion/templates/downloaders.html`, `tests/test_storage.py`
- Modify: `src/autobrr_diversion/web.py`

**Interfaces:**
- Consumes `Settings.fernet_key`, `Settings.data_dir`.
- Produces `Storage`, `Downloader`, `Storage.add_downloader(alias, url, username, password, limit)`, `Storage.list_downloaders()`, and `Storage.update_downloader(alias, url, username, password, limit)`.

- [ ] **Step 1: Write failing encryption and storage tests**

```python
def test_downloader_password_is_not_stored_as_plaintext(storage, db_path):
    storage.add_downloader('qb1', 'http://qb1:8080', 'admin', 'secret', 5)
    assert 'secret' not in db_path.read_bytes().decode('latin1')
    assert storage.get_downloader('qb1').password == 'secret'

def test_alias_is_unique(storage):
    storage.add_downloader('qb1', 'http://one', 'a', 'p', 5)
    with pytest.raises(ValueError, match='alias'):
        storage.add_downloader('qb1', 'http://two', 'a', 'p', 5)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `py -3.13 -m pytest tests/test_storage.py -v`

Expected: FAIL because `Storage` does not exist.

- [ ] **Step 3: Implement migrations and repository operations**

```python
@dataclass(frozen=True)
class Downloader:
    alias: str
    url: str
    username: str
    password: str
    max_active_downloads: int

class Storage:
    def add_downloader(self, alias: str, url: str, username: str, password: str, limit: int = 5) -> None:
        self.connection.execute(
            'INSERT INTO downloaders VALUES (?, ?, ?, ?, ?)',
            (alias, url, username, self.cipher.encrypt(password.encode()).decode(), limit),
        )

    def get_downloader(self, alias: str) -> Downloader | None:
        row = self.connection.execute('SELECT * FROM downloaders WHERE alias = ?', (alias,)).fetchone()
        return None if row is None else self._to_downloader(row)

    def list_downloaders(self) -> list[Downloader]:
        return [self._to_downloader(row) for row in self.connection.execute('SELECT * FROM downloaders ORDER BY alias')]
```

Create `downloaders(alias PRIMARY KEY, url, username, password_ciphertext, max_active_downloads)`. Validate a non-empty alias, an `http://` or `https://` URL, and `limit >= 1`. Encrypt only before INSERT/UPDATE; decrypt only in `get_downloader` and `list_downloaders`.

Add authenticated `/downloaders` GET and POST routes and a template with alias, URL, username, password, and limit fields. Password inputs must render blank when editing.

- [ ] **Step 4: Run storage and route tests**

Run: `py -3.13 -m pytest tests/test_storage.py tests/test_web.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/autobrr_diversion tests/test_storage.py
git commit -m "feat: add encrypted downloader management"
```

### Task 3: Implement size rules and deterministic capacity-aware selection

**Files:**
- Create: `src/autobrr_diversion/routing.py`, `src/autobrr_diversion/templates/rules.html`, `tests/test_routing.py`
- Modify: `src/autobrr_diversion/storage.py`, `src/autobrr_diversion/web.py`

**Interfaces:**
- Consumes `Downloader` and active-count mapping `dict[str, int]`.
- Produces `Rule`, `match_rule(size_bytes: int, rules: list[Rule]) -> Rule | None`, and `select_target(rule, downloaders, active_counts) -> Downloader | None`.

- [ ] **Step 1: Write boundary and selection tests**

```python
MIB, GIB = 1024**2, 1024**3

def test_exactly_20_gib_uses_second_rule(rules):
    assert match_rule(20 * GIB, rules).targets == ('qb3', 'qb4')

def test_full_first_target_falls_back_to_second(rules, downloaders):
    target = select_target(rules[0], downloaders, {'qb1': 5, 'qb2': 1})
    assert target.alias == 'qb2'

def test_all_targets_full_returns_none(rules, downloaders):
    assert select_target(rules[0], downloaders, {'qb1': 5, 'qb2': 5}) is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `py -3.13 -m pytest tests/test_routing.py -v`

Expected: FAIL because routing module is absent.

- [ ] **Step 3: Implement rule persistence, validation, and UI**

```python
@dataclass(frozen=True)
class Rule:
    id: int
    min_size_bytes: int
    max_size_bytes: int
    max_inclusive: bool
    targets: collections.abc.Sequence[str]
    position: int
```

Persist `rules(id PRIMARY KEY, min_size_bytes, max_size_bytes, max_inclusive, targets_json, position)`. Reject zero/negative ranges, unknown aliases, overlap with another rule, and an empty target list. `select_target` filters to `active_counts[alias] < max_active_downloads`, then sorts by `(active_count, alias)` for deterministic ties.

Add authenticated `/rules` GET and POST routes. The form accepts human MiB/GiB numeric values, converts immediately to bytes, and shows inclusive/exclusive upper-bound wording.

- [ ] **Step 4: Run tests to verify routing works**

Run: `py -3.13 -m pytest tests/test_routing.py tests/test_storage.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/autobrr_diversion tests/test_routing.py
git commit -m "feat: add size based routing rules"
```

### Task 4: Add qB API polling, durable queue, and tokenised webhook intake

**Files:**
- Create: `src/autobrr_diversion/qb.py`, `src/autobrr_diversion/worker.py`, `tests/test_worker.py`, `tests/test_webhook.py`
- Modify: `src/autobrr_diversion/storage.py`, `src/autobrr_diversion/web.py`

**Interfaces:**
- Produces `QBClient.active_download_count() -> int`, `QBClient.add(url: str, category: str | None) -> None`, and `DeliveryWorker.run_once() -> None`.
- Webhook endpoint is `POST /webhook/<token>` and requires the four payload fields from Global Constraints.

- [ ] **Step 1: Write failing queue and webhook tests**

```python
def test_webhook_deduplicates_by_download_url(client, storage, webhook_url):
    payload = {'release_name': 'R', 'download_url': 'https://x/torrent', 'indexer': 'ipt', 'size_bytes': 600 * 1024**2}
    assert client.post(webhook_url, json=payload).status_code == 202
    assert client.post(webhook_url, json=payload).status_code == 202
    assert storage.pending_count() == 1

def test_worker_retains_release_when_all_targets_are_full(worker, storage):
    storage.enqueue_release('R', 'https://x/torrent', 'ipt', 600 * 1024**2)
    worker.run_once()
    assert storage.pending_count() == 1

def test_worker_routes_to_second_target_when_first_is_full(worker, fake_qb, storage):
    storage.enqueue_release('R', 'https://x/torrent', 'ipt', 600 * 1024**2)
    worker.run_once()
    assert fake_qb['qb2'].added_urls == ['https://x/torrent']
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `py -3.13 -m pytest tests/test_webhook.py tests/test_worker.py -v`

Expected: FAIL because queue, worker, and webhook route are absent.

- [ ] **Step 3: Implement qB wrapper and worker**

```python
class QBClient:
    def active_download_count(self) -> int:
        self._login()
        response = self.session.get(f'{self.base_url}/api/v2/torrents/info', params={'filter': 'downloading'}, timeout=10)
        response.raise_for_status()
        return len(response.json())

    def add(self, url: str, category: str | None = None) -> None:
        self._login()
        data = {'urls': url}
        if category:
            data['category'] = category
        response = self.session.post(f'{self.base_url}/api/v2/torrents/add', data=data, timeout=15)
        response.raise_for_status()
        if response.text.strip() != 'Ok.':
            raise RuntimeError(f'qBittorrent rejected add request: {response.text.strip()}')

class DeliveryWorker:
    def run_once(self) -> None:
        active = self._active_counts_for_configured_downloaders()
        for release in self.storage.ready_releases():
            rule = match_rule(release.size_bytes, self.storage.list_rules())
            target = None if rule is None else select_target(rule, self.storage.list_downloaders(), active)
            if target is None:
                self.storage.defer(release.id, 'no eligible target')
                continue
            try:
                self.clients[target.alias].add(release.download_url)
            except Exception as error:
                self.storage.defer(release.id, str(error))
            else:
                self.storage.mark_delivered(release.id, target.alias)
                active[target.alias] += 1
```

Create `settings(webhook_token)` and `releases(id, download_url UNIQUE, release_name, indexer, size_bytes, status, attempts, next_attempt_at, target_alias, last_error, created_at)`. Generate a 32-byte URL-safe webhook token on the first database initialization. For qB errors, increment `attempts`, record a safe error message without credentials, and set `next_attempt_at` to `now + min(300, 5 * 2**attempts)` seconds. Do not retry unrecoverable invalid input.

Start `DeliveryWorker` as a daemon thread in `create_app`, polling every five seconds. Queue success is HTTP 202; invalid/missing fields are HTTP 400; an unmatched size range is recorded and returns HTTP 422.

- [ ] **Step 4: Run webhook and worker tests**

Run: `py -3.13 -m pytest tests/test_webhook.py tests/test_worker.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/autobrr_diversion tests/test_webhook.py tests/test_worker.py
git commit -m "feat: route webhook releases through durable queue"
```

### Task 5: Finish operator UI, deployment artifacts, and smoke verification

**Files:**
- Create: `src/autobrr_diversion/templates/dashboard.html`, `src/autobrr_diversion/templates/queue.html`, `src/autobrr_diversion/templates/settings.html`, `Dockerfile`, `docker-compose.yml`, `.env.example`, `.gitignore`, `README.md`, `tests/test_smoke.py`
- Modify: `src/autobrr_diversion/web.py`, `src/autobrr_diversion/templates/base.html`

**Interfaces:**
- Consumes `Storage`, `DeliveryWorker`, and authenticated browser session.
- Produces documented Docker deployment and all specified operator pages.

- [ ] **Step 1: Write failing smoke tests**

```python
def test_settings_rotates_webhook_token(client):
    login(client)
    old = client.get('/settings').get_data(as_text=True)
    assert client.post('/settings/webhook-token').status_code == 302
    assert client.get('/settings').get_data(as_text=True) != old

def test_queue_page_hides_credentials(client):
    login(client)
    assert 'secret-password' not in client.get('/queue').get_data(as_text=True)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `py -3.13 -m pytest tests/test_smoke.py -v`

Expected: FAIL because settings and queue pages do not exist.

- [ ] **Step 3: Implement UI and safe deployment files**

Implement dashboard rows for downloader health/counts, a queue table with status/target/error/time, and settings controls for webhook-token rotation and administrator password update. Do not display decrypted downloader passwords in any template or log.

Create `.gitignore` containing exactly these operational exclusions at minimum:

```gitignore
.env
data/
logs/
__pycache__/
.pytest_cache/
*.py[cod]
```

Create `.env.example` with blank `ADMIN_PASSWORD=`, `FERNET_KEY=`, and `SESSION_SECRET=`. Compose must mount `./data:/app/data`, expose `${PORT:-50000}:50000`, and use `env_file: .env`. The README must include Docker startup, generating a Fernet key, the Autobrr Webhook Action JSON payload, and an explicit warning never to commit `.env` or `data/`.

- [ ] **Step 4: Run all tests and deployment validation**

Run: `py -3.13 -m pytest -v`

Expected: PASS.

Run: `docker compose config`

Expected: exit 0 and no resolved secret values printed.

Run: `git check-ignore .env data/app.db`

Expected: both paths are ignored.

- [ ] **Step 5: Commit**

```bash
git add .gitignore .env.example Dockerfile docker-compose.yml README.md src/autobrr_diversion tests
git commit -m "feat: add operator ui and docker deployment"
```

## Plan self-review

- Spec coverage: Tasks 1-5 cover independent implementation, Web UI, encrypted SQLite data, payload validation, 20 GiB boundaries, five-download cap, durable queueing, retries, Docker deployment, and Git secret exclusion.
- Placeholder scan: no implementation step defers validation or testing; all interfaces, commands, expected test outcomes, and commit scopes are explicit.
- Type consistency: `Downloader`, `Rule`, `Storage`, `QBClient`, and `DeliveryWorker` are defined before their consumers and use the same names throughout.
