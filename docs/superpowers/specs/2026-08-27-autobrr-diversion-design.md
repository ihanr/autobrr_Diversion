# autobrr_Diversion design

## Purpose

`autobrr_Diversion` is an independently implemented, Docker-deployed Webhook
router for Autobrr releases. It selects a configured qBittorrent instance by
release size and current active-download capacity. It is not a fork and does
not include source code or Git history from `autobrr_loadbalance`.

## Intake and routing

Autobrr sends an HTTP JSON POST to a generated webhook URL. The required
payload is `release_name`, `download_url`, `indexer`, and `size_bytes`.

Rules are ordered, non-overlapping size ranges with a target alias list. The
initial intended rules are:

| Range | Target aliases |
| --- | --- |
| 500 MiB <= size < 20 GiB | qb1, qb2 |
| 20 GiB <= size <= 280 GiB | qb3, qb4 |

For a matching rule, the router considers only its target aliases. A target is
eligible when qBittorrent is connected and has fewer active downloads than its
configured limit (default 5). It chooses the eligible target with the fewest
active downloads. A full or unreachable target is skipped. When no target is
eligible, the release stays queued and is retried; it is never silently
discarded.

Duplicate webhook deliveries for the same download URL are idempotent.

## Web UI

The single-admin Web UI and webhook service share one HTTP port. Pages are:

- Dashboard: target health, active download counts, and queue summary.
- Downloaders: create, edit, test, and remove qBittorrent aliases and their
  individual active-download limits.
- Rules: create, order, edit, and remove size-to-target mappings.
- Queue and logs: inspect pending, routed, rejected, and failed releases.
- Settings: display and rotate the webhook URL; change the administrator
  password.

The UI is for operating data, not source configuration. The administrator
password is supplied only at deployment time, never committed.

## Persistence and security

SQLite persists settings, downloader definitions, rules, release queue, and
events in a Docker-mounted data directory. qBittorrent passwords are encrypted
before persistence using a deployment-only application secret. The data
directory, logs, `.env`, and all generated configuration are ignored by Git.

The public repository contains source code, Docker deployment files, and safe
example environment values only. It contains no qB endpoints, credentials,
webhook token, SQLite database, or logs.

## API behavior

- `POST /webhook/<token>` validates the JSON payload, deduplicates it, stores
  the release in the queue, and returns a successful queued response.
- `GET /health` returns process health without secrets.
- Authenticated Web UI endpoints manage only the configured resources above.

Invalid payloads, unknown size ranges, and invalid target aliases create a
visible event and return a clear error. qB API failure leaves a queued release
for later retry, with bounded retry backoff and event logging.

## Deployment

Docker Compose mounts a `data/` directory and exposes one configurable HTTP
port. Required deployment secrets are supplied through an untracked `.env`:

- administrator password
- application encryption/session secret

The service starts with no downloader or routing rule. Operators add them in
the Web UI, then copy the generated webhook URL into Autobrr's Webhook Action.

## Verification

Tests cover size boundaries (including exactly 20 GiB), target selection,
full-cap queue retention, duplicate delivery, invalid webhook data, qB failure
retry, and encryption round-tripping. A smoke test verifies login protection,
health output, and a test qB connection against a mocked qB Web API.
