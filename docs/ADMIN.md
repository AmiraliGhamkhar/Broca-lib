# Admin panel (Phase 6) — راهنمای مدیران

The complete administrator panel runs **inside Telegram** — there is no web
dashboard. Open it with `/admin`. Only the Telegram IDs listed in `ADMIN_IDS`
(default: `6094930586`, `163670493`) can use it.

> **Security model.** Every admin callback (`broca:adm:*`) and every free-text
> message is checked against `ADMIN_IDS` **server-side** by
> `handlers/admin_core.py` *before* anything runs, and again by each service
> (`services/admin_common.py::require_admin`) before any read or write. Hiding
> buttons is never the boundary: a forged callback from a non-admin is answered
> with a rejection alert and changes nothing; non-admin messages to the panel are
> ignored entirely. Argument types are validated too — a forged
> `broca:adm:cat:abc` or an unknown action never reaches a handler.

## Main menu — پنل مدیریت

| # | Button | Purpose |
|---|---|---|
| 1 | 👤 مدیریت کاربران | Search users, view profiles, override student status, ban/unban, notes |
| 2 | 🗂 مدیریت دسته‌بندی‌ها | Create (nested), rename, describe, reorder, move, deactivate, delete |
| 3 | 📄 مدیریت جزوات و فایل‌ها | Upload, browse/search, edit metadata, change access, deactivate/restore, delete |
| 4 | 📝 مدیریت محتوا | Content-focused entry point (categories + document metadata) |
| 5 | 📊 آمار | Users, documents, categories, downloads, storage, top files |
| 6 | 🧾 گزارش اقدامات | Paginated audit log of admin actions |
| — | 🔙 بازگشت | Every screen has a back/cancel path; `❌ لغو` or `/cancel` aborts a prompt |

## 1. Category management

- **Browse**: `فهرست دسته‌بندی‌ها` prints the whole tree depth-first (indented),
  with `🟢/🚫` active state and the direct document count per category.
- **Create nested**: `➕ دسته‌بندی جدید` → pick a parent (or `ریشه` for a root)
  → send the name. From a category's own screen, `➕ زیردسته در این دسته`
  pre-selects that parent.
- **Rename / description**: `✏️ تغییر نام`, `📝 توضیحات` (send `-` to clear the
  description). Descriptions are stored normalized and shown on the library
  screen.
- **Order**: `🔢 ترتیب` sets `sort_order` (0…999999); siblings are sorted by
  `(sort_order, name)` everywhere in the library.
- **Move**: `↔️ تغییر والد` picks a new parent or `🌳 تبدیل به ریشه`. The picker
  hides the category's own subtree, and the repository rejects self-parents and
  cycles server-side.
- **Deactivate**: `🚫 غیرفعال‌سازی` asks for confirmation (it hides the category
  and its subtree from the library but **keeps every document**). Re-activation
  requires an active parent.
- **Delete**: `🗑 حذف دسته` is only offered for categories with **no documents
  anywhere in their subtree and no children**. Otherwise the panel shows the
  counts and suggests deactivation instead. A direct forged confirmation is
  refused the same way, so documents can never be orphaned by a category delete.
- Guards: sibling names are unique (case-insensitive), names ≤ 80 chars,
  descriptions ≤ 300, at most 10 levels deep.

## 2. Document management

- **Upload** (Phase 5 workflow, unchanged): select category → send file → title →
  optional description → material type → access level → confirm. Files are
  validated (extension/MIME/magic bytes/size), hashed for duplicate detection,
  staged in `temporary/`, and atomically moved to `documents/` on confirm.
- **Browse**: `📄 فهرست فایل‌ها` with filter buttons `🗂 همه / 🟢 فعال / 🚫 غیرفعال
  / ⚠️ بدون فایل` and pagination (8 per page). `⚠️` marks rows whose stored file
  is missing from disk.
- **Search**: `🔍 جستجوی عنوان` searches titles and descriptions (first 8 hits).
- **Review queue**: `♻️ بازگرداندن فایل‌های غیرفعال` lists deactivated documents;
  open one and press `♻️ بازیابی فایل` to restore it.
- **Edit**: title, description (send blank to clear), category, material type,
  access level (`عمومی` / `ویژه دانشجویان علوم پزشکی اصفهان`). Every change is
  audited.
- **Deactivate / restore**: soft delete — hidden from the library, restorable.
- **Delete permanently**: only after an explicit confirmation screen; removes the
  DB row (and its download log rows) and the stored file.
- **Download counts** are shown on the detail screen, and the statistics screen
  ranks the top files.

## 3. User management

