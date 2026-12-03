# Broca Library — کتابخانه بروکا

A Persian-language Telegram educational library bot, primarily for students of
Isfahan University of Medical Sciences. Built with **Telethon** and **SQLite**
via the standard-library `sqlite3` module (no ORM), designed for a persistent
Linux sandbox with a single runtime dependency.

- Required channel: [@BrocaMed](https://t.me/BrocaMed)
- Student status is **self-declared**, never official identity verification.
- Implementation plan & roadmap: [docs/PLAN.md](docs/PLAN.md)
- **Admin panel manual: [docs/ADMIN.md](docs/ADMIN.md)**

**Status: Phase 8 complete** — foundation, bot skeleton, SQLite data layer,
user onboarding (registration, mandatory channel membership, self-declared
student status), the full library browsing & document-delivery system, admin
**document upload & file management**, the complete **Telegram admin panel**
(category management, document governance, user administration, statistics, and
an auditable action log), **user moderation with SQL-backed statistics** (bans
enforced on every message and callback path, profiles with ban metadata, and
aggregate dashboards that never load a table into Python), and a **unified end
user experience**: one Persian flow from `/start` to a delivered file, one
button vocabulary, no duplicate menus, and delivery validated against the
database immediately before the file is sent.

## What works

**Phase 1 — foundation & bot skeleton**
- Environment-driven configuration with validation and clear startup errors.
- Telethon bot client with a persistent session stored outside the repository.
- Clean startup, `SIGINT`/`SIGTERM` handling, graceful shutdown.
- Cross-process single-instance lock; structured JSON logging (`Asia/Tehran`).
- Minimal handlers: `/start`, `/help`, `/library`, `/admin` (plus the persistent
  «📚 ورود به کتابخانه» reply button; access re-checks are an inline button, not a
  separate command).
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

**Phase 4 — library browsing & document delivery**
- **Fully dynamic hierarchical categories** read from SQLite (e.g. علوم پایه →
  ترم → درس → فایل‌ها). No semesters, subjects, or course names are hard-coded;
  any tree an admin creates is browsable.
- Inline-button navigation: **کتابخانه → دسته‌بندی → … → فایل‌های موجود → انتخاب
  فایل → دریافت فایل**, with **back**, **home**, and **pagination** (5 files per
  page), clear category titles, and accessible document counts per category.
- **Access-filtered listings**: students see `public` + `isfahan_students`
  documents; non-students see `public` only. Restricted and inactive documents
  never appear in listings or counts.
- **Server-side validation on every document request** — not just hidden buttons.
  Delivery re-runs the full gate (registration → ban → **live** membership →
  student status) and checks the document's active state and access level, so
  forged callback data or document IDs cannot bypass restrictions.
- Files are sent from persistent storage via Telethon `send_file` using the stored
  **relative** path; a safe resolver rejects path traversal and missing files.
  Internal storage paths/identifiers are never shown to users. Each successful
  delivery is recorded through `Downloads.record_download`.

**Phase 5 — admin document upload & file management**
- Guided upload workflow: **پنل مدیریت → مدیریت فایل‌ها → افزودن فایل → انتخاب
  دسته‌بندی → ارسال فایل → تعیین عنوان → توضیحات اختیاری → انتخاب نوع محتوا →
  انتخاب سطح دسترسی → تأیید نهایی → ذخیره**.
- **Telethon-native storage** (no Bot API `file_id` reliance): the uploaded file is
  downloaded from Telegram, validated, given a unique opaque name, and saved under
  `BROCA_DATA_DIR/documents/`; only the **relative** path is stored in SQLite.
  Staging happens in `temporary/` and the file is moved into place **atomically**
  (`os.replace`) on confirmation — temporary files are never permanent storage.
- **Validation**: extension whitelist (PDF, DOC, DOCX, PPT, PPTX, TXT — extensible
  via a format registry), MIME checks, **content sniffing** (magic bytes reject a
  renamed executable), configurable size limit (`BROCA_MAX_UPLOAD_MB`), safe
  filename handling, path-traversal protection, **duplicate detection** (SHA-256
  content hash), and disk-space error handling.
- **Access levels**: `public` (عمومی) and `isfahan_students` (ویژه دانشجویان علوم
  پزشکی اصفهان). **Material types**: جزوه اصلی / کتاب / خلاصه / مرورنامه / سایر.
- **Management**: edit title/description, change category/material type/access
  level, deactivate/reactivate (**soft delete by default**), and **permanent
  deletion only on explicit confirmation** (removes the database row and the file).
  Every mutation is recorded in the admin audit log.
- Delivery revalidates authorization, reads the stored file, sends it via Telethon,
  records the download, and increments the counter; missing/zero-byte files are
  handled gracefully.

**Phase 6 — the complete Telegram admin panel**
- **No web dashboard.** Every administrative workflow lives in Telegram under
  `/admin`; see [docs/ADMIN.md](docs/ADMIN.md) for the operator manual.
- **Server-side authorization.** Each admin callback *and* free-text message is
  checked against `ADMIN_IDS` before anything runs, and again inside every
  service. Forged callbacks, forged IDs, unknown actions, and malformed
  arguments (`broca:adm:cat:abc`) are rejected; nothing changes. Hiding buttons
  is never the security boundary.
- **Main menu:** مدیریت کاربران / مدیریت دسته‌بندی‌ها / مدیریت جزوات و فایل‌ها /
  مدیریت محتوا / آمار / بازگشت — plus the audit log and every back/cancel path.
- **Category management:** create (root or nested under any active parent),
  rename, describe, reorder, move (cycle-safe, subtree hidden from the picker),
  deactivate (confirmed; documents preserved), and hard delete **only** for
  empty subtrees — a category containing documents can never be deleted, even
  with a forged confirmation.
- **Document management:** upload (Phase 5 flow), filterable/paginated browser
  (all / active / inactive / missing-file), title & description search, a
  restore queue for deactivated files, metadata edits (title, description,
  category, material type, access level), download counts, soft deactivate /
  restore, and permanent delete behind an explicit confirmation.
- **User management:** search by numeric Telegram ID or username, profile
  (student status, registration date, last activity, ban status), manual student
  override (still self-declared, recorded as such), ban/unban with optional
  reason and confirmation, and a free-text admin note per user.
- **Statistics:** users, documents (by state/access/size), categories, downloads
  (24 h / 7 d / 30 d / all time), top files, storage, and audit count — all
  derived from the same rows the library serves.
- **Audit trail:** every mutation is appended to `admin_actions` and rendered in
  a paginated Persian log; action names are stable and also queryable in SQL.
- **Maintainable state:** one shared `PromptManager` (per-admin, tagged, 30-min
  TTL, cleared on navigation) for all multi-step text prompts and one
  declarative `AdminRouter` for dispatch — no duplicated handler logic. All
  echoed text is HTML-escaped before rendering.

**Phase 7 — moderation & statistics**
- **Bans block everything.** A ban is checked server-side *before* any feature
  code runs, on both transports: `/start`, `/help`, `/library`,
  every library callback (navigation *and* delivery) and the onboarding
  callbacks. The user sees a Persian ban screen with the stored reason and date.
  Unbanning restores access on the very next interaction — there is no cached
  client state to clear.
- **Ban metadata & accountability.** `is_banned`, `ban_reason` and `banned_at`
  are written together, and every ban/unban records the acting administrator in
  the audit log (`admin_actions`).
- **Profiles** show Telegram ID, username, name, self-declared student status,
  registration date, last activity, download count, ban status with reason and
  date, and the admin note.
- **Statistics are SQL aggregates.** Every figure — total/active users
  (today/week/month), banned, students vs others, active documents, categories,
  total downloads, documents by category, most-downloaded documents, a 7-day
  download series — comes from `COUNT`/`SUM`/`GROUP BY` queries. A test
  instruments the connection and fails if the statistics path pulls whole
  tables into Python.
- **Activity feed** — recent registrations, recent downloads (joined with the
  document title and reader) and recent administrative actions, paginated.
- **Paginated search** — an exact ID/username match opens the profile directly;
  a substring query returns a counted, paginated list whose query survives
  opening a result and paging back.

**Phase 8 — the integrated experience**
- **One flow, end to end:** `/start` → ban check → channel membership →
  student status → library → category → term → subject → file → delivery, in
  Persian with consistent buttons.
- **Delivery is re-validated at send time.** Immediately before a file is sent,
  the bot re-reads ban state, live membership, student status, the document's
  active flag, **its category chain (itself and every ancestor)** and the access
  level. A withdrawn file, a hidden branch, a revoked student status, a lost
  membership or a new ban all stop delivery even from a keyboard rendered
  moments earlier.
- **Anti-replay.** A press claims a per-user, per-document slot; repeats inside
  a short cooldown (double taps, held fingers, replayed callbacks) are refused
  and never inflate download counts. A failed send releases the slot so a
  legitimate retry is not punished.
- **Navigation rules.** Every nested screen has «🔙 بازگشت» and «🏠 خانه»; the
  home screen has neither (nothing is above it). Long category lists and
  document lists are paginated independently.
- **No duplicate menus.** The admin panel is a single level (the extra
  «مدیریت محتوا» list that only relinked to other sections is gone), button
  labels are unique (enforced by a test), and copy that names a button must use
  its exact label (also enforced by a test).
- **Clear empty states** for an empty library, an empty category, no search
  results, and no activity.
- **Expired/stale callbacks** answer visibly with one press back to the top
  instead of silently failing.
- **Text rendering is escaped and parsed by the same rule.** Every outbound
  message goes through one sender (`handlers/rendering.py`) that escapes `<`,
  `>` and `&` and sets `parse_mode="html"` in the same call, so a category named
  «A & B» or a description containing `<` reaches the user verbatim — never as
  `&amp;` and never silently dropped. Callback popups stay unescaped because
  Telegram shows them literally.

Not implemented yet: deployment hardening/backups (Phase 9).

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
│   ├── handlers/{start,onboarding,membership,library}.py
│   ├── handlers/{admin,admin_core,admin_categories,admin_files,admin_users,admin_stats}.py
│   ├── services/{membership,onboarding,library,storage}.py
│   ├── services/{file_validation,admin_upload,category_tree}.py
│   ├── services/{admin_common,admin_categories,admin_documents,admin_users,admin_stats,admin_audit}.py
│   ├── repositories/
│   │   ├── database.py         # engine: connections, WAL, transactions, init
│   │   ├── schema.py           # idempotent DDL + schema version
│   │   ├── models.py           # frozen row dataclasses
│   │   ├── errors.py           # domain exceptions + error translation
│   │   ├── users.py  categories.py  documents.py
│   │   ├── downloads.py  admin_actions.py  bot_settings.py
│   │   └── __init__.py         # Repositories container / factory
│   ├── keyboards/{user,library,admin}.py
│   └── utils/{env_file,paths,single_instance,timestamps}.py
├── tests/                      # 473 tests, no network
├── docs/PLAN.md  docs/ADMIN.md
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
| `BROCA_MAX_UPLOAD_MB` | no | `50` | Maximum uploaded document size (MB) |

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
  here, not in Telegram handlers. **Schema v3** adds `user_notes` (one admin
  note per user) and audit/listing indexes via a non-destructive in-place
  migration.
- **Access levels**: `public` (everyone) and `isfahan_students` (self-declared
  students). `Documents.list_accessible(...)` enforces the filter for listings,
  and `LibraryService.request_document(...)` re-validates access server-side on
  every delivery (registration, ban, live membership, student status, document
  active state, and access level).
- **Material types**: `lecture_notes`, `book`, `summary`, `review`, `other`.
- **Download tracking**: `Downloads.record_download(...)` inserts a log row and
  increments the document counter in a single atomic transaction.
- **Uploads & storage**: `AdminUploadService` runs the upload state machine;
  `file_validation` enforces extension/MIME/content/size rules and computes a
  SHA-256 `content_hash` for duplicate detection; `DocumentStorage` stages files in
  `temporary/` and commits them atomically into `documents/` with opaque names.
  `AdminDocumentService` handles editing, soft deletion (deactivate), and explicit
  permanent deletion (row + file). Schema v2 adds `documents.content_hash` via a
  non-destructive in-place migration.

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
python -m pytest -q           # 473 tests, no network required
ruff check broca_bot tests
```

Database tests cover initialization, user creation, duplicate Telegram IDs,
category hierarchy (incl. cycle prevention), document insertion, access-level
filtering, download tracking, and concurrent writes. Onboarding tests cover every
branch (banned, join, fail-closed, ask, ready), membership error handling, the
student-answer callbacks, admin bypass, and the library gate. Library tests cover
dynamic category navigation, subtree document counts, access-filtered listings,
pagination, safe file resolution (path traversal rejected), document delivery and
download recording, and bypass attempts (forged IDs, inactive/restricted files,
banned/non-member/unverifiable users, and post-downgrade access). Admin tests cover
the upload state machine (validation failures, duplicate rejection, atomic
persistence), file validation (magic-byte sniffing, renamed executables, size
limits), storage (atomic commit, traversal-safe deletion, disk-full errors),
document management (edits, soft/permanent deletion), the v1→v2 migration, and the
handler workflow end-to-end including non-admin rejection and forged IDs.

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Inspection & plan | ✅ done |
| 1 | Foundation + working bot skeleton | ✅ done |
| 2 | SQLite database layer & repositories | ✅ done |
| 3 | Membership gating + student self-declaration + access policy | ✅ done |
| 4 | Library browsing & document delivery + download stats | ✅ done |
| 5 | Admin document upload & file management | ✅ done |
| 5+ | Admin category management, user administration, statistics | next |
| 6 | Deployment hardening & backups | planned |
