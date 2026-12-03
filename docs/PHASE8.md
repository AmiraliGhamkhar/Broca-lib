# Phase 8 plan — integrated user experience

This document records the historical Phase 8 starting point and proposals. See
[the status below](#status-delivered) and [AUDIT.md](AUDIT.md) for what the
current implementation does and does not guarantee.

## Historical audit findings (verified at the time)

1. **Document in a deactivated category is deliverable by ID.** `request_document`
   checks `documents.is_active` and the access level, but never that the
   document's category (and every ancestor) is active. Verified: a student's
   forged `broca:lib:doc:<id>` on a document whose category was deactivated
   still returns `GRANTED`. This is exactly the "direct document identifiers"
   hole the brief forbids.
2. **"Repeated requests / replayed requests" are unbounded.** The same callback
   can be pressed any number of times; each press re-sends the file and writes a
   download row. Verified: 5/5 replays granted.
3. **"Old callback messages" are not handled.** A stale `broca:lib:*` press
   either re-delivers (documents) or silently reloads a view that may no longer
   match what was on screen.
4. **Admin "مدیریت محتوا" is a duplicate menu.** It only links back to
   Category/Document management, which are already top-level. Brief: "No
   duplicate menus."
5. **Category lists are unbounded** (no pagination in `home_keyboard` /
   `category_keyboard`).
6. **`/help` and `/membership` duplicate each other** (`/help` lists commands;
   `/membership` re-runs the gate). Keep one obvious "check access" affordance.
7. `HOME_BUTTON` ("🏠 خانه") is used inside the library where it means "library
   home", not the bot start — inconsistent with the brief's label consistency.

## Work

### Security (highest priority)
- Add `categories.is_visible(category_id)` (recursive CTE, one query; shipped
  under this name — the plan below says `path_is_active`).
- `request_document` validates the **whole chain**: document active, category
  chain active, access level, ban/membership/student status re-checked at the
  moment of delivery (already `recheck`, keep).
- Add `LibraryService.claim_delivery(telegram_id, document_id)` — a short-lived
  per-user delivery claim that makes a *specific* callback usable once. Replays
  and old messages are rejected with a clear Persian message; the keyboard is
  re-rendered so the user can ask again deliberately.
- Bind the document to the view that produced the button (navigation context):
  a document callback is only valid while it is reachable from the category the
  user is standing in.

### UX coherence
- Remove the duplicate content menu; single-level panel with canonical labels.
- Paginate library category lists (6 per page) with consistent PREV/NEXT.
- Consistent button vocabulary: `BACK_BUTTON`, `HOME_BUTTON`, `LIBRARY_BUTTON`,
  `PREV/NEXT`, `CANCEL`. No mixed wording.
- Every nested screen gets Back; library screens get Home.
- Clear empty states for home/category/search-results.
- Collapse `/help` into a single short guide + `/start` pointer; drop the
  separate `/membership` command in favour of the "بررسی دسترسی" button that
  already exists on onboarding screens.
- Expired/foreign callbacks answered with an alert + recovered screen, never a
  silent no-op.

### Integration
- One access-decision path (onboarding gate) and one document-validity path
  (`request_document`) used by every caller — no duplicated rules in handlers.
- Tests: cross-module integration tests covering the full user flow, the
  replay/stale-callback attacks, and the admin flow end-to-end.

## Status: delivered

The integrated flow is covered offline by `tests/test_phase8_integration.py`.
This is a historical plan, not a guarantee that every proposed item was built:
`CategoriesRepository.is_visible` checks the category chain, while
`LibraryService.begin_delivery`/`release_delivery` provides only a 3-second,
in-process cooldown. Document callbacks are not bound to a specific view or
made permanently single-use. Text screens use `handlers/rendering.py`; file
captions and callback alerts are sent as plain text. See [AUDIT.md](AUDIT.md)
for the current security and operational limitations.