- **Search** by numeric Telegram ID (`6094930586`) or username (`@ali`, case
  insensitive); plain text falls back to a substring search.
- **Profile**: Telegram ID, username, name, self-declared student status, ban
  status + reason, registration date, last activity, download count, and the
  admin note.
- **Student override**: `✏️ تغییر وضعیت دانشجویی` → student / non-student /
  reset to *unanswered*. This never claims verification — the status is
  self-declared, and the change is recorded as `user_student_override`.
- **Ban / unban**: `🚫 مسدودسازی` collects an optional reason, then asks for
  confirmation; `✅ رفع مسدودی` confirms before applying. The profile then shows
  the reason and the ban date.
- **What a ban blocks.** The check runs *before* feature code on every ordinary
  path — `/start`, `/help`, `/library`, the persistent library reply button, all
  library callbacks
  (navigation and delivery) and the onboarding callbacks. The user receives a
  Persian ban screen with the reason; no file is sent and no download is
  counted. Unbanning restores access on the next interaction.
- **Ban metadata:** `is_banned`, `ban_reason`, `banned_at`, plus an
  `admin_actions` row naming the administrator who applied or lifted the ban.
- **Administrators are exempt** from the ban gate, so a mistakenly banned admin
  can still open `/admin` and lift the ban. Manage this carefully: the exemption
  is by `ADMIN_IDS`, not by a button.
- **Notes**: `📝 یادداشت مدیر` stores one free-text note per user (≤ 500 chars);
  send `-` to remove it.
- Lists: `🕒 کاربران اخیر`, `🚫 کاربران مسدود`, `🎓 دانشجویان`, paginated.

## 4. Content management

`📝 مدیریت محتوا` is the content-oriented hub: it links to category management
and the document metadata editor. New files are uploaded from section 3
(`افزودن فایل`), which is reachable from here in one tap.

## 5. Statistics

**`📊 آمار` → the snapshot screen**, refreshed with `🔄 به‌روزرسانی`:

- **Users** — total, students (self-declared), others, unanswered, banned, and
  active users **today (24 h)**, **this week (7 days)** and **this month
  (30 days)**, all computed in SQL.
- **Library** — documents (active/inactive, public/restricted, total size),
  categories (active/inactive, depth), downloads (24 h / 7 days / 30 days / all
  time), a 7-day download series, and the top-5 most downloaded files.
- **Storage** — documents directory, files on disk, SQLite size, audit count.

**`🗂 فایل‌ها به تفکیک دسته`** lists active documents per category (empty
categories included), and **`🕒 فعالیت‌های اخیر`** opens the activity feed:
recent registrations, recent downloads (reader + document title) and recent
administrative actions, each paginated with `◀️ قبلی` / `بعدی ▶️`.

Searching users: a typed **numeric ID** or **exact username** opens that profile
immediately. Anything else is a substring search and comes back as a paginated
result list; opening a result keeps the query, so paging back works without
retyping it.

## 6. Audit log

Every mutation writes an append-only row to `admin_actions` (action name,
target id, details, admin id, timestamp). `🧾 گزارش اقدامات` renders the newest
records with Persian labels and local timestamps, paginated (10 per page).
Examples recorded: `document_upload`, `document_delete`, `category_create`,
`category_deactivate`, `user_ban`, `user_unban`, `user_student_override`,
`document_change_access`, and more. You can also query the table directly:

```sql
SELECT created_at, admin_telegram_id, action, target_id, details
FROM admin_actions ORDER BY id DESC LIMIT 50;
```

## Conversation flow & state

Multi-step operations share one maintainable mechanism
(`handlers/admin_core.py::PromptManager`):

- One active prompt per admin, tagged by *kind* (create-name, rename, order,
  description, search, ban reason, note, upload steps, document edits).
- Prompts expire after 30 minutes; starting another prompt, opening the panel,
  or navigating clears them, so a stale keyboard cannot apply old text to a new
  action.
- Every prompt screen carries `❌ لغو`; nothing destructive happens without a
  confirmation screen.
- Actions are routed through a single `AdminRouter` (declarative
  `action → handler` table with typed arguments), so no two modules duplicate
  dispatch logic. Handlers render screens; services own the rules and audit.
- All text is HTML-escaped before it is sent (titles, descriptions, notes and
  usernames echoed back), so an admin-entered `<` or `&` can never break a
  message or inject formatting.

## Configuration

```
ADMIN_IDS=6094930586,163670493     # comma-separated Telegram user IDs
```

Admins do not need to complete ordinary onboarding (channel membership, student
question) to use `/admin`; the panel stays reachable before and after.
