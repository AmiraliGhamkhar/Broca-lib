# Broca Library — Technical Implementation Plan

Phases 0–8 cover the bot, SQLite data layer, onboarding, library and admin
panel. Phase 9 adds the engineering/security audit and fixes documented in
[docs/AUDIT.md](AUDIT.md). The automated tests run offline; live deployment and
Telegram checks are still required.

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
| Admin IDs | Explicit `ADMIN_IDS` environment setting; no default accounts |
| Python | 3.11+ |
| Hosting | Altare persistent Linux sandbox (Ubuntu 24.04 recommended) |
| App timezone | `Asia/Tehran` |

Student status is **self-declared**; the bot must never describe it as official
identity verification.

## 2. Repository inspection (Phase 0)

- Base commit `d98c398` contained only a stub `README.md` — greenfield.
- Sandbox toolchain: Python 3.11.2, SQLite 3.40.1 (satisfies 3.11+).

## 3. Architecture

The primary dependency flow is:

```
Telegram (Telethon events)
  → handlers        transport checks, parse updates, render texts/keyboards
  → services        membership, library, admin and storage rules
  → repositories    SQLite access with bound values
  → sqlite3/files   persistent data outside the Git checkout
```

Delivered decisions (SOLID applied pragmatically):

- **SRP** — handlers manage transport checks and presentation while services
  centralize most business rules. Membership uses a narrow injected
  `RequestInvoker` protocol, so its decisions are testable without a network.
- **DIP/ISP** — the membership service depends on a small callable protocol, not
  the full Telethon client; `_run` accepts an injected stop event for tests.
- **OCP** — handlers self-register via `register(client, settings)`; new
  handlers/commands extend rather than rewrite existing code.
- Persian copy is centralized primarily in `broca_bot/texts.py`.
- Admin authorization reads `ADMIN_IDS` through `Settings.is_admin` — no IDs are
  hard-coded in handlers.
- Structured logging: stdlib `logging`, JSON-lines formatter, rotating file +
  stdout, timestamps in `APP_TIMEZONE`. No external logging dependency.
- SQLite repositories are synchronous; async services usually offload database
  work with `asyncio.to_thread`. Some local filesystem and filtering work remains
  synchronous; see the audit's scaling notes.

## 4. Configuration and secrets (environment variables only)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `BOT_TOKEN` | yes | — | Bot token from @BotFather |
| `API_ID` | yes | — | Telegram API id |
| `API_HASH` | yes | — | Telegram API hash |
| `ADMIN_IDS` | yes | — | Comma-separated admin Telegram IDs |
| `BROCA_CHANNEL_USERNAME` | no | `@BrocaMed` | Required channel username |
| `BROCA_DATA_DIR` | no | `~/broca-data` | Persistent root; must be outside the checkout |
| `APP_TIMEZONE` | no | `Asia/Tehran` | IANA timezone for log timestamps |
| `LOG_LEVEL` | no | `INFO` | Logging level |
| `BROCA_MAX_UPLOAD_MB` | no | `50` | Upload limit, 1–2000 MB |

- Frozen `Settings` dataclass in `broca_bot/config.py`, validated at startup with
  one aggregated, human-readable `ConfigError`.
- A stdlib-only `.env` loader supports local development; real environment
  variables always win. No dotenv dependency.
- Do not commit real secrets; the example and tests use placeholders. Token and
  API hash are omitted from `Settings` representations. Protect `.env`, logs,
  session files, and backups with appropriate host access controls.

## 5. Persistent data layout (outside the Git checkout)

```
$BROCA_DATA_DIR/                  # default ~/broca-data; production: /var/lib/broca
├── database/broca.sqlite3        # SQLite (WAL) + -wal / -shm sidecars
├── documents/                    # uploaded files; DB stores relative paths
├── temporary/                    # scratch space for uploads
├── sessions/broca.session        # Telethon session (persists login)
├── backups/                      # database backups
├── logs/broca.log                # rotating JSON logs
└── bot.lock                      # single-instance flock
```

