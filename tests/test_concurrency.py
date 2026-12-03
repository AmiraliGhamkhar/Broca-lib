"""Concurrency safety: serialized writes, no lost updates, async compatibility.

These prove the connection-per-transaction + WAL + busy_timeout design is safe
when many handlers/threads hit the database at once.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from broca_bot.repositories import create_repositories


def test_concurrent_user_creation_threads(db):
    repos = create_repositories(db)

    def create_user(i: int):
        return repos.users.create(1000 + i)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(create_user, range(40)))

    assert repos.users.count() == 40


def test_concurrent_download_counter_no_lost_updates(db):
    repos = create_repositories(db)
    user = repos.users.create(1)
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d", file_name="f", stored_file_path="f", category_id=category.id
    )

    def record(_i: int):
        repos.downloads.record_download(user.id, document.id)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(record, range(50)))

    updated = repos.documents.get_by_id(document.id)
    assert updated is not None and updated.download_count == 50
    assert repos.downloads.count_for_document(document.id) == 50


async def test_concurrent_async_via_to_thread(db):
    repos = create_repositories(db)

    async def create(i: int):
        return await asyncio.to_thread(repos.users.create, 2000 + i)

    await asyncio.gather(*(create(i) for i in range(30)))
    assert repos.users.count() == 30


async def test_concurrent_async_mixed_reads_writes(db):
    repos = create_repositories(db)
    category = await asyncio.to_thread(repos.categories.create, "c")

    async def insert(i: int):
        await asyncio.to_thread(
            repos.documents.create,
            title=f"doc{i}",
            file_name=f"f{i}",
            stored_file_path=f"f{i}",
            category_id=category.id,
        )

    async def read():
        return await asyncio.to_thread(repos.documents.list_all)

    await asyncio.gather(*(insert(i) for i in range(20)), read(), read())
    assert len(await asyncio.to_thread(repos.documents.list_all)) == 20
