# Broca Library — کتابخانه بروکا

A Persian-language Telegram educational library bot, primarily for students of
Isfahan University of Medical Sciences. Built with **Telethon** and **SQLite**
via the standard-library `sqlite3` module (no ORM), designed for a persistent
Linux sandbox with a single direct runtime dependency (Telethon).

- Required channel: [@BrocaMed](https://t.me/BrocaMed)
- Student status is **self-declared**, never official identity verification.
- Implementation plan & roadmap: [docs/PLAN.md](docs/PLAN.md)
- **Admin panel manual: [docs/ADMIN.md](docs/ADMIN.md)**
- **Production deployment guide (Persian / Altare Sandbox): [docs/DEPLOYMENT_FA.md](docs/DEPLOYMENT_FA.md)**
- **Deployment templates (`systemd` / `supervisor` / env): [deploy/README.md](deploy/README.md)**
- Engineering and security findings: [docs/AUDIT.md](docs/AUDIT.md)

**Status: Phase 10 deployment preparation implemented** — foundation, bot skeleton, SQLite data layer,
user onboarding (registration, mandatory channel membership, self-declared
student status), the full library browsing & document-delivery system, admin
**document upload & file management**, the complete **Telegram admin panel**
(category management, document governance, user administration, statistics, and
an auditable action log), **user moderation with SQL-backed statistics** (bans
enforced on ordinary message and callback paths, profiles with ban metadata, and
aggregate dashboards), and a **unified end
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
- `--check` mode to validate configuration and initialize or migrate the database
  without connecting to Telegram; it does not run integrity or foreign-key checks.

**Phase 2 — SQLite data layer**
- Automatic schema initialization on a fresh install (no manual SQL).
- Seven tables: `users`, `categories`, `documents`, `downloads`, `admin_actions`,
  `bot_settings`, `user_notes`, with foreign keys, CHECK constraints, and indexes.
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
  Internal storage paths/identifiers are never shown to users. After delivery,
  the bot records the download through `Downloads.record_download` (a database
  failure after the send can leave a delivered file uncounted).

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
  via a format registry), MIME checks, **basic content sniffing** (including
  common executable headers in PDF uploads), configurable size limit (`BROCA_MAX_UPLOAD_MB`), safe
  filename handling, path-traversal protection, **duplicate detection** (SHA-256
  content hash), and disk-space error handling.
- **Access levels**: `public` (عمومی) and `isfahan_students` (ویژه دانشجویان علوم
  پزشکی اصفهان). **Material types**: جزوه اصلی / کتاب / خلاصه / مرورنامه / سایر.
- **Management**: edit title/description, change category/material type/access
  level, deactivate/reactivate (**soft delete by default**), and permanent
  deletion through a confirmation screen. Deletion removes the database row and
  attempts to remove the file; cleanup failures are logged. Mutations attempt
  to write to the admin audit log on a best-effort basis.
- Delivery revalidates authorization, reads the stored file, sends it via Telethon,
  records the download, and increments the counter; missing/zero-byte files are
  handled gracefully.

**Phase 6 — the complete Telegram admin panel**
- **No web dashboard.** Every administrative workflow lives in Telegram under
  `/admin`; see [docs/ADMIN.md](docs/ADMIN.md) for the operator manual.
- **Server-side authorization.** Each admin callback *and* free-text message is
  checked against `ADMIN_IDS` before dispatch; administrative data reads and
  mutations recheck authorization in their services. Non-admin callbacks and
  malformed arguments (`broca:adm:cat:abc`) cannot perform the requested admin
  mutation. Hiding buttons is never the security boundary.
- **Main menu:** مدیریت کاربران / مدیریت دسته‌بندی‌ها / مدیریت جزوات و فایل‌ها /
  آمار / گزارش اقدامات, with back and cancel paths on the relevant screens.
- **Category management:** create (root or nested under any active parent),
  rename, describe, reorder, move (cycle-safe, subtree hidden from the picker),
  deactivate (confirmed; documents preserved), and hard delete **only** for
  empty subtrees — a category containing documents can never be deleted, even
  with a forged confirmation.
- **Document management:** upload (Phase 5 flow), filterable/paginated browser
  (all / active / inactive / missing-file), paginated title & description search,
  a restore queue for deactivated files, metadata edits (title, description,
  category, material type, access level), download counts, soft deactivate /
  restore, and a permanent-delete confirmation screen.
- **User management:** search by numeric Telegram ID or username, profile
  (student status, registration date, last activity, ban status), manual student
  override (still self-declared, recorded as such), ban/unban with optional
  reason and confirmation, and a free-text admin note per user.
- **Statistics:** users, documents (by state/access/size), categories, downloads
  (24 h / 7 d / 30 d / all time), top files, storage, and audit count — all
  derived from the same rows the library serves.
- **Audit trail:** mutations attempt to append to `admin_actions`, rendered in
  a paginated Persian log. Audit writes are separate from the mutation and are
  best effort; failures are logged rather than rolling back the action.
