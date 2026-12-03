# Broca Library — Technical Implementation Plan

Phased delivery. **Phase 0 (plan) and Phase 1 (foundation + working bot skeleton)
are complete.** Each phase is implemented, tested, and reported independently.

> **Revision after Phase 1:** per the Phase 1 request, the package is named
> `broca_bot`, environment variables use the exact names specified
> (`BOT_TOKEN`, `API_ID`, `API_HASH`, `ADMIN_IDS`, `BROCA_CHANNEL_USERNAME`,
> `BROCA_DATA_DIR`, `APP_TIMEZONE`), and the database layer moved to Phase 2.
> The sections below reflect the delivered architecture.

## 1. Fixed configuration (locked)

| Item | Value |
|---|---|
| Project | Broca Library / کتابخانه بروکا |
| User-facing language | Persian (fa) |
| Telegram framework | Telethon (async, bot-token login) |
| Database | SQLite via stdlib `sqlite3` (WAL) — Phase 2 |
| Required channel | `@BrocaMed` — https://t.me/BrocaMed |
| Admin IDs (initial values) | `6094930586`, `163670493` — loaded through `ADMIN_IDS` |
| Python | 3.11+ |
| Hosting | Altare persistent Linux sandbox (Ubuntu 24.04 recommended) |
| App timezone | `Asia/Tehran` |

Student status is **self-declared**; the bot must never describe it as official
identity verification.

## 2. Repository inspection (Phase 0)

- Base commit `d98c398` contained only a stub `README.md` — greenfield.
- Sandbox toolchain: Python 3.11.2, SQLite 3.40.1 (satisfies 3.11+).

## 3. Architecture

Strict inward dependency direction:

```
Telegram (Telethon events)
  → handlers        I/O only: parse updates, render Persian texts/keyboards
  → services        business rules (membership now; access/library/admin later)
  → repositories    parameterized SQL (Phase 2)
  → sqlite3/storage persistent DB + files outside the Git checkout
```

Delivered decisions (SOLID applied pragmatically):

- **SRP** — handlers contain no business rules; the membership service contains
  no Telegram I/O beyond a narrow injected `RequestInvoker` protocol, so it is
  unit-testable without a network.
- **DIP/ISP** — the membership service depends on a small callable protocol, not
  the full Telethon client; `_run` accepts an injected stop event for tests.
- **OCP** — handlers self-register via `register(client, settings)`; new
  handlers/commands extend rather than rewrite existing code.
- All Persian strings live in `broca_bot/texts.py`; no literals in handlers.
- Admin authorization reads `ADMIN_IDS` through `Settings.is_admin` — no IDs are
  hard-coded in handlers.
- Structured logging: stdlib `logging`, JSON-lines formatter, rotating file +
  stdout, timestamps in `APP_TIMEZONE`. No external logging dependency.
- SQLite (Phase 2) will be synchronous and called directly from async handlers;
  if load demands it, wrap with `asyncio.to_thread` at the repository boundary.

## 4. Configuration and secrets (environment variables only)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `BOT_TOKEN` | yes | — | Bot token from @BotFather |
| `API_ID` | yes | — | Telegram API id |
| `API_HASH` | yes | — | Telegram API hash |
| `ADMIN_IDS` | no | `6094930586,163670493` | Comma-separated admin Telegram IDs |
| `BROCA_CHANNEL_USERNAME` | no | `@BrocaMed` | Required channel username |
| `BROCA_DATA_DIR` | no | `~/broca-data` | Persistent root; must be outside the checkout |
| `APP_TIMEZONE` | no | `Asia/Tehran` | IANA timezone for log timestamps |
| `LOG_LEVEL` | no | `INFO` | Logging level |

- Frozen `Settings` dataclass in `broca_bot/config.py`, validated at startup with
  one aggregated, human-readable `ConfigError`.
- A stdlib-only `.env` loader supports local development; real environment
  variables always win. No dotenv dependency.
- Secrets never enter the repository, logs, or test fixtures.

## 5. Persistent data layout (outside the Git checkout)

