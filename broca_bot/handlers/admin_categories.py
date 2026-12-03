"""Admin category handlers: create (nested), rename, describe, move, reorder, (de)activate.

Thin layer over :class:`AdminCategoryService`. Free-text steps (name, description,
order) use the shared :class:`PromptManager`; destructive steps require an
explicit confirmation; every screen has a back/cancel path.
"""

from __future__ import annotations

from broca_bot import texts
from broca_bot.handlers.admin_core import AdminPresenter, render
from broca_bot.keyboards import admin as kbd
from broca_bot.services.admin_categories import MAX_SORT_ORDER, NAME_MAX_LENGTH
from broca_bot.services.admin_common import AdminError
from broca_bot.utils.formatting import parse_non_negative_sqlite_int

NAME = "cat_name"
RENAME = "cat_rename"
DESCRIPTION = "cat_description"
ORDER = "cat_order"

PER_PAGE = 8
LIST_PAGE_SIZE = 20


def register(presenter: AdminPresenter) -> None:
    service = presenter.services.categories

    # --- screens ------------------------------------------------------------

    def list_screen(overview, requested_page: int = 0):
        if not overview.nodes:
            return render(texts.CATEGORY_LIST_EMPTY, kbd.category_menu_keyboard())
        text = texts.CATEGORY_LIST_HEADER.format(
            total=overview.total, active=overview.active, inactive=overview.inactive
        )
        total_pages = max(1, (len(overview.nodes) + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
        page = max(0, min(requested_page, total_pages - 1))
        start = page * LIST_PAGE_SIZE
        buttons = kbd.category_list_keyboard(
            overview.nodes[start : start + LIST_PAGE_SIZE], page, total_pages
        )
        return render(text + texts.CATEGORY_LIST_HINT, buttons)

    async def show_list(event, page_arg: str = "0"):
        return list_screen(await service.overview(event.sender_id), int(page_arg))

    async def show_detail(event, category_id: str, *_args):
        detail = await service.detail(event.sender_id, int(category_id))
        category = detail.summary.category
        text = texts.CATEGORY_DETAIL.format(
            label=detail.label,
            status=(
                texts.CATEGORY_STATUS_ACTIVE
                if category.is_active
                else texts.CATEGORY_STATUS_INACTIVE
            ),
            path=" / ".join(detail.path_names),
            parent=detail.parent_label or texts.CATEGORY_ROOT_LABEL,
            sort_order=category.sort_order,
            description=category.description or texts.CATEGORY_NONE_DESCRIPTION,
            doc_total=detail.summary.doc_total,
            doc_active=detail.summary.doc_active,
            children=detail.summary.children_total,
        )
        return render(text, kbd.category_detail_keyboard(detail))

    # --- create -------------------------------------------------------------

    async def start_create(event, parent_arg: str | None = None):
        if parent_arg is None:
            options = await service.options(event.sender_id)
            page_options, page, total = _paginate(options, 0)
            return render(
                texts.CATEGORY_CREATE_PARENT_PROMPT,
                kbd.category_create_parent_keyboard(page_options, page, total),
            )
        screen = presenter.prompt(
            event,
            NAME,
            texts.CATEGORY_CREATE_NAME_PROMPT.format(max=NAME_MAX_LENGTH),
            kbd.cancel_keyboard("categories"),
            parent=str(parent_arg),
        )
        return render(screen.text, screen.buttons)

    async def show_create_page(event, page_arg: str):
        options = await service.options(event.sender_id)
        page_options, page, total = _paginate(options, int(page_arg))
        return render(
            texts.CATEGORY_CREATE_PARENT_PROMPT,
            kbd.category_create_parent_keyboard(page_options, page, total),
        )

    async def on_name(event, prompt_record):
        parent = prompt_record.extra.get("parent")
        parent_id = None if parent in (None, "root") else int(parent)
        try:
            created = await service.create(event.sender_id, name=event.text, parent_id=parent_id)
        except AdminError as exc:
            if exc.code in {"cat_invalid_name", "cat_duplicate_name", "cat_name_too_long"}:
                # Re-ask instead of dropping the admin out of the prompt.
                screen = presenter.prompt(
                    event,
                    NAME,
                    f"⚠️ {presenter.error_text(exc)}\n\n"
                    + texts.CATEGORY_CREATE_NAME_PROMPT.format(max=NAME_MAX_LENGTH),
                    kbd.cancel_keyboard("categories"),
                    parent=str(parent),
                )
                return render(screen.text, screen.buttons)
            raise
        return render(
            texts.CATEGORY_CREATED.format(name=created.name), kbd.category_menu_keyboard()
        )

    # --- rename / description / order --------------------------------------

    async def start_rename(event, category_id: str):
        screen = presenter.prompt(
            event,
            RENAME,
            texts.CATEGORY_RENAME_PROMPT,
            kbd.cancel_keyboard(f"cat:{category_id}"),
            category_id=category_id,
        )
        return render(screen.text, screen.buttons)

    async def on_rename(event, prompt_record):
        category_id = int(prompt_record.extra["category_id"])
        await service.rename(event.sender_id, category_id, event.text)
        return await show_detail(event, str(category_id))

    async def start_description(event, category_id: str):
        screen = presenter.prompt(
            event,
            DESCRIPTION,
            texts.CATEGORY_DESCRIPTION_PROMPT,
            kbd.cancel_keyboard(f"cat:{category_id}"),
            category_id=category_id,
        )
        return render(screen.text, screen.buttons)

    async def on_description(event, prompt_record):
        category_id = int(prompt_record.extra["category_id"])
        text = (event.text or "").strip()
        await service.set_description(event.sender_id, category_id, None if text == "-" else text)
        return await show_detail(event, str(category_id))

    async def start_order(event, category_id: str):
        screen = presenter.prompt(
            event,
            ORDER,
            texts.CATEGORY_ORDER_PROMPT.format(max=MAX_SORT_ORDER),
            kbd.cancel_keyboard(f"cat:{category_id}"),
            category_id=category_id,
        )
        return render(screen.text, screen.buttons)

    async def on_order(event, prompt_record):
        category_id = int(prompt_record.extra["category_id"])
        raw = (event.text or "").strip()
        order = parse_non_negative_sqlite_int(raw)
        if order is None or order > MAX_SORT_ORDER:
            screen = presenter.prompt(
                event,
                ORDER,
                "⚠️ "
                + texts.ADMIN_ERROR_MESSAGES["cat_invalid_order"].format(max_order=MAX_SORT_ORDER),
                kbd.cancel_keyboard(f"cat:{category_id}"),
                category_id=category_id,
            )
            return render(screen.text, screen.buttons)
        await service.set_sort_order(event.sender_id, category_id, order)
        return await show_detail(event, str(category_id))

    # --- move (re-parent) ---------------------------------------------------

    async def start_move(event, category_id: str, page_arg: str = "0"):
        category_id_int = int(category_id)
        current = await service.require_category(event.sender_id, category_id_int)
        presenter.prompts.clear(event.sender_id)
        options = await service.options(event.sender_id, exclude_subtree_of=category_id_int)
        # Moving to the current parent is a no-op; hide it.
        options = [o for o in options if o[0] != current.parent_id]
        page_options, page, total = _paginate(options, int(page_arg))
        return render(
            texts.CATEGORY_MOVE_PROMPT,
            kbd.category_move_keyboard(category_id_int, page_options, page, total),
        )

    async def on_move(event, category_id: str, parent_arg: str):
        parent_id = None if parent_arg == "root" else int(parent_arg)
        await service.set_parent(event.sender_id, int(category_id), parent_id)
        presenter.prompts.clear(event.sender_id)
        return await show_detail(event, category_id)

    # --- activate / deactivate / delete -------------------------------------

    async def toggle(event, category_id: str):
        category_id_int = int(category_id)
        category = await service.require_category(event.sender_id, category_id_int)
        if not category.is_active:
            updated = await service.activate(event.sender_id, category_id_int)
            return render(
                texts.CATEGORY_ACTIVATED.format(name=updated.name),
                kbd.category_menu_keyboard(),
            )
        detail = await service.detail(event.sender_id, category_id_int)
        return render(
            texts.CATEGORY_DEACTIVATE_CONFIRM.format(
                label=detail.label, doc_total=detail.summary.doc_total
            ),
            kbd.category_confirm_keyboard(
                f"broca:adm:catoffok:{category_id_int}",
                f"broca:adm:cat:{category_id_int}",
                texts.DEACTIVATE_BUTTON,
            ),
        )

    async def confirm_deactivate(event, category_id: str):
        updated = await service.deactivate(event.sender_id, int(category_id))
        return render(
            texts.CATEGORY_DEACTIVATED.format(name=updated.name),
            kbd.category_menu_keyboard(),
        )

    async def start_delete(event, category_id: str):
        category_id_int = int(category_id)
        detail = await service.detail(event.sender_id, category_id_int)
        check = await service.delete_check(event.sender_id, category_id_int)
        if not check.allowed:
            return render(
                texts.CATEGORY_DELETE_BLOCKED.format(
                    doc_total=check.doc_total, children=check.children_total
                ),
                kbd.category_detail_keyboard(detail),
            )
        return render(
            texts.CATEGORY_DELETE_CONFIRM.format(label=detail.label),
            kbd.category_confirm_keyboard(
                f"broca:adm:catdelok:{category_id_int}",
                f"broca:adm:cat:{category_id_int}",
                texts.CATEGORY_DELETE_BUTTON,
            ),
        )

    async def confirm_delete(event, category_id: str):
        category = await service.require_category(event.sender_id, int(category_id))
        try:
            await service.delete(event.sender_id, int(category_id))
        except AdminError as exc:
            if exc.code not in {"cat_not_empty_documents", "cat_not_empty_children"}:
                raise
            check = await service.delete_check(event.sender_id, int(category_id))
            return render(
                texts.CATEGORY_DELETE_BLOCKED.format(
                    doc_total=check.doc_total, children=check.children_total
                ),
                kbd.category_menu_keyboard(),
            )
        return render(
            texts.CATEGORY_DELETED.format(name=category.name), kbd.category_menu_keyboard()
        )

    # --- wiring -------------------------------------------------------------

    presenter.add("catlist", "", show_list)
    presenter.add("catlist", "*", show_list, ints=(True,))
    presenter.add("catnew", "", start_create)
    presenter.add("catnew", "*", start_create, ints=(False,))
    presenter.add("catnewpg", "*", show_create_page, ints=(True,))
    presenter.add("cat", "*", show_detail, ints=(True,))
    presenter.add("catren", "*", start_rename, ints=(True,))
    presenter.add("catdesc", "*", start_description, ints=(True,))
    presenter.add("catord", "*", start_order, ints=(True,))
    presenter.add("catmv", "*", start_move, ints=(True,))
    presenter.add("catmvpg", "*:*", start_move, ints=(True, True))
    presenter.add("catmvok", "*:*", on_move, ints=(True, True))
    presenter.add("catmvok", "*:root", on_move, ints=(True, False))
    presenter.add("catoff", "*", toggle, ints=(True,))
    presenter.add("catoffok", "*", confirm_deactivate, ints=(True,))
    presenter.add("catdel", "*", start_delete, ints=(True,))
    presenter.add("catdelok", "*", confirm_delete, ints=(True,))

    presenter.on_text(NAME, on_name)
    presenter.on_text(RENAME, on_rename)
    presenter.on_text(DESCRIPTION, on_description)
    presenter.on_text(ORDER, on_order)


def _paginate(options, page: int):
    total = max(1, (len(options) + PER_PAGE - 1) // PER_PAGE)
    page = max(0, min(page, total - 1))
    return options[page * PER_PAGE : (page + 1) * PER_PAGE], page, total
