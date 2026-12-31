"""Keep an agent in the world without a terminal, next to the server. It never starts the server."""
import asyncio
import signal
from time import monotonic

PAUSE, LONGEST = 15, 300  # Seconds between two tries, doubled up to the longest.
BRIEF, GIVE_UP = 60, 5  # So many sessions in a row that were over at once mean that something is wrong.


async def host(config, session, up, *, sleep=asyncio.sleep, clock=monotonic, tell=print):
    """Sign in whenever the server is up. `session` runs one stay in the world and leaves in `config.ended` how it ended, `up` tells whether the server answers.
    Ends when the agent left to stay alive, when somebody else uses the account, or when signing in keeps failing."""
    failed, waiting, pause = 0, False, PAUSE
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
    from .status import query
    config["auth_ui"] = "terminal"  # Without a terminal a new sign-in fails instead of opening a window.

    async def up():
        try:
            await query(config["host"], config["port"])
            return True
        except (OSError, EOFError, ValueError, TimeoutError):
            return False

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
