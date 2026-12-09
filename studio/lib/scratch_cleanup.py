"""Idle-only collection through Continuum's ownership-aware scratch API.

Never walk temp directories ourselves: the backend owns file leases, identity
checks and the queue mutex needed to distinguish scratch from recoverable runs.
"""
import asyncio

import httpx


async def collect(client, comfy_url):
    base = comfy_url.rstrip('/') + '/h3-continuum/storage/'
    response = await client.get(base + 'status')
    if response.status_code in (404, 403):
        return None
    response.raise_for_status()
    state = response.json()
    if state.get('busy') or state.get('read_only'):
        return None
    if not any(row.get('deletable_bytes', 0) > 0 for row in state.get('roots', [])):
        return None
    # The POST rechecks idleness under the backend queue lock. A render may
    # have started since the GET; a 409 is an ordinary skipped collection.
    response = await client.post(base + 'cleanup', json={})
    if response.status_code in (409, 403, 404):
        return None
    response.raise_for_status()
    return response.json()


async def run(comfy_url, studio_busy, logger, interval=60):
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            try:
                if not studio_busy():
                    result = await collect(client, comfy_url)
                    if result:
                        rows = result.get('roots', [])
                        removed = sum(row.get('removed_bytes', 0) for row in rows)
                        if removed:
                            logger.info('temporary storage auto-cleaned', bytes=removed,
                                        files=sum(row.get('removed_files', 0) for row in rows))
                        errors = [error for row in rows for error in row.get('errors', [])]
                        if errors:
                            logger.warn('temporary storage cleanup retained files', errors=errors)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Offline/older Comfy must not stop Studio or its queue.
                logger.warn('temporary storage auto-clean skipped', err=exc)
            await asyncio.sleep(interval)
