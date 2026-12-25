"""Remember what the user was shown, and apply exactly that."""

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from wikianywhere.engines.base import Engine, EngineError, FileSummary, Plan, Receipt

LIFETIME = timedelta(minutes=30)
LIMIT = 20


@dataclass(frozen=True)
class Preview:
    """What a change would do. Only a ready one can be applied."""

    ready: bool
    change_id: str | None
    files: list[FileSummary]
    problems: list[str]
    warnings: list[str]


@dataclass(slots=True)
class _Pending:
    plan: Plan
    expires: datetime
    receipt: Receipt | None = None


class Previews:
    """The plans of one wiki that wait for a yes."""

    def __init__(
        self,
        engine: Engine,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        limit: int = LIMIT,
    ) -> None:
        """Apply plans with `engine`."""
        self._engine = engine
        self._clock = clock
        self._limit = limit
        self._pending: OrderedDict[str, _Pending] = OrderedDict()
        self._lock = threading.Lock()
        self._writing = threading.Lock()

    def hold(self, plan: Plan) -> Preview:
        """Keep a plan for a while, if it can be applied."""
        ready = not plan.problems
        if ready:
            with self._lock:
                self._pending[plan.change_id] = _Pending(plan, self._clock() + LIFETIME)
                while len(self._pending) > self._limit:
                    self._pending.popitem(last=False)
        change_id = plan.change_id if ready else None
        return Preview(ready, change_id, plan.files, plan.problems, plan.warnings)

    def apply(self, change_id: str) -> Receipt:
        """Apply a held plan. Asking again returns the first receipt, in case it got lost."""
        with self._lock:
            pending = self._pending.get(change_id)
        if pending is None:
            raise EngineError("no such preview: preview again and use its change_id")
        with self._writing:
            if pending.receipt is None:
                if pending.expires < self._clock():
                    raise EngineError("this preview has expired: preview again")
                pending.receipt = self._engine.apply(pending.plan)
                pending.plan = replace(pending.plan, payload=None)
            return pending.receipt