- When a Git checkout is detected, startup refuses a `BROCA_DATA_DIR` that
  resolves inside it.
- A `flock`-based lock prevents multiple simultaneous bot processes/clients.
- Document files receive generated safe names; the original filename is display
  metadata. The resolver rejects absolute, escaping and missing paths.

## 6. Database schema (Phases 2, 5, 6 & 7 — delivered)

Implemented in `broca_bot/repositories/` (stdlib `sqlite3`, no ORM). Idempotent
DDL in `schema.py`, versioned with `PRAGMA user_version` (currently **4**); foreign
keys ON, WAL journal, `busy_timeout`; SQL values are bound parameters. Dynamic
column names and time-window expressions come from code-owned constants. Migrations
run in `Database.initialize` (v2 adds `documents.content_hash`; v3 adds
`user_notes` and audit/listing indexes; v4 adds the activity/aggregation
indexes for Phase 7). Seven tables:

- `users` — `telegram_id` unique; self-declared `is_isfahan_student`
  (NULL = unknown / 1 = student / 0 = other); ban fields; timestamps.
- `categories` — adjacency list via `parent_id`; cycle/self-parent guards.
- `documents` — `material_type` (lecture_notes/book/summary/review/other),
  `access_level` (public/isfahan_students), relative `stored_file_path`,
  `content_hash` (SHA-256, duplicate detection), `download_count`, soft-delete
  `is_active`.
- `downloads` — append-only log; counter bumped atomically with each insert.
- `admin_actions` — append-only audit log (Phase 6 renders it; action names are
  stable).
- `bot_settings` — key/value store.
- `user_notes` (v3) — one free-text administrator note per user.

Concurrency: a fresh connection per operation (never shared across handlers or
threads), `BEGIN IMMEDIATE` for serialized writes, WAL for concurrent readers.
Repositories are synchronous; async callers use `asyncio.to_thread`.

## 7. Access policy (Phase 3 — delivered)

Single source of truth: `services/onboarding.py` (`OnboardingService`). Decision
order for ordinary users: **banned → blocked**; **membership unverifiable →
fail-closed retry**; **not a channel member → mandatory join screen**; **member
with unknown status → student question**; **answered → ready** (student = full
library, other = public only).

- Membership is checked **live** every time via `services/membership.py`
  (Telethon `GetParticipantRequest`); never trusted from a stored value. Left /
  kicked / restricted participants are non-members; API/network errors (incl.
  `FloodWaitError`) yield `UNVERIFIABLE` and fail closed.
- Student status is self-declared, saved to `users.is_isfahan_student`; answered
  users are not re-asked; `set_student_status` is reusable for admin overrides.
- The `/admin` panel bypasses onboarding for configured `ADMIN_IDS`.
- Wording is always "self-declared", never "verified".

## 8. Library browsing & delivery (Phase 4 — delivered)

`services/library.py` (`LibraryService`) resolves navigation state from SQLite
only; `services/storage.py` (`DocumentStorage`) safely resolves stored files;
`handlers/library.py` parses compact callbacks and renders results;
`keyboards/library.py` builds the inline buttons.

- **Dynamic categories**: the tree comes entirely from `categories` (roots via
  `parent_id IS NULL`, children via `parent_id`). No semester/subject/course names
  are hard-coded. Subtree document counts are computed per category from the
  access-filtered document set.
- **Navigation**: کتابخانه → دسته‌بندی → ترم → درس → جزوات → انتخاب فایل → ارسال
  فایل. Back (to parent), home, and independent pagination for subcategories
  (`CATEGORIES_PER_PAGE = 6`) and documents (`DOCUMENTS_PER_PAGE = 5`). Callback
  data is compact: `broca:lib:home[:<cat_page>]`,
  `broca:lib:cat:<id>:<doc_page>:<cat_page>`, `broca:lib:doc:<id>` — no paths,
  titles or storage identifiers, so nothing sensitive can be read off a button.
