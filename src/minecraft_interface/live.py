"""Stay online, listen to one authorized player and carry out the requests knowledge describes."""
import asyncio
import contextlib
from dataclasses import asdict
import io
import json
from pathlib import Path
import sys

from ai_agent_core.task_core import State
from minecraft_knowledge.vanilla import knowledge_for
from .scout_link import ScoutLink


class LiveLink(ScoutLink):
    def __init__(self, bridge, cache, speaker):
        super().__init__(bridge, cache)
        self.mode, self.speaker = "--live", speaker

    async def exchange(self, request):
        return await super().exchange(dict(request, speaker=self.speaker))


async def live_session(config, cache, *, orders=None, enter=None, typed=None):
    """Return after a disconnect, when `enter` is set, or after a number of finished orders."""
    from minecraft_agent_core.come import ComeHere
    from minecraft_agent_core.requests import intent
    from . import player

    if not getattr(config, "trial", False) or not getattr(config, "commander", None):
        raise ValueError("No player is authorized to give this agent orders")
    typed = [] if typed is None else typed
    knowledge = knowledge_for(config)
    requests = knowledge.policy["requests"]
    link = LiveLink(player.BRIDGE, cache, config.commander)
    folder = Path.home() / ".local/state/ai_agents"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    async def ask(action, plan):
        """Talking and listening are not world actions, so they are not logged."""
        events = await link.exchange(dict(v=1, config=config, action=action, direction="auto", blocks=5, plan=plan))
        if failure := events[-1]["result"].get("failure"):
            raise RuntimeError(f"Disconnected ({failure})")
        return events[-1]["result"]

    async def say(reply):
        print(f"{requests['name']}: {requests['replies'][reply]}", flush=True)
        await ask("say", dict(text=requests["replies"][reply]))

    async def hear(seconds):
        """Requests from the owner's chat, then from this terminal, where the name is optional."""
        lines, typed[:] = list(typed), []
        heard = (await ask("listen", dict(seconds=0 if lines else seconds, typed=bool(lines))))["heard"]
        wanted = [intent(text, requests) for text in heard]
        for text in lines:
            found = intent(text, requests)
            wanted.append(found if found not in (None, "unknown") else intent(f"{requests['name']} {text}", requests))
        return [found for found in wanted if found]

    async def command(action, plan):
        if typed and action != "survey":
            return False, [dict(event="end", result=dict(failure="interrupted"))]
        events = []
        with contextlib.redirect_stdout(io.StringIO()):
            code = await player.execute(config, action, (plan or {}).get("direction", "auto"), cache, plan, events,
                                        task_id=order.run.id, link=link)
        return code == 0, events

    async def attend():
        """True when the owner wants him to stop. The newest request wins."""
        wanted = await hear(0)
        if wanted and wanted[-1] == "unknown":
            await say("unknown")
        return "stop" in wanted and wanted[-1] != "come"

    async def come():
        with (folder / "tasks.jsonl").open("a", encoding="utf-8") as log:
            record = dict(task_id=order.run.id, world=config["world"], goal="come here", source="chat")
            try:
                state = await order.execute()
                await say("arrived" if state == State.SUCCEEDED else reason(order))
            finally:
                record.update(state=order.run.state, history=[asdict(event) for event in order.run.history])
                print(json.dumps(record), file=log, flush=True)
                for event in order.run.history:
                    print("  " + event.state.value, event.detail, flush=True)

    def reason(order):
        return order.reason if order.reason in requests["replies"] else "blocked"

    try:
        if await player.execute(config, "inspect", "auto", cache, link=link):
            return 1
        print(f"{requests['name']} is online and listening to {config.commander}. "
              "Say it in the game chat, or type it here. "
              "Press Enter on an empty line to sign out.", flush=True)
        finished = 0
        while not (enter and enter.is_set()):
            for wanted in await hear(1):
                if wanted == "come":
                    order = ComeHere(command, attend, say, knowledge)
                    await come()
                    finished += 1
                else:
                    await say("idle" if wanted == "stop" else "unknown")
            if orders is not None and finished >= orders:
                break
        return 0
    except RuntimeError as exc:
        print("Live session ended.", exc)
        return 1
    finally:
        with contextlib.suppress(RuntimeError, ValueError, OSError):
            await link.close()


async def until_enter(config, cache):
    """Run until an empty line is entered. Other lines are orders."""
    typed = []
    enter = asyncio.Event()
    loop = asyncio.get_running_loop()

    def pressed():
        line = sys.stdin.readline().strip()
        if line and line.lower() not in ("exit", "quit"):
            typed.append(line[:256])
            return
        enter.set()
        session.cancel()

    session = asyncio.create_task(live_session(config, cache, enter=enter, typed=typed))
    loop.add_reader(sys.stdin, pressed)
    try:
        return await session
    except asyncio.CancelledError:
        if not enter.is_set():
            raise
        print("Signed out.")
        return 0
    finally:
        loop.remove_reader(sys.stdin)
