# Broca Library — Technical Implementation Plan

**Phase 0 deliverable.** Planning only — no bot code has been implemented yet.
Each subsequent phase is implemented, tested, and reported independently.

## 1. Fixed configuration (locked)

| Item | Value |
|---|---|
| Project | Broca Library / کتابخانه بروکا |
| User-facing language | Persian (fa) |
| Telegram framework | Telethon (async, bot-token login) |
| Database | SQLite via stdlib `sqlite3` (WAL mode) |
| Required channel | `@BrocaMed` — https://t.me/BrocaMed |
| Admin IDs (initial values) | `6094930586`, `163670493` — loaded through `ADMIN_IDS` configuration |
| Python | 3.11+ |
| Hosting | Altare persistent Linux sandbox (Ubuntu 24.04 recommended) |
| Audience | Students of Isfahan University of Medical Sciences + public readers |

Student status is **self-declared**. The bot must never describe this answer as
official identity verification.

## 2. Phase 0 — repository inspection findings

- Repository at base commit `d98c398` contains only `README.md` (`# Broca-lib`).
  Greenfield: no existing architecture, dependencies, tests, or ignore rules.
- Sandbox toolchain: Python 3.11.2, SQLite 3.40.1 — satisfies Python 3.11+.
  (Ubuntu 24.04 ships Python 3.12, also compatible.)
- Nothing existing to preserve; all structure below is new.

## 3. Architecture

Strict inward dependency direction:

```
Telegram (Telethon events)
  → bot/handlers      I/O only: parse updates, render Persian texts/keyboards
  → services          business rules: access policy, onboarding, library, admin, stats
  → db/repositories   parameterized SQL, row ↔ dataclass mapping
  → sqlite3 / storage persistent DB + files outside the Git checkout
```

Key decisions (SOLID applied pragmatically, no ceremony):

- **SRP** — handlers contain no SQL and no business rules; services contain no
  Telegram I/O. The Telegram boundary is a narrow `TelegramGateway` protocol so
  services (e.g. membership checks) are unit-testable without a network.
- **DIP where useful** — services receive repositories and the gateway via
  constructor injection. `typing.Protocol` only at the Telegram boundary; no
  framework-wide abstraction layers.
- **OCP** — access levels are an enum + policy table; handlers are registered
  through small registration functions, so new levels/handlers extend rather
  than rewrite existing code.
- **LSP/ISP** — repository and gateway protocols stay small and substitutable
  (real Telethon adapter vs. test doubles).
- SQLite operations are synchronous and sub-millisecond at this scale;
  repositories stay sync and are called directly from async handlers. If load
  ever demands it, wrap calls with `asyncio.to_thread` at the repository
  boundary — a documented escape hatch, not built now.
- All Persian user-facing strings live in `bot/texts.py`; no string literals
  scattered across handlers.
- One central gate (`bot/guards.py`) wraps ordinary-user handlers:
  **ban → channel membership → onboarding → access**. Admin handlers use a
  separate `require_admin` guard reading `ADMIN_IDS` from configuration.
- Multi-step admin flows (document upload wizard) use Telethon `conversation`.
- Structured logging: stdlib `logging` with a JSON-lines formatter, rotating
  file handler + stdout. No external logging dependency.

## 4. Configuration and secrets (environment variables only)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `BROCA_API_ID` | yes | — | Telegram API id |
| `BROCA_API_HASH` | yes | — | Telegram API hash |
| `BROCA_BOT_TOKEN` | yes | — | Bot token |
| `BROCA_ADMIN_IDS` | no | `6094930586,163670493` | Comma-separated admin Telegram IDs |
| `BROCA_DATA_DIR` | no | `~/broca-data` | Persistent root; must resolve outside the checkout |
| `BROCA_CHANNEL` | no | `BrocaMed` | Required channel username |
| `BROCA_LOG_LEVEL` | no | `INFO` | Logging level |

- Frozen `Settings` dataclass in `broca/config.py`; validated at startup
  (fail fast with a clear error). Admin IDs are never hard-coded in handlers.
- `.env.example` documents the variables; `.env` is git-ignored. No dotenv
  dependency: systemd `EnvironmentFile=` or shell exports feed the process.
- Secrets never enter the repository, logs, or test fixtures.

## 5. Persistent data layout (outside the Git checkout)

