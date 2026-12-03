"""Admin category management: browsing, creating, editing, ordering, (de)activation.

Normalization, sibling-name uniqueness, and audit recording live here; hierarchy
invariants (self-parent, cycles, missing parents) stay in
``CategoriesRepository`` — the admin layer never re-implements them.

**Deletion policy.** A category is never hard-deleted through the panel when it
still contains documents (directly or in a subtree) or child categories; the
admin is offered deactivation instead (soft delete, hidden from the library but
preserved with every document intact). Hard deletion is only possible while a
category has no documents anywhere in its subtree, no children, and an explicit
confirmation was given.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from broca_bot.repositories import Repositories
from broca_bot.repositories.errors import CategoryValidationError, IntegrityViolationError
from broca_bot.repositories.models import Category, CategorySummary
from broca_bot.services.admin_common import AdminError, AdminService
from broca_bot.services.category_tree import category_paths

# Generous Persian limits: these bound message size, not linguistic rules.
NAME_MAX_LENGTH = 80
DESCRIPTION_MAX_LENGTH = 300
MAX_CATEGORY_DEPTH = 10
MAX_SORT_ORDER = 999_999

# High impact enough to warrant an explicit confirmation before deactivating.
CONFIRM_DEACTIVATION_WITH_CONTENT = True


@dataclass(frozen=True)
class CategoryNodeView:
    """One rendered row in the category browser."""

    category: Category
    label: str  # full path, e.g. "علوم پایه / ترم اول"
    depth: int
    doc_total: int  # documents directly in the category
    children_total: int


@dataclass(frozen=True)
class CategoryOverview:
    nodes: list[CategoryNodeView]
    total: int
    active: int
    inactive: int


@dataclass(frozen=True)
class CategoryDetail:
    summary: CategorySummary
    label: str
    parent_label: str | None
    path_names: list[str]


@dataclass(frozen=True)
class DeleteCheck:
    """Why a hard delete is (not) allowed."""

    allowed: bool
    doc_total: int  # documents in the subtree
    children_total: int


class AdminCategoryService(AdminService):
    def __init__(self, repos: Repositories, settings) -> None:
        super().__init__(repos, settings)

    # --- browsing -----------------------------------------------------------

    async def overview(self, admin_id: int) -> CategoryOverview:
        self._authorize(admin_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        labels = category_paths(categories)
        depth = _depths(categories)
        counts = await asyncio.to_thread(self._all_counts, categories)
        nodes = [
            CategoryNodeView(
                category=category,
                label=labels[category.id],
                depth=depth[category.id],
                doc_total=counts[category.id][0],
                children_total=counts[category.id][1],
            )
            for category in categories
        ]
        nodes.sort(key=lambda node: _tree_sort_key(categories, node))
        active = sum(1 for c in categories if c.is_active)
        return CategoryOverview(
            nodes=nodes, total=len(categories), active=active, inactive=len(categories) - active
        )

    def _all_counts(self, categories: list[Category]) -> dict[int, tuple[int, int]]:
        return {c.id: self._repos.categories.document_counts(c.id) for c in categories}

    async def children_count(self, admin_id: int, category_id: int) -> int:
        self._authorize(admin_id)
        return await asyncio.to_thread(self._repos.categories.children_count, category_id)

    async def detail(self, admin_id: int, category_id: int) -> CategoryDetail:
        self._authorize(admin_id)
        summary = await asyncio.to_thread(self._repos.categories.summary, category_id)
        if summary is None:
            raise AdminError("cat_not_found")
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        labels = category_paths(categories)
        by_id = {c.id: c for c in categories}
        parent_label = None
        if summary.category.parent_id is not None:
            parent_label = labels.get(summary.category.parent_id)
        names: list[str] = []
        current: Category | None = summary.category
        while current is not None:
            names.append(current.name)
            current = by_id.get(current.parent_id) if current.parent_id is not None else None
        return CategoryDetail(
            summary=summary,
            label=labels[category_id],
            parent_label=parent_label,
            path_names=list(reversed(names)),
        )

    async def options(self, admin_id: int, *, exclude_subtree_of: int | None = None):
        """Active categories as ``(id, full label, depth)`` for pickers.

        ``exclude_subtree_of`` removes a category and its descendants so an admin
        cannot pick an impossible parent (the walk that would create a cycle).
        """
        self._authorize(admin_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=True)
        blocked: set[int] = set()
        if exclude_subtree_of is not None:
            blocked = _subtree_ids(categories, exclude_subtree_of)
        labels = category_paths(categories)
        depth = _depths(categories)
        return [
            (c.id, labels[c.id], depth[c.id]) for c in categories if c.id not in blocked
        ]

    # --- create / edit ------------------------------------------------------

    async def create(
        self,
        admin_id: int,
        *,
        name: str,
        description: str | None = None,
        parent_id: int | None = None,
    ) -> Category:
        admin = self._authorize(admin_id)
        clean_name = _clean_name(name)
        clean_description = _clean_description(description)
        if parent_id is not None:
            category = await asyncio.to_thread(self._repos.categories.get_by_id, parent_id)
            if category is None or not category.is_active:
                raise AdminError("cat_invalid_parent")
            categories = await asyncio.to_thread(
                self._repos.categories.list_all, active_only=False
            )
            parent_depth = _depths(categories).get(parent_id, 0)
            if parent_depth + 1 >= MAX_CATEGORY_DEPTH:
                raise AdminError("cat_too_deep")
        duplicate = await asyncio.to_thread(
            self._repos.categories.nickname_exists, clean_name, parent_id
        )
        if duplicate:
            raise AdminError("cat_duplicate_name")
        try:
            created = await asyncio.to_thread(
                self._repos.categories.create,
                clean_name,
                description=clean_description,
                parent_id=parent_id,
            )
        except CategoryValidationError:
            raise AdminError("cat_invalid_parent") from None
        except IntegrityViolationError:
            raise AdminError("cat_conflict") from None
        await self._audit(
            admin,
            "category_create",
            target_id=created.id,
            details=clean_name if parent_id is None else f"{clean_name} (parent={parent_id})",
        )
        return created

    async def rename(self, admin_id: int, category_id: int, name: str) -> Category:
        admin = self._authorize(admin_id)
        current = await self._require(admin_id, category_id)
        clean_name = _clean_name(name)
        if clean_name == current.name:
            return current
        duplicate = await asyncio.to_thread(
            self._repos.categories.nickname_exists,
            clean_name,
            current.parent_id,
            exclude_id=category_id,
        )
        if duplicate:
            raise AdminError("cat_duplicate_name")
        await asyncio.to_thread(
            self._repos.categories.update, category_id, name=clean_name
        )
        await self._audit(
            admin,
            "category_rename",
            target_id=category_id,
            details=f"{current.name} -> {clean_name}",
        )
        return await self._require(admin_id, category_id)

    async def set_description(
        self, admin_id: int, category_id: int, description: str | None
    ) -> Category:
        admin = self._authorize(admin_id)
        await self._require(admin_id, category_id)
        clean = _clean_description(description)
        await asyncio.to_thread(
            self._repos.categories.update, category_id, description=clean or ""
        )
        await self._audit(
            admin, "category_description", target_id=category_id, details=clean
        )
        return await self._require(admin_id, category_id)

    async def set_parent(self, admin_id: int, category_id: int, parent_id: int | None) -> Category:
        admin = self._authorize(admin_id)
        current = await self._require(admin_id, category_id)
        if parent_id is not None:
            parent = await asyncio.to_thread(self._repos.categories.get_by_id, parent_id)
            if parent is None or not parent.is_active:
                raise AdminError("cat_invalid_parent")
            categories = await asyncio.to_thread(
                self._repos.categories.list_all, active_only=False
            )
            depth = _depths(categories).get(parent_id, 0)
            subtree_height = _subtree_height(categories, category_id)
            if depth + 1 + subtree_height >= MAX_CATEGORY_DEPTH:
                raise AdminError("cat_too_deep")
            duplicate = await asyncio.to_thread(
                self._repos.categories.nickname_exists,
                current.name,
                parent_id,
                exclude_id=category_id,
            )
            if duplicate:
                raise AdminError("cat_duplicate_name")
        try:
            await asyncio.to_thread(
                self._repos.categories.set_parent, category_id, parent_id
            )
        except CategoryValidationError:
            raise AdminError("cat_cycle") from None
        await self._audit(
            admin,
            "category_move",
            target_id=category_id,
            details=f"parent={parent_id if parent_id is not None else 'root'}",
        )
        return await self._require(admin_id, category_id)

    async def set_sort_order(self, admin_id: int, category_id: int, sort_order: int) -> Category:
        admin = self._authorize(admin_id)
        await self._require(admin_id, category_id)
        if not 0 <= sort_order <= MAX_SORT_ORDER:
            raise AdminError("cat_invalid_order")
        await asyncio.to_thread(
            self._repos.categories.update, category_id, sort_order=sort_order
        )
        await self._audit(
            admin, "category_reorder", target_id=category_id, details=str(sort_order)
        )
        return await self._require(admin_id, category_id)

    async def activate(self, admin_id: int, category_id: int) -> Category:
        admin = self._authorize(admin_id)
        category = await self._require(admin_id, category_id)
        if category.is_active:
            return category
        # Reactivating under an inactive parent would leave an unreachable node.
        if category.parent_id is not None:
            parent = await asyncio.to_thread(
                self._repos.categories.get_by_id, category.parent_id
            )
            if parent is None or not parent.is_active:
                raise AdminError("cat_parent_inactive")
        await asyncio.to_thread(self._repos.categories.set_active, category_id, True)
        await self._audit(admin, "category_activate", target_id=category_id)
        return await self._require(admin_id, category_id)

    async def deactivate(self, admin_id: int, category_id: int) -> Category:
        admin = self._authorize(admin_id)
        category = await self._require(admin_id, category_id)
        if not category.is_active:
            return category
        await asyncio.to_thread(self._repos.categories.set_active, category_id, False)
        await self._audit(
            admin,
            "category_deactivate",
            target_id=category_id,
            details=category.name,
        )
        return await self._require(admin_id, category_id)

    # --- deletion safety ----------------------------------------------------

    async def delete_check(self, admin_id: int, category_id: int) -> DeleteCheck:
        self._authorize(admin_id)
        await self._require(admin_id, category_id)
        doc_total, _active = await asyncio.to_thread(
            self._repos.categories.subtree_document_counts, category_id
        )
        children = await asyncio.to_thread(
            self._repos.categories.children_count, category_id
        )
        return DeleteCheck(
            allowed=doc_total == 0 and children == 0,
            doc_total=doc_total,
            children_total=children,
        )

    async def delete(self, admin_id: int, category_id: int) -> None:
        """Hard delete, only when the whole subtree is empty (see module doc)."""
        admin = self._authorize(admin_id)
        category = await self._require(admin_id, category_id)
        check = await self.delete_check(admin_id, category_id)
        if check.doc_total > 0:
            raise AdminError("cat_not_empty_documents")
        if check.children_total > 0:
            raise AdminError("cat_not_empty_children")
        try:
            await asyncio.to_thread(self._repos.categories.delete, category_id)
        except IntegrityViolationError:
            # Raced with a concurrent insert; the invariant still holds.
            raise AdminError("cat_not_empty_documents") from None
        await self._audit(admin, "category_delete", target_id=category_id, details=category.name)

    async def category_label(self, admin_id: int, category_id: int) -> str:
        self._authorize(admin_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        return category_paths(categories).get(category_id, "—")

    async def require_category(self, admin_id: int, category_id: int) -> Category:
        self._authorize(admin_id)
        return await self._require(admin_id, category_id)

    async def _require(self, admin_id: int, category_id: int) -> Category:
        self._authorize(admin_id)
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None:
            raise AdminError("cat_not_found")
        return category


# --- normalization / tree helpers ------------------------------------------


def _clean_name(name: str) -> str:
    clean = " ".join(name.split())
    if not clean:
        raise AdminError("cat_invalid_name")
    if len(clean) > NAME_MAX_LENGTH:
        raise AdminError("cat_name_too_long")
    return clean


def _clean_description(description: str | None) -> str | None:
    if description is None:
        return None
    clean = " ".join(description.split())
    if not clean:
        return None
    if len(clean) > DESCRIPTION_MAX_LENGTH:
        raise AdminError("cat_description_too_long")
    return clean


def _depths(categories: list[Category]) -> dict[int, int]:
    """Depth of each category (roots are 0); cycle-safe."""
    by_id = {c.id: c for c in categories}
    depths: dict[int, int] = {}

    def depth(category: Category, seen: frozenset[int]) -> int:
        if category.id in depths:
            return depths[category.id]
        parent = by_id.get(category.parent_id) if category.parent_id is not None else None
        if parent is None or parent.id in seen:
            depths[category.id] = 0
        else:
            depths[category.id] = depth(parent, seen | {category.id}) + 1
        return depths[category.id]

    for category in categories:
        depth(category, frozenset())
    return depths


def _subtree_ids(categories: list[Category], root_id: int) -> set[int]:
    children: dict[int, list[int]] = {}
    for category in categories:
        if category.parent_id is not None:
            children.setdefault(category.parent_id, []).append(category.id)
    result: set[int] = set()
    stack = [root_id]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(children.get(current, []))
    return result


def _subtree_height(categories: list[Category], root_id: int) -> int:
    """Edges on the longest path from *root_id* down to a leaf (0 = leaf)."""
    children: dict[int, list[int]] = {}
    for category in categories:
        if category.parent_id is not None:
            children.setdefault(category.parent_id, []).append(category.id)
    best = 0
    stack: list[tuple[int, int]] = [(root_id, 0)]
    seen: set[int] = set()
    while stack:
        current, height = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        best = max(best, height)
        for child in children.get(current, []):
            stack.append((child, height + 1))
    return best


def _tree_sort_key(categories: list[Category], node: CategoryNodeView) -> tuple:
    """Depth-first order following (sort_order, name), so the list mirrors the tree."""
    by_id = {c.id: c for c in categories}
    ancestors: list[Category] = []
    current: Category | None = node.category
    seen: set[int] = set()
    while current is not None and current.id not in seen:
        seen.add(current.id)
        ancestors.append(current)
        current = by_id.get(current.parent_id) if current.parent_id is not None else None
    key: list[tuple] = []
    for ancestor in reversed(ancestors):
        key.append((ancestor.sort_order, ancestor.name))
    return tuple(key)