- **Access filtering**: listings use `Documents.list_accessible(is_isfahan_student)`
  so restricted (`isfahan_students`) and inactive documents never appear for
  users without access; counts use the same filtered set.
- **Server-side validation on every document request**: `request_document` re-runs
  the full onboarding gate (registration → ban → **live** membership → student
  status) via `OnboardingService.recheck`, then checks `is_active` and
  `access_level`. Forged callback data / document IDs, inactive files, banned /
  non-member / unverifiable users, and post-downgrade access are all rejected.
  Library entry, category navigation and delivery all recheck live membership,
  bans and status; delivery also validates the category chain and file state.
- **Delivery**: Telethon `send_file` from the persistent `documents/` directory
  using the stored relative path; `DocumentStorage.resolve` rejects traversal and
  missing files. The original `file_name` is shown (never the internal path).
  Successful sends are recorded via `Downloads.record_download`.

## 9. Document upload & file management (Phase 5 — delivered)

`services/admin_upload.py` (`AdminUploadService`) runs the per-admin upload state
machine; `services/admin_documents.py` (`AdminDocumentService`) handles listing,
editing, (de)activation, and deletion; `services/file_validation.py` enforces
format rules; `services/storage.py` (`DocumentStorage`) does atomic staging/commit
and safe deletion; `handlers/admin_files.py` is the thin callback/message router.

- **Workflow**: select category → send file → title → optional description →
  material type → access level → confirm → persist. Sessions are in memory; an
  interrupted upload is restarted, and abandoned staged files are cleaned up.
- **Telethon-native storage**: the handler downloads the uploaded document to a
  staging path in `temporary/`, the service validates the bytes, and on confirm the
  file is moved atomically (`os.replace`) into `documents/` under a unique opaque
  name. Only the relative path is stored in SQLite — no Bot API `file_id` reliance,
  no files in the Git checkout, no temporary file used as permanent storage.
- **Validation**: extension whitelist (PDF/DOC/DOCX/PPT/PPTX/TXT, extensible via the
  `UPLOAD_FORMATS` registry), MIME checks, basic magic-byte content sniffing,
  configurable size limit (`BROCA_MAX_UPLOAD_MB`), safe display
  filenames, path-traversal protection, SHA-256 duplicate detection
  (`documents.content_hash`), and disk-space (`ENOSPC`) error handling.
- **Management**: edit title/description (text-input session), change category /
  material type / access level (validated callbacks), deactivate/reactivate (soft
  delete by default), and permanent deletion through a confirmation screen
  (removes the row and attempts file cleanup). Mutations attempt a separate
  best-effort `admin_actions` write; cleanup and audit failures are logged.
- **Authorization**: every admin callback and message re-checks `Settings.is_admin`;
  services re-validate document/category existence and enum values server-side.
- **Schema v2**: adds `documents.content_hash` (+ index) via a non-destructive
  in-place migration in `Database.initialize` (legacy v1 databases are upgraded
  automatically; existing rows are preserved).

## 9b. Telegram admin panel (Phase 6 — delivered)

Everything runs inside Telegram; there is no web dashboard. Operator manual:
**`docs/ADMIN.md`**.

- **Authorization.** `handlers/admin_core.py::AdminPresenter` checks
  `Settings.is_admin` on *every* `broca:adm:*` callback and every admin message
  before dispatch, and administrative data reads and mutations recheck
  `require_admin` in the service (`services/admin_common.py`). Hidden buttons
  are never the boundary: non-admin callbacks get an alert and mutate nothing;
  non-admin free text is ignored and panel-opening commands are rejected. Route
  arguments are typed (`ints=(...)`) so a forged
  `broca:adm:cat:abc` never reaches a handler.
