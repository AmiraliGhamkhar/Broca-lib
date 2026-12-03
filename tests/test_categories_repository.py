"""Categories repository tests: hierarchy, cycles, ordering, deletion guards."""

from __future__ import annotations

import pytest

from broca_bot.repositories.errors import CategoryValidationError, IntegrityViolationError


def test_create_root_category(repos):
    category = repos.categories.create("علوم پایه")
    assert category.parent_id is None
    assert category.is_active is True


def test_nested_hierarchy(repos):
    root = repos.categories.create("علوم پایه")
    child = repos.categories.create("آناتومی", parent_id=root.id)
    grandchild = repos.categories.create("سر و گردن", parent_id=child.id)

    assert child.parent_id == root.id
    assert grandchild.parent_id == child.id
    assert [c.id for c in repos.categories.list_roots()] == [root.id]
    assert [c.id for c in repos.categories.list_children(root.id)] == [child.id]
    assert [c.id for c in repos.categories.list_children(child.id)] == [grandchild.id]


def test_self_parent_rejected(repos):
    category = repos.categories.create("x")
    with pytest.raises(CategoryValidationError):
        repos.categories.set_parent(category.id, category.id)


def test_cycle_rejected(repos):
    a = repos.categories.create("a")
    b = repos.categories.create("b", parent_id=a.id)
    with pytest.raises(CategoryValidationError):
        repos.categories.set_parent(a.id, b.id)  # a -> b -> a would be a cycle


def test_missing_parent_rejected(repos):
    with pytest.raises(CategoryValidationError):
        repos.categories.create("x", parent_id=9999)


def test_sort_order_respected(repos):
    repos.categories.create("b", sort_order=2)
    repos.categories.create("a", sort_order=1)
    assert [c.name for c in repos.categories.list_roots()] == ["a", "b"]


def test_delete_with_children_blocked(repos):
    root = repos.categories.create("root")
    repos.categories.create("child", parent_id=root.id)
    with pytest.raises(IntegrityViolationError):
        repos.categories.delete(root.id)


def test_delete_leaf_category(repos):
    category = repos.categories.create("leaf")
    repos.categories.delete(category.id)
    assert repos.categories.get_by_id(category.id) is None


def test_set_active_hides_from_listing(repos):
    category = repos.categories.create("x")
    repos.categories.set_active(category.id, False)
    assert repos.categories.get_by_id(category.id).is_active is False
    assert repos.categories.list_roots() == []
    assert len(repos.categories.list_all(active_only=False)) == 1


def test_update_name_and_description(repos):
    category = repos.categories.create("old")
    repos.categories.update(category.id, name="new", description="desc")
    updated = repos.categories.get_by_id(category.id)
    assert updated.name == "new"
    assert updated.description == "desc"