```
$BROCA_DATA_DIR/                  # default ~/broca-data
├── broca.db                      # SQLite (+ -wal / -shm sidecars)
├── sessions/broca.session        # Telethon session (persists login)
├── documents/<yy>/<uuid><ext>    # uploaded files; DB stores the relative path
└── logs/broca.log                # rotating log file
```

- Startup refuses to run if `BROCA_DATA_DIR` resolves inside the repository.
- Stored files get generated safe names (`uuid` + original extension); the
  original filename is metadata in SQLite. No user input ever reaches a path,
  so traversal is impossible by construction.
- Document metadata and **relative** file paths live in SQLite; absolute paths
  are resolved only at the storage boundary.

## 6. Initial database schema

`broca/db/schema.sql`, versioned with `PRAGMA user_version`; foreign keys ON,
WAL journal. All SQL parameterized.

```sql
users(
  id INTEGER PRIMARY KEY,
  telegram_id INTEGER NOT NULL UNIQUE,
  username TEXT, first_name TEXT,
  student_status TEXT NOT NULL DEFAULT 'unknown'
    CHECK (student_status IN ('unknown', 'student', 'other')),
  is_banned INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL      -- UTC ISO-8601
)

categories(
  id INTEGER PRIMARY KEY,
  parent_id INTEGER REFERENCES categories(id),           -- adjacency list
  name TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
)

documents(
  id INTEGER PRIMARY KEY,
  category_id INTEGER NOT NULL REFERENCES categories(id),
  title TEXT NOT NULL, description TEXT,
  file_path TEXT NOT NULL,              -- relative to $BROCA_DATA_DIR/documents
  original_filename TEXT NOT NULL,
  file_size INTEGER NOT NULL, mime_type TEXT,
  access_level TEXT NOT NULL DEFAULT 'restricted'
    CHECK (access_level IN ('public', 'restricted')),
  is_active INTEGER NOT NULL DEFAULT 1,
  uploaded_by INTEGER,                  -- admin telegram_id
  created_at TEXT NOT NULL
)

downloads(
  id INTEGER PRIMARY KEY,
  document_id INTEGER NOT NULL REFERENCES documents(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL              -- append-only event log for stats
)
```

Rules enforced in services: a category can be hard-deleted only when empty
(otherwise deactivate); document removal is soft-deactivation by default with
an optional admin file purge. Two access levels match the spec exactly:
`public` (summaries/review for everyone) and `restricted` (original lecture
notes/books, students only).

## 7. Access policy — single source of truth (`services/access.py`)

Decision order for ordinary users:

