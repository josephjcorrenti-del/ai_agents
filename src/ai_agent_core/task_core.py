"""Bounded task execution. Callers supply both the objective and the work."""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from uuid import uuid4


class State(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    BLOCKED = "blocked"
    RETRYING = "retrying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Task:
    objective: str
    required: frozenset[str]
    max_steps: int
    max_retries: int = 0
    prerequisites: frozenset[str] = frozenset()

    def __post_init__(self):
        if type(self.max_steps) is not int or type(self.max_retries) is not int:
            raise ValueError("Budgets must be integers")
        if not self.objective.strip() or self.max_steps < 1 or self.max_retries < 0:
            raise ValueError("Invalid objective or execution budget")


@dataclass(frozen=True)
class Event:
    timestamp: str
    state: State
    step: int
    detail: str


class TaskBlocked(Exception):
    """A known prerequisite is missing. Do not retry automatically."""
    def __init__(self, detail="", reason=None):
        super().__init__(detail)
        self.reason = reason  # Stable code for decisions. The detail is for people.


class Retryable(Exception):
    """Only raise when another attempt is explicitly safe."""


class TaskRun:
    def __init__(self, task: Task):
        self.task = task
        self.id = str(uuid4())
        self.steps = 0
        self.retries = 0
        self.reason = None  # Code of the block that ended the task.
        self._events: list[Event] = []
        self._record(State.PENDING, task.objective)

    @property
    def history(self):
        return tuple(self._events)

    @property
    def state(self):
        return self._events[-1].state

    def _record(self, state, detail):
        stamp = datetime.now(timezone.utc).isoformat()
        self._events.append(Event(stamp, state, self.steps, detail))
        return state

    async def execute(self, step: Callable[[], Awaitable[str]], achieved: Callable[[], bool],
                      *, capabilities, completed=frozenset()):
        """A step may attempt one action. Check success from observed state."""
        if self.state != State.PENDING:
            raise RuntimeError("A task run can only start once")
        for label, missing in (("capabilities", self.task.required - capabilities),
                               ("prerequisites", self.task.prerequisites - completed)):
            if missing:
                return self._record(State.BLOCKED, f"Missing {label}: {', '.join(sorted(missing))}")
        self._record(State.RUNNING, "Started")
        try:
            while not achieved():
                if self.steps >= self.task.max_steps:
                    return self._record(State.FAILED, "Step budget exhausted")
                await asyncio.sleep(0)
                self.steps += 1
                try:
                    detail = await step()
                except Retryable as error:
                    if self.retries >= self.task.max_retries or self.steps >= self.task.max_steps:
                        return self._record(State.FAILED, f"Retry unavailable: {error}")
                    self.retries += 1
                    self._record(State.RETRYING, str(error))
                    continue
                self._record(State.RUNNING, detail)
            return self._record(State.SUCCEEDED, "Objective verified")
        except TaskBlocked as blocked:
            self.reason = blocked.reason
            return self._record(State.BLOCKED, str(blocked))
        except asyncio.CancelledError:
            self._record(State.CANCELLED, "Cancelled by caller")
            raise
        except Exception as error:
            # Our own stops explain themselves. Other errors may quote private details.
            explained = isinstance(error, RuntimeError) and str(error)
            self._record(State.FAILED, explained or type(error).__name__)
            raise
