# Broca Library — کتابخانه بروکا

A Persian-language Telegram educational library bot, primarily for students of
Isfahan University of Medical Sciences. Built with **Telethon** and **SQLite**
via the standard-library `sqlite3` module (no ORM), designed for a persistent
Linux sandbox with a single runtime dependency.

- Required channel: [@BrocaMed](https://t.me/BrocaMed)
- Student status is **self-declared**, never official identity verification.
- Implementation plan & roadmap: [docs/PLAN.md](docs/PLAN.md)

**Status: Phase 3 complete** — foundation, bot skeleton, SQLite data layer, and
user onboarding (registration, mandatory channel membership, self-declared
student status). Library delivery and full admin workflows arrive next.

## What works

**Phase 1 — foundation & bot skeleton**
- Environment-driven configuration with validation and clear startup errors.
- Telethon bot client with a persistent session stored outside the repository.
- Clean startup, `SIGINT`/`SIGTERM` handling, graceful shutdown.
- Cross-process single-instance lock; structured JSON logging (`Asia/Tehran`).
- Minimal handlers: `/start`, `/help`, `/membership`, `/library`, `/admin`.
- `--check` mode to validate configuration without connecting to Telegram.

**Phase 2 — SQLite data layer**
- Automatic schema initialization on a fresh install (no manual SQL).
- Six tables: `users`, `categories`, `documents`, `downloads`, `admin_actions`,
  `bot_settings`, with foreign keys, CHECK constraints, and indexes.
- Focused repositories (no ORM) returning frozen dataclasses.
- WAL mode, `foreign_keys`, and `busy_timeout`; connection-per-transaction with
  serialized writes (`BEGIN IMMEDIATE`) — safe for concurrent async handlers.
- Hierarchical categories, access-level filtering, and atomic download tracking.

**Phase 3 — user onboarding & access gate**
- `/start` identifies the user, creates/refreshes their record (`last_seen_at`),
  then routes: **banned → blocked**, **not a member → mandatory join screen**,
  **unverifiable membership → fail-closed retry**, **member with unknown status →
  student question**, **answered → ready** with the right access level.
- Reusable membership service using Telethon `GetParticipantRequest`; distinguishes
  membership from API/network errors and **fails closed**; never trusts a stored
  value; handles left/kicked/restricted users, `FloodWaitError`, and RPC errors.
- Self-declared student status saved to SQLite (`is_isfahan_student`); answered
  users are never re-asked; the setter is reusable for admin overrides.
- Membership recheck callback; `/library` is gated by the same onboarding flow.
- The `/admin` panel stays accessible to configured admins even without onboarding.

Not implemented yet: library browsing/delivery and full admin tools.

> **Telegram setup:** add the bot as an **administrator of @BrocaMed** so it can
> verify membership. No extra admin permissions (posting, deleting, etc.) are
> needed — admin status alone is sufficient for the participant lookup.

## Project structure

```
Broca-lib/
├── broca_bot/
│   ├── __init__.py  __main__.py  main.py
│   ├── config.py  logging_config.py  texts.py
│   ├── core/telegram_client.py
│   ├── handlers/{start,onboarding,membership,library,admin}.py
│   ├── services/{membership,onboarding}.py
│   ├── repositories/
│   │   ├── database.py         # engine: connections, WAL, transactions, init
│   │   ├── schema.py           # idempotent DDL + schema version
│   │   ├── models.py           # frozen row dataclasses
│   │   ├── errors.py           # domain exceptions + error translation
│   │   ├── users.py  categories.py  documents.py
│   │   ├── downloads.py  admin_actions.py  bot_settings.py
│   │   └── __init__.py         # Repositories container / factory
│   ├── keyboards/user.py
│   └── utils/{env_file,paths,single_instance,timestamps}.py
├── tests/                      # 151 tests, no network
├── docs/PLAN.md
├── requirements.txt  requirements-dev.txt  pyproject.toml
├── .env.example  .gitignore  Procfile
```

> Persistent data (`database/`, `documents/`, etc.) lives **outside** the Git
> checkout under `BROCA_DATA_DIR`, per the project's fixed rules.

## Requirements

- Python **3.11+**
- A Telegram **bot token** from [@BotFather](https://t.me/BotFather)
- **API_ID / API_HASH** from [my.telegram.org](https://my.telegram.org)
- The bot added to **@BrocaMed as an administrator** (for membership checks)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # runtime only (Telethon)
pip install -r requirements-dev.txt      # tests + lint (optional)
pip install -e .                         # optional: `broca-bot` console script
cp .env.example .env                     # then fill in credentials
```

## Configuration

Real environment variables always take precedence over `.env` values. Never
commit a real `.env` file.

| Variable | Required | Default | Description |
|---|---|---|---|
| `BOT_TOKEN` | yes | — | Bot token from @BotFather |
| `API_ID` | yes | — | Telegram API id (my.telegram.org) |
| `API_HASH` | yes | — | Telegram API hash (my.telegram.org) |
| `ADMIN_IDS` | no | `6094930586,163670493` | Comma-separated admin Telegram IDs |
| `BROCA_CHANNEL_USERNAME` | no | `@BrocaMed` | Channel users must join |
| `BROCA_DATA_DIR` | no | `~/broca-data` | Persistent root; must be outside the checkout |
| `APP_TIMEZONE` | no | `Asia/Tehran` | IANA timezone for log timestamps |
| `LOG_LEVEL` | no | `INFO` | DEBUG / INFO / WARNING / ERROR / CRITICAL |

For production, set `BROCA_DATA_DIR=/var/lib/broca` (the recommended location).

## Running

```bash
python -m broca_bot --check   # validate config + initialize DB, no Telegram connection
python -m broca_bot           # start the bot
broca-bot                     # same, if installed with `pip install -e .`
```

On startup the database schema is created automatically if missing. Stop with
`Ctrl-C` or `SIGTERM` for a clean shutdown (exit `0`). A `Procfile`
(`worker: python -m broca_bot`) is included for process managers.

## Database layer

- **Engine** (`repositories/database.py`): a fresh connection per operation — no
  connection is shared across handlers/threads. WAL for concurrent readers,
  `BEGIN IMMEDIATE` + `busy_timeout` for serialized writes, `foreign_keys` on
  every connection. Repositories are synchronous; async callers run them via
  `asyncio.to_thread` so the event loop is never blocked.
- **Repositories**: `Users`, `Categories`, `Documents`, `Downloads`,
  `AdminActions`, `BotSettings`. All SQL is parameterized; business rules live
  here, not in Telegram handlers.
- **Access levels**: `public` (everyone) and `isfahan_students` (self-declared
  students). `Documents.list_accessible(...)` enforces the filter.
- **Material types**: `lecture_notes`, `book`, `summary`, `review`, `other`.
- **Download tracking**: `Downloads.record_download(...)` inserts a log row and
  increments the document counter in a single atomic transaction.

## Persistent data layout

All state lives under `BROCA_DATA_DIR`, **outside** the Git checkout. Startup
refuses a data directory inside the repository.

```
$BROCA_DATA_DIR/              # recommended production root: /var/lib/broca
├── database/broca.sqlite3    # SQLite (WAL) + -wal / -shm sidecars
├── documents/                # uploaded educational files
├── temporary/                # scratch space for uploads
├── sessions/broca.session    # Telethon session (persists login)
├── backups/                  # database backups
├── logs/broca.log            # rotating JSON logs
└── bot.lock                  # single-instance lock
```

## Testing & linting

```bash
python -m pytest -q           # 151 tests, no network required
ruff check broca_bot tests
```

Database tests cover initialization, user creation, duplicate Telegram IDs,
category hierarchy (incl. cycle prevention), document insertion, access-level
filtering, download tracking, and concurrent writes. Onboarding tests cover every
branch (banned, join, fail-closed, ask, ready), membership error handling, the
student-answer callbacks, admin bypass, and the library gate.

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Inspection & plan | ✅ done |
| 1 | Foundation + working bot skeleton | ✅ done |
| 2 | SQLite database layer & repositories | ✅ done |
| 3 | Membership gating + student self-declaration + access policy | ✅ done |
| 4 | Library browsing & document delivery + download stats | next |
| 5 | Admin tools (documents, categories, users, statistics) | planned |
| 6 | Deployment hardening & backups | planned |