1. Banned → deny with a Persian notice.
2. Not a member of `@BrocaMed` → join prompt (https://t.me/BrocaMed) + re-check button.
3. `student_status = unknown` → ask the self-declaration question
   (inline buttons: student of Isfahan University of Medical Sciences / other).
4. `student` → full library.
5. `other` → public documents only.

- Membership results cached in memory per user (~5 min) to limit API calls;
  the re-check button forces a refresh.
- Access is re-checked at document **send time**, not only at menu render.
- Wording everywhere: self-declared status, never "verified".

## 8. Target project structure

Files appear phase by phase; this is the agreed end-state layout.

```
Broca-lib/
├── pyproject.toml              # metadata, deps, pytest/ruff config
├── README.md
├── .gitignore                  # .env, sessions, data dirs, caches, venv
├── .env.example
├── docs/
│   └── PLAN.md                 # this document
├── broca/
│   ├── __init__.py
│   ├── __main__.py             # entrypoint: python -m broca
│   ├── config.py               # frozen Settings from env; ADMIN_IDS parsing
│   ├── logging_setup.py        # JSON-lines logging, rotation
│   ├── errors.py               # domain exceptions
│   ├── db/
│   │   ├── __init__.py
│   │   ├── connection.py       # sqlite3 factory: WAL, FK, row factory
│   │   ├── schema.sql
│   │   └── repositories/
│   │       ├── __init__.py
│   │       ├── users.py
│   │       ├── categories.py
│   │       ├── documents.py
│   │       └── downloads.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── access.py           # the access policy (core business rule)
│   │   ├── membership.py       # channel check via gateway + cache
│   │   ├── onboarding.py       # self-declaration flow
│   │   ├── library.py          # browsing/search logic
│   │   ├── admin.py            # admin operations
│   │   └── stats.py            # user/download statistics
│   ├── storage/
│   │   ├── __init__.py
│   │   └── files.py            # persistent document store, relative paths
│   └── bot/
│       ├── __init__.py
│       ├── client.py           # Telethon factory; session under data dir
│       ├── gateway.py          # narrow Telegram protocol + Telethon adapter
│       ├── guards.py           # central gate; require_admin
│       ├── texts.py            # all Persian strings
│       ├── keyboards.py        # Persian inline/reply keyboards
│       └── handlers/
│           ├── __init__.py     # handler registration
│           ├── start.py        # /start + onboarding
│           ├── browse.py       # category navigation, document lists
│           ├── download.py     # delivery + download stats
│           └── admin/
│               ├── __init__.py
│               ├── categories.py
│               ├── documents.py  # upload wizard, deactivate/delete
│               ├── users.py      # search, ban/unban
│               └── stats.py
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   ├── test_access.py
│   ├── test_repositories.py
│   ├── test_storage.py
│   └── test_handlers/
└── deploy/
    ├── broca.service           # systemd unit, Restart=always
    ├── run.sh                  # supervised-loop fallback (no systemd)
    └── README.md               # Altare deployment + backup notes
```

## 9. Phases

Each phase: inspect → implement only that scope → run tests → fix → report
files → note unresolved issues.

| Phase | Scope | Acceptance criteria |
|---|---|---|
| **0** | Inspection + this plan | Plan agreed |
| **1** | Foundation: `pyproject.toml`, config, logging, data-dir guard, SQLite bootstrap + schema + repositories, storage service, `.gitignore`, `.env.example`, unit tests | `python -m broca --check` validates config and initializes DB; tests green; no Telegram code yet |
| **2** | Bot core + onboarding: Telethon client with persistent session, `/start`, central guards, `@BrocaMed` membership check, student self-declaration, ban gate, Persian texts/keyboards | Mocked handler/policy tests green; manual smoke test with real token documented |
| **3** | Library UX: hierarchical category browsing, document lists, access enforcement at delivery, file sending from persistent storage, download-stat recording | Policy + browsing-flow tests green |
| **4** | Admin: `/admin` menu, category CRUD, upload wizard (PDF + readable files), deactivate/delete, access-level management, user search/ban/unban, user & download statistics | Service tests + wizard tests green |
| **5** | Hardening + deployment: systemd unit and restart fallback, log rotation, backup procedure, README (fa/en), final audit | Restart/persistence checklist passes on the sandbox |

Explicitly out of scope unless requested later: payments, real identity
verification, non-SQLite stores, web UI, languages beyond Persian.

## 10. Deployment — Altare persistent sandbox

- A venv inside the checkout is fine (recreatable); **all state** lives in
  `BROCA_DATA_DIR` outside the checkout: DB, session, documents, logs.
- Primary: systemd service `deploy/broca.service` — `Restart=always`,
  `RestartSec=5`, `EnvironmentFile=` stored outside the repo.
- Fallback where systemd is unavailable: `deploy/run.sh` supervised loop with
  backoff and log redirection; tmux/nohup usage documented.
- Persistent session file → no re-login after restarts; WAL DB and uploaded
  documents survive restarts and crashes.
- Backup = copy `BROCA_DATA_DIR` (procedure documented in Phase 5).

## 11. Testing strategy

- `pytest` (+ `pytest-asyncio` for async handlers). No network, no real
  Telegram calls in automated tests.
- Repositories: real SQLite in `tmp_path`. Access policy: full truth-table
  tests. Storage: path-safety tests. Handlers: fake event/client doubles
  implementing the narrow protocols; membership gateway mocked.
- Per-phase manual smoke checklist (real token) kept in `deploy/README.md`;
  secrets never committed.

## 12. Dependencies (minimal)

- Runtime: `telethon` (1.x) — the only runtime dependency.
- Dev: `pytest`, `pytest-asyncio`; optional `ruff` for lint/format.
- Everything else is Python standard library.

## 13. Open points / prerequisites (not blockers for Phase 1)

1. `BROCA_API_ID`, `BROCA_API_HASH`, `BROCA_BOT_TOKEN` must be supplied via
   environment before Phase 2 runtime; Phase 1 needs no secrets.
2. The bot must be added to `@BrocaMed` (as admin) so Telethon
   `GetParticipantRequest` membership checks work — an operational step for
   the channel owner.
3. Exact persistent mount path on Altare: default `~/broca-data`; override
   with `BROCA_DATA_DIR` if the platform exposes a specific volume.
4. Phase boundaries above are proposals and can be adjusted on request.
