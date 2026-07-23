import pytest

from worker.main import noop


@pytest.mark.asyncio
async def test_noop_returns_ok():
    assert await noop(ctx={}) == "ok"


@pytest.mark.asyncio
async def test_noop_roundtrips_through_queue():
    from shared.queue import get_arq_pool

    try:
        pool = await get_arq_pool()
    except Exception as exc:
        pytest.skip(f"redis not reachable in this environment: {exc}")
    try:
        job = await pool.enqueue_job("noop")
        assert job is not None
    finally:
        await pool.close()
