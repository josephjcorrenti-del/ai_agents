import asyncio
import unittest
from unittest.mock import AsyncMock

from ai_agent_core.task_core import Retryable, State, Task, TaskRun


class TaskTests(unittest.IsolatedAsyncioTestCase):
    def test_budgets(self):
        for limit in (0, -1, True, float("inf")):
            with self.assertRaises(ValueError):
                Task("test", frozenset(), limit)

    async def test_gate_before_action(self):
        task = Task("assemble", frozenset({"build"}), 2, prerequisites=frozenset({"gather"}))
        step = AsyncMock()
        for capabilities in (set(), {"build"}):
            run = TaskRun(task)
            state = await run.execute(step, lambda: False, capabilities=capabilities)
            self.assertEqual(state, State.BLOCKED)
        step.assert_not_awaited()

    async def test_already_done_and_no_replay(self):
        run = TaskRun(Task("done", frozenset(), 1))
        step = AsyncMock()
        self.assertEqual(await run.execute(step, lambda: True, capabilities=set()), State.SUCCEEDED)
        step.assert_not_awaited()
        with self.assertRaises(RuntimeError):
            await run.execute(step, lambda: True, capabilities=set())

    async def test_false_success(self):
        run = TaskRun(Task("verify", frozenset(), 2))
        step = AsyncMock(return_value="success")
        self.assertEqual(await run.execute(step, lambda: False, capabilities=set()), State.FAILED)
        self.assertEqual(step.await_count, 2)

    async def test_retries_bounded(self):
        run = TaskRun(Task("retry", frozenset(), 5, max_retries=1))
        step = AsyncMock(side_effect=Retryable("busy"))
        self.assertEqual(await run.execute(step, lambda: False, capabilities=set()), State.FAILED)
        self.assertEqual(step.await_count, 2)
        self.assertEqual(run.retries, 1)

    async def test_failure_keeps_our_reason_but_not_other_error_text(self):
        for error, detail in ((RuntimeError("harvest unconfirmed (kicked)"), "harvest unconfirmed (kicked)"),
                              (RuntimeError(), "RuntimeError"), (OSError("private address"), "OSError")):
            run = TaskRun(Task("Explain", frozenset(), 1))
            with self.assertRaises(type(error)):
                await run.execute(AsyncMock(side_effect=error), lambda: False, capabilities=set())
            self.assertEqual(run.history[-1].detail, detail)

    async def test_unexpected_failure(self):
        run = TaskRun(Task("stop", frozenset(), 5, max_retries=2))
        with self.assertRaises(ValueError):
            await run.execute(AsyncMock(side_effect=ValueError()), lambda: False, capabilities=set())
        self.assertEqual(run.state, State.FAILED)
        self.assertEqual(run.retries, 0)

    async def test_cancel_active_task(self):
        run = TaskRun(Task("wait", frozenset(), 2))
        started = asyncio.Event()

        async def wait():
            started.set()
            await asyncio.Event().wait()

        worker = asyncio.create_task(run.execute(wait, lambda: False, capabilities=set()))
        await started.wait()
        worker.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await worker
        self.assertEqual(run.state, State.CANCELLED)
