# Phase 9 — engineering and security audit

- **Audit date:** 2026-12-03
- **Reviewed baseline:** `643cb0afe1dc51e1ca9d62fc38f90dec0336c7bf`
- **Scope:** configuration and secrets, Telegram handlers and service authorization,
  file upload/delivery, SQLite repositories and migrations, startup/shutdown,
  backups, tests, and operator documentation.

This is an offline code and regression-test audit, not a penetration test or a
production-readiness certification. Telegram, credentials, the deployment host,
real channel permissions and a production-scale workload were **not** exercised.
The following findings describe the baseline and the changes in this working tree;
remaining risks are listed separately below.

## Findings and changes

| Priority | Finding | Change and evidence |
|---|---|---|
| High | Administrator IDs previously fell back to hard-coded accounts, which could grant another deployment's users administrative access. | `ADMIN_IDS` is now required and has no fallback; invalid and oversized IDs are rejected. Token/hash are excluded from the settings representation. See `config.py`, `.env.example`, and `tests/test_phase9_security.py`. **Existing installations must configure their own IDs before upgrading.** |
| High | Library/admin interactions could occur in group chats; a delivery used the event chat as its destination. A valid user's access could therefore disclose a restricted file in a group. | User and admin entry points require a private chat, and delivery targets the authenticated sender. Tests cover group callbacks, group admin access and the destination (`test_phase9_security.py`). |
| High | Old student-answer buttons wrote a new status before checking membership and could reverse an administrator's override. | Membership/ban is rechecked first; an atomic conditional update only records an unanswered, unbanned user's first answer. An explicit admin reset permits another declaration. Tests cover stale callbacks, concurrent overrides/bans and membership failure (`test_phase9_security.py`). |
| High | A stored Telethon session could belong to a different account; incoming updates could be handled before identity was checked. | Updates start disabled. The authenticated account must be a bot whose ID matches the configured token before handlers are registered and updates are enabled. Mismatch, order and startup errors are covered in `test_phase9_telegram.py`. |
| Medium | Category navigation used stored access state, and malformed callback numbers could cause conversion or SQLite overflow errors. | Protected navigation rechecks live membership, and callback IDs/pages are bounded before conversion; admin route inputs and student override values are validated. See `services/library.py`, `handlers/`, and `test_phase9_security.py`. |
| Medium | The unbound upload service had an authorization bypass; concurrent uploads and category changes could race preflight duplicate/visibility checks. | Unbound services fail closed; upload confirmation repeats category-chain and hash checks under the same serialized SQLite write transaction as insertion. Tests cover authorization, concurrent duplicate uploads and hidden categories (`test_phase9_security.py`, `test_phase9_upload_workflows.py`). |
| Medium | Category sibling-name uniqueness was checked separately from writes, so concurrent admins could create duplicate active names or create them by moving/reactivating a node. | Active-sibling comparison is performed inside serialized create, rename, move and activation transactions. Tests cover concurrent casefolded names, root moves and reactivation (`test_phase9_upload_workflows.py`). |
| Medium | Schema scripts used SQLite's implicit-commit `executescript`, and a failed `BEGIN` could be obscured by a failed rollback. There was no integrated online backup. | Schema creation/migrations/version update run transactionally; newer schema versions are refused. The online backup includes committed WAL contents, checks integrity and foreign keys, publishes atomically, and serializes retention. See `repositories/database.py`, `services/backup.py`, and `test_phase9_database_backup.py`. |
| Medium | Sensitive files and locks depended on ambient permissions, and paths or extensions could be unsafe. | POSIX data directories are restricted to `0700` and DB/session/backup/log files to `0600`; sensitive child-directory/file symlinks and symlinked/hardlinked lock files are rejected. Storage checks path containment and generates opaque names; abandoned staging cleanup runs only while holding the instance lock. See `utils/paths.py`, `utils/single_instance.py`, `services/storage.py`, and their tests. |
| Medium | Upload failures, cancellation during download/hashing/commit, overlapping Telethon handlers, and stale prompts could leave staging files or apply text to an unintended operation. | Prompt and session cancellation is centralized; incomplete/late downloads and hashing results are cleaned up, superseded uploads are checked after file moves, and finishing an older upload cannot remove a new session. Document search keeps its query while paging and returning from a detail screen. See `services/admin_upload.py`, `handlers/admin_core.py`, `handlers/admin_files.py`, and `test_phase9_upload_workflows.py`. |
| Medium | The prior reply/inline keyboard combination used a Bot API argument unsupported by Telethon; unbounded text and automatic Markdown parsing could alter or reject user content. | Reply and inline keyboards are sent separately, text/captions are bounded to Telegram limits, screen HTML is escaped, and the client's default parsing is disabled for literal captions. Flood waits and expired callback answers have explicit handling. See `handlers/rendering.py`, `core/telegram_client.py`, and `test_phase9_telegram.py`. |
| Low | Literal `%`, `_` and `\\` in SQL searches acted as wildcards; daily download statistics excluded part of the oldest UTC day. Category overview counts also issued repeated queries. | LIKE patterns are escaped, day boundaries are UTC calendar days, and category summaries use grouped counts. Corrupt cycle/orphan category chains fail closed in visibility checks. See `utils/sql.py`, the repositories, and `test_phase9_database_backup.py`. |

