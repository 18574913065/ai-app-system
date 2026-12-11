import asyncio
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class RunHandle:
    user_id: int
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)


class RunRegistry:
    """P0 in-memory run registry; the deployment intentionally uses one API worker."""

    def __init__(self) -> None:
        self._runs: dict[str, RunHandle] = {}
        self._lock = asyncio.Lock()

    async def register(self, run_id: str, user_id: int) -> RunHandle:
        handle = RunHandle(user_id=user_id)
        async with self._lock:
            self._runs[run_id] = handle
        return handle

    async def cancel(
        self, run_id: str, user_id: int
    ) -> Literal["cancelled", "not_found", "forbidden"]:
        async with self._lock:
            handle = self._runs.get(run_id)
            if handle is None:
                return "not_found"
            if handle.user_id != user_id:
                return "forbidden"
            handle.cancelled.set()
            return "cancelled"

    async def remove(self, run_id: str) -> None:
        async with self._lock:
            self._runs.pop(run_id, None)

    async def contains(self, run_id: str) -> bool:
        async with self._lock:
            return run_id in self._runs


run_registry = RunRegistry()