- **Maintainable state.** One `PromptManager` holds every multi-step free-text
  prompt per admin (tagged by kind, 30-minute TTL, cleared by navigation and by
  opening the panel), and one declarative `AdminRouter` maps
  `action → handler` with literal/placeholder segments. The normal UI shows
  confirmation screens for category deactivation, permanent deletion, and
  ban/unban; document deactivation and access overrides can be immediate. Except
  for bans, confirmation callbacks are not bound to a pending server-side nonce.
- **Categories** (`services/admin_categories.py`): browse as an indented tree,
  create roots or nested nodes, rename, describe, reorder, move (repository
  rejects self-parents/cycles; the picker hides the moving subtree), deactivate
  (confirmed; documents preserved), and hard-delete only empty subtrees —
  categories containing documents (active **or** inactive) or children are
  refused, including via forged confirmations.
- **Documents** (`services/admin_documents.py`): filterable browser
  (all/active/inactive/missing-file), paginated title & description search,
  restore queue, metadata edits (title, description, category, material type, access), soft
  deactivate/restore, and permanent delete behind explicit confirmation.
- **Users** (`services/admin_users.py`): search by Telegram ID or username,
  profile (student status, registration, last activity, ban), manual
  self-declared-status override, ban/unban (optional reason, confirmed), and one
  free-text admin note per user (`user_notes`).
- **Statistics** (`services/admin_stats.py`) and **audit** (`services/admin_audit.py`):
  aggregates derived from the same rows the library serves, and a paginated
  Persian rendering of `admin_actions`.
- **Safe rendering.** Text screens use `texts.escaped` with Telethon's HTML
  parser; tests exercise the parser. Captions use plain text.

## 9c. Moderation & statistics (Phase 7 — delivered)

- **Ban enforcement at the transport layer** (`handlers/moderation.py`,
  `services/moderation.py`). Registered ordinary-user command and callback
  handlers are wrapped by `guard(...)`, which reads `users.is_banned` **before**
  feature code runs.
  A banned user is rejected on both transports — `/start`, `/help`, `/library`,
  the library reply button, and every `broca:lib:*` callback (navigation and document
  delivery) plus the onboarding callbacks (membership recheck, student answer).
  Callbacks are acknowledged with an alert so Telegram stops spinning, and the
  ban screen replaces the message. Administrators are exempt by `ADMIN_IDS`, so a
  mistakenly banned admin can still open `/admin` and lift the ban; the same
  exemption is applied inside `OnboardingService._route` so the deeper gate
  agrees with the transport guard.
- **Stored ban metadata.** `users.is_banned`, `users.ban_reason` and
  `users.banned_at` (schema v1) are written together by `UsersRepository.ban`
  and cleared by `unban`; the acting administrator is recorded on a best-effort
  basis in `admin_actions`, and the profile screen shows reason and ban date.
- **Statistics are SQL aggregates.** `services/admin_stats.py` composes
  `users.stats()` (one row: totals, students/others/unknown, banned, active
  today/week/month, new registrations), `documents.stats()` (one row: totals by
  state/access/size), `categories.stats()`, `documents.counts_by_category()`
  (`LEFT JOIN` + `GROUP BY`, so empty categories appear as zero),
  `downloads.period_counts()`, `downloads.top_documents()` and
  `downloads.daily_counts()` (7-day zero-filled series). Counts are aggregated
  in SQL; category depth loads the tree in memory and storage totals scan disk.
  `tests/test_phase7_statistics.py` checks that large user/document tables are
  not loaded into Python for the statistics snapshot.
- **Activity feed.** `users.recent_registrations`, `downloads.recent` (one JOIN
  returning document title + user label) and `admin_actions.list_page`, each
  paginated; `services/admin_audit.py` maps action names to Persian labels and
  formats timestamps in the configured timezone.
- **Pagination.** User search now has two modes: an exact ID/username match opens
  the profile directly, while a substring query returns a counted, paginated
  result list (`usearchp:<page>`) that keeps its query in the prompt store — so
  opening a result and coming back does not re-type the search.