```
$BROCA_DATA_DIR/                  # default ~/broca-data
├── broca.db                      # SQLite (Phase 2)
├── sessions/broca.session        # Telethon session (persists login)
├── documents/                    # uploaded files; DB stores relative paths
├── logs/broca.log                # rotating JSON logs
└── bot.lock                      # single-instance flock
```

- Startup refuses a `BROCA_DATA_DIR` that resolves inside the repository.
- A `flock`-based lock prevents multiple simultaneous bot processes/clients.
- Document files (later phases) get generated safe names; original filename is
  metadata; no user input reaches a path, so traversal is impossible.

## 6. Database schema (Phase 2)

`schema.sql` versioned with `PRAGMA user_version`; foreign keys ON, WAL journal;
all SQL parameterized. Tables: `users` (self-declared `student_status`),
`categories` (adjacency list), `documents` (`access_level` public/restricted,
soft-delete, relative `file_path`), `downloads` (append-only stats log).

## 7. Access policy (Phase 3) — single source of truth

Decision order for ordinary users: banned → not a channel member → student
status unknown → student (full library) / other (public only). Membership
results cached briefly; access re-checked at document send time; wording always
"self-declared", never "verified".

## 8. Delivered project structure (Phase 1)

```
broca_bot/
├── __init__.py / __main__.py / main.py
├── config.py / logging_config.py / texts.py
├── core/telegram_client.py
├── handlers/{start,membership,library,admin}.py
├── services/membership.py
├── repositories/            # empty until Phase 2
├── keyboards/user.py
└── utils/{env_file,paths,single_instance}.py
tests/                       # 65 tests, no network
requirements.txt / requirements-dev.txt / pyproject.toml
.env.example / .gitignore / Procfile / README.md / docs/PLAN.md
```

`data/` and `documents/` from the reference layout are realized under
`BROCA_DATA_DIR` outside the checkout (persistence rule), not in the repository.

## 9. Phases

| Phase | Scope | Status |
|---|---|---|
| **0** | Inspection + plan | ✅ done |
| **1** | Foundation + working Telethon bot skeleton (config, logging, client, startup/shutdown, single-instance, minimal handlers, tests) | ✅ done |
| **2** | SQLite database layer: schema, connection, repositories, storage service | next |
| **3** | Membership gating + student self-declaration + access policy | planned |
| **4** | Library browsing & document delivery + download stats | planned |
| **5** | Admin tools: documents, categories, users, statistics | planned |
| **6** | Deployment hardening: systemd/restart fallback, backups, final audit | planned |

Out of scope unless requested: payments, real identity verification, non-SQLite
stores, web UI, languages beyond Persian.

## 10. Deployment — Altare persistent sandbox (Phase 6)

- All state in `BROCA_DATA_DIR` outside the checkout; session/DB/documents
  survive restarts and crashes.
- Primary: systemd service (`Restart=always`); fallback: supervised restart loop.
- `Procfile` (`worker: python -m broca_bot`) already present for process managers.
- Backup = copy `BROCA_DATA_DIR`.

## 11. Testing strategy

- `pytest` + `pytest-asyncio`; no network, no real Telegram calls.
- Config/validation, `.env` parsing, paths, single-instance lock, logging,
  membership service (mocked invoker), handlers (fake client/event), and startup
  /graceful-shutdown (fake client + injected stop event / real signal).
- Per-phase manual smoke checklist with real credentials kept in deployment docs.

## 12. Dependencies (minimal)

- Runtime: `telethon` (1.x) — the only runtime dependency.
- Dev: `pytest`, `pytest-asyncio`, `ruff`.
- Everything else is Python standard library.

## 13. Open points / prerequisites

1. Real `BOT_TOKEN`, `API_ID`, `API_HASH` must be supplied via environment to run
   against Telegram. Phase 1 was demonstrated offline (`--check` + a stub-client
   startup/shutdown run); a live login is verified on the target host.
2. The bot must be added to `@BrocaMed` **as an administrator** so Telethon
   `GetParticipantRequest` membership checks work.
3. Exact persistent mount path on Altare: default `~/broca-data`; override with
   `BROCA_DATA_DIR` if the platform exposes a specific volume.