## Verification

All tests below were run offline with Python 3.11.2 and SQLite 3.40.1. Telegram
calls were faked; the tests do not demonstrate that Telegram accepts production
credentials or that the deployment host is configured correctly.

- Full suite: **586 passed** with Telethon **1.46.0**; **586 passed** with the
  declared minimum **1.36.0**. Tests account for the two versions' different
  button representations. These runs do not validate every intermediate 1.x release.
- `ruff check broca_bot tests`: passed (Ruff 0.17.6).
- `ruff format --check broca_bot tests`: passed, 97 files checked.
- `mypy broca_bot tests`: passed, 97 source files (mypy 2.4.1).
- `python -m pip check`: no broken requirements; `git diff --check`: passed.
- A separate CLI smoke test with placeholder credentials and a disposable data
  directory confirmed that backup rejects a missing database, `--check`
  initializes it, and `--backup` produces a snapshot that passes independent
  integrity/foreign-key and schema-version checks. No Telegram connection was made.
- The pre-audit baseline suite had 473 passing tests; its initial format check
  found 38 unformatted files and mypy reported 47 errors in 22 files. The new
  Phase 9 suites cover adversarial callbacks, permissions, upload races, SQLite
  recovery/backup, Telegram lifecycle, and an offline DB-plus-documents restore.
- The restore test copies a coherent SQLite snapshot and document directory,
  restores them with old WAL sidecars moved aside, runs `--check` plus **separate**
  integrity/foreign-key checks, and delivers a restored file through a mocked
  Telegram handler (`test_offline_coordinated_database_and_documents_restore`).

## Upgrade, backup and restore

1. **Set `ADMIN_IDS` explicitly** to the Telegram user IDs you control. The
   previous implicit IDs are no longer supplied automatically; a missing/empty
   setting causes startup and maintenance commands to fail. Keep `BOT_TOKEN`, `API_HASH`, the
   Telethon session and `.env` private, and store `BROCA_DATA_DIR` on persistent
   storage outside the checkout.
2. Stop the bot and supervisor for a coordinated full backup. Run
   `python -m broca_bot --backup`, then copy the resulting snapshot **and the
   matching `documents/` directory** to protected off-host storage. Preserve
   configuration and, if needed, the sensitive session separately. Never copy
   only the live SQLite database file: committed data can be in its WAL.
3. The online snapshot can also run while the bot is active. It requires the
   normal configuration and an existing nonzero-length source database; it does
   not connect to Telegram, initialize the DB, or migrate it. It validates SQLite
   structure and foreign keys, not the application schema, file contents or the
   correspondence between database rows and document files. Retention defaults
   to seven snapshots and is configurable with `--backup-retain N`; pruning is
   best effort and applies to matching managed filenames.
