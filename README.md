# Broca Library — کتابخانه بروکا

A Persian-language Telegram educational library bot, primarily for students of
Isfahan University of Medical Sciences. Built with **Telethon** and (from Phase 2)
**SQLite** via the standard-library `sqlite3` module, designed for a persistent
Linux sandbox with a single runtime dependency.

- Required channel: [@BrocaMed](https://t.me/BrocaMed)
- Student status is **self-declared**, never official identity verification.
- Implementation plan & roadmap: [docs/PLAN.md](docs/PLAN.md)

**Status: Phase 1 complete** — project foundation and a working Telethon bot
skeleton. The database layer arrives in Phase 2; full user/admin workflows come
in later phases.

## What works in Phase 1

- Environment-driven configuration with validation and clear startup errors.
- Telethon bot client with a persistent session stored outside the repository.
- Clean startup, `SIGINT`/`SIGTERM` handling, and graceful shutdown.
- Cross-process single-instance lock (no two bots share one session).
- Structured JSON logging (stdout + rotating file) with `Asia/Tehran` timestamps.
- Minimal handlers: `/start`, `/help`, `/membership`, `/library`, `/admin`.
- `--check` mode to validate configuration without connecting to Telegram.

Not implemented yet (later phases): database, membership gating, student
self-declaration, library browsing/delivery, and full admin tools.

## Project structure

```
Broca-lib/
├── broca_bot/
│   ├── __init__.py            # package version
│   ├── __main__.py            # python -m broca_bot
│   ├── main.py                # entrypoint: startup, signals, graceful shutdown
│   ├── config.py              # env-driven Settings + validation
│   ├── logging_config.py      # JSON logging with rotation
│   ├── texts.py               # centralized Persian strings
│   ├── core/
│   │   └── telegram_client.py # Telethon client factory + bot startup
│   ├── handlers/
│   │   ├── start.py           # /start, /help
│   │   ├── membership.py      # /membership + callback (diagnostic)
│   │   ├── library.py         # /library placeholder
│   │   └── admin.py           # /admin status panel (admin-only)
│   ├── services/
│   │   └── membership.py      # channel membership check (testable)
│   ├── repositories/          # SQLite repositories (Phase 2)
│   ├── keyboards/
│   │   └── user.py            # inline keyboard builders
│   └── utils/
│       ├── env_file.py        # stdlib .env loader
│       ├── paths.py           # persistent data-dir layout
│       └── single_instance.py # flock-based single-instance guard
├── tests/                     # pytest suite (no network)
├── docs/PLAN.md               # implementation plan & roadmap
├── requirements.txt           # runtime dependency: Telethon
├── requirements-dev.txt       # pytest, pytest-asyncio, ruff
├── pyproject.toml             # packaging + tool config
├── .env.example               # documented environment variables
├── .gitignore
└── Procfile                   # worker: python -m broca_bot
```

> **Note on `data/` and `documents/`:** the reference layout lists these at the
> repo root, but the project's fixed rules require persistent data to live
> **outside the Git checkout**. They are therefore created under
> `BROCA_DATA_DIR` at runtime (see below), not committed to the repository.

## Requirements

- Python **3.11+**
- A Telegram **bot token** from [@BotFather](https://t.me/BotFather)
- **API_ID / API_HASH** from [my.telegram.org](https://my.telegram.org)
- The bot added to **@BrocaMed as an administrator** (required for the
  membership check to work)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # runtime only
# for development / tests:
pip install -r requirements-dev.txt
# optional: install the package + `broca-bot` console script
pip install -e .
```

## Configuration

Copy the example file and fill in your credentials:

```bash
cp .env.example .env
```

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

## Running

Validate configuration and prepare the data directories without connecting:

```bash
python -m broca_bot --check
```

Start the bot:

```bash
python -m broca_bot
# or, if installed with `pip install -e .`:
broca-bot
```

Stop with `Ctrl-C` (`SIGINT`) or `SIGTERM`; the bot disconnects cleanly and exits
with code `0`. A `Procfile` (`worker: python -m broca_bot`) is included for
process managers that use it. Full deployment hardening (systemd / restart
fallback) is delivered in a later phase.

### Startup & shutdown behavior

- Missing/invalid configuration is reported as one aggregated, human-readable
  error and the process exits with code `2`.
- Authentication/connection failures are logged with actionable guidance and
  exit with code `1` (so a supervisor can restart).
- A `flock`-based lock prevents a second bot process from sharing the same data
  directory / Telegram session.
- Telethon auto-reconnect is enabled; if the connection is lost permanently the
  process exits so a supervisor can restart it.

## Persistent data layout

All state lives under `BROCA_DATA_DIR` (default `~/broca-data`), **outside** the
Git checkout. Startup refuses a data directory inside the repository.

```
$BROCA_DATA_DIR/
├── sessions/broca.session   # Telethon session (persists login across restarts)
├── documents/               # uploaded educational files (later phases)
├── logs/broca.log           # rotating JSON logs
├── bot.lock                 # single-instance lock
└── broca.db                 # SQLite database (Phase 2)
```

## Testing & linting

```bash
python -m pytest -q          # 65 tests, no network required
ruff check broca_bot tests
```

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Inspection & plan | ✅ done |
| 1 | Foundation + working bot skeleton | ✅ done |
| 2 | SQLite database layer & repositories | next |
| 3 | Membership gating + student self-declaration + access policy | planned |
| 4 | Library browsing & document delivery + download stats | planned |
| 5 | Admin tools (documents, categories, users, statistics) | planned |
| 6 | Deployment hardening & backups | planned |
