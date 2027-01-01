"""Keep an agent in the world without a terminal, next to the server. It never starts the server."""
import asyncio
import signal
from time import monotonic

PAUSE, LONGEST = 15, 300  # Seconds between two tries, doubled up to the longest.
BRIEF, GIVE_UP = 60, 5  # So many sessions in a row that were over at once mean that something is wrong.


async def present(config):
    """Who is in the world, or None when the server does not answer."""
    from .status import query
    try:
        return (await query(config["host"], config["port"])).names
    except (OSError, EOFError, ValueError, TimeoutError):
        return None


class Returns:
    """Signing in again some time after the agent left to stay alive. The knowledge files say when, and how often in a row."""
    def __init__(self, config, *, who=None, sleep=asyncio.sleep, clock=monotonic, tell=print):
        self.config, self.sleep, self.clock, self.tell = config, sleep, clock, tell
        self.who = who or (lambda: present(config))
        self.count, self.since = 0, clock()

    async def wait(self):
        """Wait until he may come back. Return False when he has to stay out."""
        rules = getattr(self.config, "comeback", None)
        if not rules:
            return False
        if self.clock()-self.since >= rules["calm_minutes"]*60:
            self.count = 0  # It went well for a while, so this is a new case.
        self.count += 1
        if self.count > rules["tries"]:
            self.tell(f"Signed out to stay alive {self.count} times in a row. Sign in again when it is safe." if rules["tries"] else "Signed out to stay alive.", flush=True)
            return False
        self.tell(f"Signed out to stay alive. Coming back in {rules['minutes']:g} minutes.", flush=True)
        await self.sleep(rules["minutes"]*60)
        while (names := await self.who()) is None:
            await self.sleep(PAUSE)
        if self.config["username"].casefold() in {name.casefold() for name in names}:
            self.tell("Somebody else uses this account now, so the agent stays out.", flush=True)
            return False
        self.config.returning, self.since = True, self.clock()
        return True


async def host(config, session, up, *, who=None, sleep=asyncio.sleep, clock=monotonic, tell=print):
    """Sign in whenever the server is up. `session` runs one stay in the world and leaves in `config.ended` how it ended, `up` tells whether the server answers.
    Ends when the agent left to stay alive too often, when somebody else uses the account, or when signing in keeps failing."""
    failed, waiting, pause = 0, False, PAUSE
    returns = Returns(config, who=who, sleep=sleep, clock=clock, tell=tell)
    while True:
        if not await up():
            if not waiting:
                tell("Waiting for the server.", flush=True)
            waiting = True
            await sleep(PAUSE)
            continue
        waiting, config.ended, began = False, None, clock()
        try:
            await session()
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            tell("Session failed:", exc, flush=True)
        if config.ended == "left":
            if await returns.wait():
                continue
            tell("Signed out to stay alive. Start the service again when it is safe.", flush=True)
            return 0
        if config.ended == "kicked":
            # The server says the same when it stops and when somebody signs in with this account. Only the first takes it down.
            await sleep(2*PAUSE)
            if await up():
                tell("Somebody else uses this account, or the agent was sent out. Start the service again when it may come back.", flush=True)
                return 0
        if clock()-began >= BRIEF:
            failed, pause = 0, PAUSE
        else:
            failed += 1
        if failed >= GIVE_UP:
            tell(f"Signing in failed {failed} times. Check the account in a terminal session.", flush=True)
            return 1
        await sleep(pause)
        pause = min(2*pause, LONGEST)


def run(config, cache):
    """Stay until the service is stopped. Then sign out properly."""
    from .live import live_session
    config["auth_ui"] = "terminal"  # Without a terminal a new sign-in fails instead of opening a window.

    async def up():
        return await present(config) is not None

    async def stay():
        task = asyncio.current_task()
        for name in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(name, task.cancel)
        try:
            return await host(config, lambda: live_session(config, cache), up)
        except asyncio.CancelledError:
            print("Signed out.", flush=True)
            return 0

    return asyncio.run(stay())