- **Maintainable state:** one shared `PromptManager` (per-admin, tagged, 30-min
  TTL, cleared on navigation) for all multi-step text prompts and one
  declarative `AdminRouter` for dispatch — no duplicated handler logic. All
  echoed text is HTML-escaped before rendering.

**Phase 7 — moderation & statistics**
- **Ban checks cover ordinary interactions.** A ban is checked server-side
  before `/start`, `/help`, `/library`, library navigation/delivery, and
  onboarding callbacks. The user sees a Persian ban screen; unbanning takes
  effect on the next interaction. Configured administrators are exempt.
- **Ban metadata & accountability.** `is_banned`, `ban_reason` and `banned_at`
  are written together. Ban/unban attempts to record the acting administrator in
  the best-effort audit log (`admin_actions`).
- **Profiles** show Telegram ID, username, name, self-declared student status,
  registration date, last activity, download count, ban status with reason and
  date, and the admin note.
- **Statistics use SQL aggregates** for user, document and download counts,
  rankings and the 7-day series. Category depth walks the category tree in
  memory, and storage totals scan the documents directory. A test instruments
  the statistics path to check that user and document tables are not loaded
  wholesale for counting.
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
  level. A withdrawn file, hidden branch, revoked student status, lost membership
  or new ban detected by these checks stops delivery from an old keyboard. As
  with any network send, a change after the checks cannot retract an in-flight
  or already delivered file.
- **Repeat suppression.** A press claims a per-user, per-document slot; repeats
  during a short in-process cooldown are refused without incrementing counts. A
  failed send releases the slot. This is not durable replay prevention: an old
  button can be used again after the cooldown if access checks still pass.
- **Navigation rules.** Every nested screen has «🔙 بازگشت» and «🏠 خانه»; the
  home screen has neither (nothing is above it). Long category lists and
  document lists are paginated independently.
- **No duplicate menus.** The admin panel is a single level (the extra
  «مدیریت محتوا» list that only relinked to other sections is gone), button
  labels are unique (enforced by a test), and copy that names a button must use
  its exact label (also enforced by a test).
- **Clear empty states** for an empty library, an empty category, no search
  results, and no activity.
- **Unavailable categories and documents** produce a visible error or recovery
  screen. A valid old document button can still work after the short cooldown,
  provided its current server-side access checks pass.
- **Text screens use a shared renderer** (`handlers/rendering.py`) that escapes
  HTML metacharacters and explicitly selects `parse_mode="html"`. File captions
  use plain text, and callback popups are also unescaped. Already-escaped HTML
  entities are treated as entities by the idempotent renderer.

**Phase 9 — engineering, security and reliability audit**
- `ADMIN_IDS` is required explicitly; there are no implicit administrator accounts.
- Library and admin interactions are restricted to private chats; live channel
  membership is checked on entry, category navigation and document delivery.
- SQLite migrations are atomic; verified online backups include committed WAL
  data. Database, session, backup and log files use owner-only permissions.
- Upload confirmation rechecks category visibility and duplicate content in a
  serialized database transaction. Old student-answer buttons cannot override
  an existing answer or an administrator's override. Admin prompt state is
  consumed or cancelled on navigation. See [docs/AUDIT.md](docs/AUDIT.md) for
  the fixes, tests, migration notes, and remaining operational limitations.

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
│   ├── handlers/{start,onboarding,moderation,rendering,library}.py
│   ├── handlers/{admin,admin_core,admin_categories,admin_files,admin_users,admin_stats}.py
│   ├── services/{membership,onboarding,library,storage,backup}.py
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
│   └── utils/{env_file,formatting,paths,single_instance,sql,timestamps}.py
├── tests/                      # pytest suite, no network
├── docs/{PLAN,ADMIN,AUDIT}.md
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
pip install -r requirements-dev.txt      # tests + Ruff + mypy (optional)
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
| `ADMIN_IDS` | **yes** | — | Comma-separated Telegram IDs of **your** administrators |
| `BROCA_CHANNEL_USERNAME` | no | `@BrocaMed` | Channel users must join |
| `BROCA_DATA_DIR` | no | `~/broca-data` | Persistent root; must be outside the checkout |
| `APP_TIMEZONE` | no | `Asia/Tehran` | IANA timezone for log timestamps |
| `LOG_LEVEL` | no | `INFO` | DEBUG / INFO / WARNING / ERROR / CRITICAL |
| `BROCA_MAX_UPLOAD_MB` | no | `50` | Maximum uploaded document size (1–2000 MB) |

For production, set `BROCA_DATA_DIR=/var/lib/broca` (the recommended location).
**Upgrade note:** installations that previously relied on the built-in admin
IDs must now set `ADMIN_IDS` explicitly before starting the bot. Set only IDs
that you control; `.env.example` deliberately contains no default admins. For
an existing deployment, back up the database and matching documents before
running `--check` or starting the new version: both may migrate the schema.