- **Activity clock.** Onboarding and protected library rechecks refresh
  `last_seen_at`; this currently takes a write transaction per interaction.

## 9d. Integrated user experience (Phase 8 — delivered)

- **One flow.** `handlers/start.py` → `services/onboarding.py` decides one of
  BANNED / JOIN_CHANNEL / MEMBERSHIP_UNVERIFIABLE / ASK_STUDENT_STATUS / READY;
  `handlers/library.py` renders what `services/library.py` allows. Transport
  guards also enforce private-chat and moderation checks before handlers run.
- **Delivery is re-validated at send time** (`LibraryService.request_document`),
  in this order: onboarding gate (ban, live membership, student status) →
  document exists and is active → `CategoriesRepository.is_visible` (a recursive
  CTE proving the category *and every ancestor* is active) → access level. A
  forged `broca:lib:doc:<id>`, a withdrawn file, a hidden branch, a revoked
  student status, a lost membership and a fresh ban all fail here even though
  the keyboard was rendered before any of it changed.
- **Anti-replay** (`LibraryService.begin_delivery`): a press claims a
  `(user, document)` slot for `DELIVERY_COOLDOWN_SECONDS`; repeats are refused
  with a Persian alert and do not reach `record_download` within that window.
  This is a short, in-process cooldown, not durable replay prevention or a rate
  limiter. A send failure releases the slot so a real retry works immediately.
- **Navigation contract** (`keyboards/library.py`): nested screens carry
  «🔙 بازگشت» (to parent) and «🏠 خانه» (to root); the home screen carries
  neither. Subcategories and documents paginate independently
  (`broca:lib:cat:<id>:<doc_page>:<cat_page>`).
- **One button vocabulary.** Duplicate label constants were merged
  (`ADMIN_CANCEL_BUTTON`, `ACTIVATE_BUTTON`, `DEACTIVATE_BUTTON`,
  `CHECK_ACCESS_BUTTON`), and two tests pin the rules: no two button constants
  may share a label, and prose that says «دکمهٔ «…»» must quote a real label.
- **No duplicate menus.** The admin panel is single-level; `/membership` was
  removed in favour of the contextual «✅ بررسی دسترسی» button; `/help` is a
  short pointer that carries the same next step instead of listing a menu.
- **Persistent entry point.** `/start` sends the reply keyboard separately from
  the inline screen. Telethon dispatches matching updates to multiple handlers;
  the admin catch-all recognizes navigation and does not treat it as prompt input.

## 10. Delivered project structure (Phases 1–9)

```
broca_bot/
├── __init__.py / __main__.py / main.py
├── config.py / logging_config.py / texts.py
├── core/telegram_client.py
├── handlers/{start,onboarding,library}.py
├── handlers/moderation.py     # ban guard for messages + callbacks
├── handlers/{admin,admin_core,admin_categories,admin_files,admin_users,admin_stats}.py
├── services/{membership,onboarding,library,storage,backup}.py
├── services/moderation.py     # read-side ban gate
├── services/{file_validation,admin_upload,category_tree}.py
├── services/{admin_common,admin_categories,admin_documents,admin_users,admin_stats,admin_audit}.py
├── repositories/
│   ├── database.py / schema.py / models.py / errors.py
│   ├── users.py / categories.py / documents.py
│   ├── downloads.py / admin_actions.py / bot_settings.py
│   └── __init__.py          # Repositories container / factory
├── keyboards/{user,library,admin}.py
└── utils/{env_file,formatting,paths,single_instance,sql,timestamps}.py
tests/                       # offline pytest suite
docs/ADMIN.md / docs/AUDIT.md # operator manual and audit findings
requirements.txt / requirements-dev.txt / pyproject.toml
.env.example / .gitignore / Procfile / README.md / docs/PLAN.md
```

`data/` and `documents/` from the reference layout are realized under
`BROCA_DATA_DIR` outside the checkout (persistence rule), not in the repository.

## 11. Phases