4. Follow the detailed [README restore procedure](../README.md#backup-and-restore):
   stop all instances, preserve a rollback copy, move the old database and WAL/SHM
   sidecars aside, restore the snapshot and its matching documents, then check.
   `--check` initializes/migrates the database but **does not run** integrity or
   foreign-key checks; the README provides explicit commands for both. Verify
   representative files and access restrictions before discarding old copies.
5. The application does not schedule backups or ship them off-host. Configure
   and monitor an external scheduler, retain protected off-host copies, and
   rehearse restore regularly. This audit's restore test was simulated offline.

## Remaining risks and operator recommendations

- **Identity and policy.** Student status is a self-declaration, not university
  identity verification. Admins listed in `ADMIN_IDS` bypass membership and ban
  gates and have full library access. Protect those Telegram accounts and review
  the allowlist. A membership/network failure fails closed for ordinary users,
  but membership, ban or document state can change after the last check; a file
  already sent cannot be recalled.
- **Callbacks and delivery.** The per-user/document 3-second cooldown is
  in-process, resets on restart and is not a durable replay or rate limiter. An
  old valid document button can work again, and a second send can begin after the
  window even if the first send is still in progress. Ban confirmation checks a
  pending target, but other admin confirmation callbacks are not bound to a
  one-time server-side nonce; an authorized admin can activate an old button.
  Use current screens carefully; add nonce-bound confirmations and durable rate
  limits if stricter guarantees are required.
- **Audit and accounting.** Audit writes happen separately and best effort, so a
  successful admin mutation can lack an audit row. They are not tamper-proof.
  A Telegram send can succeed before download recording fails. Monitor logs and
  use an external, access-controlled audit system if completeness is required.
- **Files are not a database transaction.** A crash or task cancellation around
  a confirmed upload or a permanent delete can leave an orphan file; deletion
  and failed-insert cleanup are best effort. Once the SQLite insert has started,
  cancelling the session cannot necessarily stop that upload from completing.
  Maintain backups and periodically compare the catalog and document directory
  before removing anything. Upload sessions and prompts are in memory, so
  interrupted work must be restarted.
- **Upload inspection is limited.** Extension/MIME, size and basic magic-byte
  checks are not antivirus, document parsing or proof that a PDF/Office/ZIP file
  is safe. The actual size is checked after download; an absent/inaccurate
  declared size can still consume disk during transfer. Limit trusted admin
  uploaders, set a conservative upload limit, monitor free space and scan files
  independently if malicious documents are a concern.
- **Scale and availability.** Live membership checks and a `last_seen_at` write
  occur during protected interactions; Telegram rate limits and SQLite's single
  writer may become bottlenecks. Library views load accessible documents and
  categories into memory, and admin document search filters in memory. The
  statistics storage scan walks disk. No load test was performed; monitor latency,
  disk usage and FloodWaits, and consider paginated SQL queries/caching as needed
  without weakening authorization.
- **Local security and data quality.** Owner-only permissions assume a trusted
  service account and host; they do not defend against root or another process
  running as that account. Existing corrupted data, external SQL writes, legacy
  rows without content hashes, or pre-existing duplicate names are not repaired
  automatically. Protect the data directory, apply OS updates, review logs and
  backups for personal data, and define retention/deletion procedures.

## Pre-deployment smoke checklist (not yet performed)

- On the target host, configure the real credentials, explicit administrator
  IDs, persistent data directory and the channel; add the bot as a channel admin.
  For an existing deployment, back up the database and matching documents before
  running `--check` or starting the bot, since either can migrate the database.
  A fresh installation must be initialized with `--check` before its first backup.
- Start one supervised instance; verify a second cannot share its session, and
  test graceful shutdown and restart/session reuse. Inspect logs and file modes.
- With separate disposable test users in private chats, check join/recheck,
  student and non-student views, ban/unban, old buttons, and behavior when the
  channel or Telegram is unavailable. Verify restricted files never appear in a
  group and that a revoked user cannot make a new delivery.
- With an allowlisted admin, create a temporary category, upload a harmless test
  file, search across multiple result pages, edit/deactivate/restore it, deliver
  it, and delete the test data. Check audit and download records.
- Test the documented coordinated backup and restore on an isolated copy,
  including integrity/foreign-key checks and actual representative documents.
  Confirm external backup scheduling, off-host retention and failure alerts.