## Running

```bash
python -m broca_bot --check      # validate config + initialize DB, no Telegram connection
python -m broca_bot --verify-db  # check SQLite integrity and foreign keys without migrating
python -m broca_bot --backup     # create a verified online SQLite snapshot
python -m broca_bot              # start the bot
broca-bot                        # same, if installed with `pip install -e .`
```

All CLI commands also accept `--env-file /etc/broca/broca.env` to load an
external production environment file explicitly.

On startup the database schema is created automatically if missing. Stop with
`Ctrl-C` or `SIGTERM` for a clean shutdown (exit `0`). A `Procfile`
(`worker: python -m broca_bot`) and production Linux service templates under
[`deploy/`](deploy/README.md) (`systemd` and `supervisor`) are included. For the
complete Altare Sandbox (Ubuntu 24.04) production installation, backup/restore,
and verification guide in Persian, see [docs/DEPLOYMENT_FA.md](docs/DEPLOYMENT_FA.md).

## Backup and restore

`python -m broca_bot --backup` uses SQLite's online backup API, includes committed
WAL data, validates the snapshot with `PRAGMA integrity_check` and
`PRAGMA foreign_key_check`, and saves it under
`$BROCA_DATA_DIR/backups/`. It may run while the bot is active, requires the
usual configuration, and does **not** connect to Telegram or migrate the source.
A missing or empty database is an error rather than a successful empty backup.
The default retention is seven local snapshots; use `--backup-retain 14` to change
it for that run. Pruning applies only to files matching this tool's timestamped
snapshot naming pattern; deletion failures are logged. Overlapping backup runs
fail rather than prune each other's output. Maintenance commands log to stdout
rather than sharing the running bot's rotating log file.

**The SQLite snapshot does not include documents, sessions, configuration or
logs.** For a coherent, restorable full backup, stop the bot and supervisor,
create a database snapshot, copy that snapshot and the matching `documents/`
directory to protected off-host storage, then restart. Back up configuration
and (only if needed) the sensitive `sessions/` directory separately. Do not copy
only the live `.sqlite3` file: committed data may still be in its WAL.
Schedule and monitor backups externally, and test restoration regularly.

To restore, stop every bot instance and its supervisor and preserve the existing
complete data directory as a rollback copy. Move the old database and its
`.sqlite3-wal`/`.sqlite3-shm` sidecars aside **before** placing the chosen
snapshot at `database/broca.sqlite3`; never mix old sidecars with a restored
snapshot. Restore the matching `documents/` from the same backup and preserve
owner-only permissions. Run `python -m broca_bot --check` (which may migrate
an older schema). That command does **not** check integrity or foreign keys;
while the bot is still stopped, run the following separate checks:

```bash
python - <<'PY'
from broca_bot.config import load_settings
from broca_bot.repositories.database import Database

db = Database(load_settings().database_path)
integrity = db.integrity_check()
with db.connection() as conn:
    foreign_keys = [tuple(row) for row in conn.execute("PRAGMA foreign_key_check")]
if integrity != ["ok"] or foreign_keys:
    raise SystemExit(f"Database checks failed: {integrity=}, {foreign_keys=}")
print("Database integrity and foreign-key checks passed")
PY
```

Then restart the supervisor and verify the library, including representative
files and access restrictions. Keep old copies until restoration has been
confirmed. This procedure has been exercised in an offline simulated restore,
not on the deployment host.

## Database layer

- **Engine** (`repositories/database.py`): a fresh connection per operation — no
  connection is shared across handlers/threads. WAL for concurrent readers,
  `BEGIN IMMEDIATE` + `busy_timeout` for serialized writes, `foreign_keys` on
  every connection. Repositories are synchronous; async services normally
  offload database work with `asyncio.to_thread`. Some filesystem and in-memory
  filtering work is still synchronous.
- **Repositories**: `Users`, `Categories`, `Documents`, `Downloads`,
  `AdminActions`, `BotSettings`. SQL values are parameterized; domain rules are
  shared between services and repositories. **Schema v3** adds `user_notes`, and
  v4 adds activity/aggregation indexes via in-place migrations.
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

Persistent state lives under `BROCA_DATA_DIR`, **outside** the Git checkout.
Prompt and upload-session state is in memory. When run from a detected Git
checkout, startup refuses a data directory inside that checkout.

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
python -m pytest -q           # no network required
ruff check broca_bot tests
ruff format --check broca_bot tests
mypy broca_bot tests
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

Phases 0–8 provide the bot, library, moderation and admin panel. Phase 9 adds
the audit fixes and online database snapshots. Phase 10 prepares Linux
production deployment for Altare Sandbox (`deploy/` service templates,
`--env-file`/`--verify-db` CLI options, and the complete Persian deployment
guide in [docs/DEPLOYMENT_FA.md](docs/DEPLOYMENT_FA.md)); live server setup and
Telegram verification on the target Altare Sandbox remain operator steps.
