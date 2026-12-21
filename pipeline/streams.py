"""Server-sent events without one database poll per open stream.

One poller per tenant asks for the newest event number while anybody listens. A stream only queries when that number
passes its own cursor, and always reads from the cursor, so nothing is lost or repeated whatever the timing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from uuid import UUID

from anyio import to_thread
from fastapi.encoders import jsonable_encoder
from psycopg import Error

from pipeline.history import event_view
from pipeline.persistence import Persistence

LOG = logging.getLogger(__name__)
POLL_S = 0.5
KEEPALIVE_S = 10
PAGE = 100


class _Tenant:
    def __init__(self):
        self.head, self.listeners, self.changed, self.failed, self.task = 0, 0, asyncio.Event(), False, None

    def wake(self) -> None:
        self.changed.set()
        self.changed = asyncio.Event()


class EventFeed:
    def __init__(self, database: Persistence):
        self.database, self.open_streams = database, 0
        self._tenants: dict[UUID, _Tenant] = {}

    async def close(self) -> None:
        for state in list(self._tenants.values()):
            if state.task is not None:
                state.task.cancel()

    async def _poll(self, tenant: UUID, state: _Tenant) -> None:
        while state.listeners:
            try:
                head = await to_thread.run_sync(self.database.last_event, tenant)
                state.failed = False
            except Error as exc:
                LOG.warning("event feed cannot read the database: %s", type(exc).__name__)
                state.failed, head = True, state.head
                state.wake()                                   # streams end; clients reconnect from their cursor
            if head > state.head:
                state.head = head
                state.wake()
            await asyncio.sleep(POLL_S)
        self._tenants.pop(tenant, None)

    async def stream(self, tenant: UUID, cursor: int, rows: list[dict], subject: UUID | None, seconds: float):
        state = self._tenants.get(tenant)
        if state is None:
            state = self._tenants[tenant] = _Tenant()
        state.listeners += 1
        self.open_streams += 1
        if state.task is None:
            state.task = asyncio.create_task(self._poll(tenant, state))
        deadline = time.monotonic() + seconds
        try:
            yield ": open\n\n"                                 # a proxy may hold the headers back until the first bytes
            while True:
                for row in rows:
                    cursor = row["sequence"]
                    yield f"id: {cursor}\ndata: {json.dumps(jsonable_encoder(event_view(row)))}\n\n"
                changed, seen = state.changed, state.head
                left = deadline - time.monotonic()
                if left <= 0 or state.failed:
                    return
                if len(rows) < PAGE and seen <= cursor:
                    try:
                        await asyncio.wait_for(changed.wait(), min(left, KEEPALIVE_S))
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        rows = []
                        continue
                    if state.failed:
                        return
                seen = state.head
                rows = await to_thread.run_sync(self.database.events, tenant, cursor, PAGE, subject)
                if len(rows) < PAGE:
                    cursor = max(cursor, seen)                 # events of other subjects up to here were skipped
        except Error:
            return                                             # the client reconnects from its last event
        finally:
            state.listeners -= 1
            self.open_streams -= 1
