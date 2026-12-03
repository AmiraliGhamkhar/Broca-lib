"""Helpers for presenting the dynamic category tree (full path labels)."""

from __future__ import annotations

from broca_bot.repositories.models import Category


def category_paths(categories: list[Category]) -> dict[int, str]:
    """Map each category id to its full path label, e.g. "ریشه / زیر / برگ"."""
    by_id = {c.id: c for c in categories}
    labels: dict[int, str] = {}

    def path(category: Category, seen: frozenset[int]) -> str:
        if category.id in labels:
            return labels[category.id]
        if category.id in seen:
            return category.name  # corrupted cycle: remain usable for admin repair
        parent = by_id.get(category.parent_id) if category.parent_id is not None else None
        label = (
            f"{path(parent, seen | {category.id})} / {category.name}"
            if parent is not None
            else category.name
        )
        labels[category.id] = label
        return label

    for category in categories:
        path(category, frozenset())
    return labels