| Phase | Scope | Status |
|---|---|---|
| **0** | Inspection + plan | ✅ done |
| **1** | Foundation + working Telethon bot skeleton (config, logging, client, startup/shutdown, single-instance, minimal handlers, tests) | ✅ done |
| **2** | SQLite database layer: schema, connection, repositories, storage service | ✅ done |
| **3** | Membership gating + student self-declaration + access policy | ✅ done |
| **4** | Library browsing & document delivery + download stats | ✅ done |
| **5** | Admin document upload & file management | ✅ done |
| **6** | Telegram admin panel: categories, documents, users, stats, audit | ✅ done |
| **7** | User moderation (search, profiles, ban/unban) + SQL statistics, activity feed, pagination | ✅ done |
| **8** | Integrated UX: one Persian flow, navigation rules, delivery re-validation, anti-replay | ✅ done |
| **9** | Engineering/security audit and online SQLite snapshots | ✅ implemented; live deployment checks remain |

Out of scope unless requested: payments, real identity verification, non-SQLite
stores, web UI, languages beyond Persian.

## 12. Deployment — Altare persistent sandbox (Phase 6)

- All state in `BROCA_DATA_DIR` outside the checkout; session/DB/documents
  survive restarts and crashes.
- Configure an external supervisor (for example systemd with restart on failure);
  a systemd unit is not included. `Procfile` is available for process managers.
- Use `python -m broca_bot --backup` for a verified SQLite snapshot; separately
  copy matching documents and protect off-host backups. See the README restore
  procedure. Copying the live DB file alone is not safe in WAL mode.

## 13. Testing strategy

- `pytest` + `pytest-asyncio`; no network, no real Telegram calls.
- Config/validation, `.env` parsing, paths, single-instance lock, logging,
  membership service (mocked invoker), handlers (fake client/event), and startup
  /graceful-shutdown (fake client + injected stop event / real signal).
- Phase 4: library service (dynamic categories, subtree counts, access filtering,
  pagination, document-request validation), storage resolver (traversal/missing
  rejected), and handlers (navigation callbacks, delivery + download recording,
  forged IDs, banned/non-member/unverifiable users, post-downgrade access). A real
  `CallbackQuery.Event` subclass exercises the edit path; `FakeClient.send_file`
  captures deliveries.
- Phase 5: file validation (extension/MIME/size, magic-byte sniffing, renamed
  executables, safe names, hashing), storage (atomic commit, traversal-safe
  deletion, disk-full errors), upload state machine (validation failures, duplicate
  rejection, persistence, session cleanup), document management (edits, soft and
  permanent deletion), the v1→v2 migration, and the admin handler workflow
  end-to-end (`FakeClient.download_media`, non-admin rejection, forged IDs).
- Deployment smoke checklist and known limitations are in [AUDIT.md](AUDIT.md);
  no real Telegram call was made during the audit.

## 14. Dependencies (minimal)

- Runtime: `telethon` (1.x) is the only direct runtime dependency; pip also
  installs Telethon's transitive dependencies.
- Dev: `pytest`, `pytest-asyncio`, `ruff`, `mypy`.
- Everything else is Python standard library.

## 15. Open points / prerequisites

1. Real `BOT_TOKEN`, `API_ID`, `API_HASH`, and explicit `ADMIN_IDS` must be
   supplied via environment to run against Telegram. Authentication and session
   reuse still need a live smoke test on the target host.
2. The bot must be added to `@BrocaMed` **as an administrator** so Telethon
   `GetParticipantRequest` membership checks work.
3. Exact persistent mount path on Altare: default `~/broca-data`; override with
   `BROCA_DATA_DIR` if the platform exposes a specific volume.
4. Category creation is available in the admin panel; upload requires at least
   one active category. Existing deployments must explicitly set `ADMIN_IDS`.
5. Uploads/downloads were exercised offline with fakes
   (`FakeClient.download_media` / `send_file`); real transfers and membership
   checks still need verification on the target host with credentials.
