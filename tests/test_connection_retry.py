import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from minecraft_interface import player


def failure(stage="before-login", kind="ECONNRESET"):
    return [dict(event="end", result=dict(failure="client-error", stage=stage, kind=kind))]


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_repeat_after_login_or_uncertain_failure(self):
        with patch.object(player, "exchange", AsyncMock()) as exchange:
            for events in (failure("spawn"), failure("action"), failure("login"),
                           [dict(event="login")] + failure(), failure(kind="unknown"),
                           failure(kind="http-429"), failure(kind="http-401"), []):
                self.assertIs(await player.connect_once_more({}, None, events), events)
            exchange.assert_not_awaited()

    async def test_one_retry_even_if_it_fails_again(self):
        req = dict(config=dict(version="1.21.1"))
        status = SimpleNamespace(version="1.21.1", protocol=767)
        with patch.object(player, "exchange", AsyncMock(return_value=failure())) as exchange, \
                patch.object(player, "ensure_ready", AsyncMock(return_value=status)), \
                patch.object(player.asyncio, "sleep", AsyncMock()) as sleep:
            self.assertEqual(await player.connect_once_more(req, None, failure()), failure())
            sleep.assert_awaited_once_with(5)
            exchange.assert_awaited_once_with(req, None)
