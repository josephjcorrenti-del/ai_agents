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
        self.waiting = self.working = False

    async def exchange(self, request):
        if self.process is None and self.working and request["action"] != "listen":
            # A failed action signed him out in the middle of an order. The new session may continue it.
            events = await self.exchange(dict(request, action="listen", plan=dict(seconds=0, typed=True)))
            if "failure" in events[-1]["result"]:
                return events
        events = await super().exchange(dict(request, speaker=self.speaker))
        self.waiting = events[-1].get("waiting", False)
        return events

    def interrupt(self):
        """Tell a walk in progress that an order was typed."""
        if self.process and self.process.returncode is None:
            self.process.stdin.write(b'{"v":1,"action":"nudge"}\n')


class Lines(list):
    """Orders typed in the terminal."""
    def __init__(self):
        super().__init__()
        self.notify = lambda: None

    def add(self, line):
        self.append(line)
        self.notify()


class Interrupted(asyncio.CancelledError):
    """The owner ended the current order. Nested tasks record it as cancelled and let it pass."""
    def __init__(self, following=None):
        super().__init__("Owner asked to stop")
        self.following = following


async def live_session(config, cache, *, orders=None, enter=None, typed=None):
    """Return after a disconnect, when `enter` is set, or after a number of finished orders."""
    from minecraft_agent_core.come import ComeHere
    from minecraft_agent_core.crafting import CraftOrder
    from minecraft_agent_core.explore import SessionTerrain
    from minecraft_agent_core.requests import fill, intent
    from minecraft_agent_core.wood_search import history as wood_history
    from . import player
    from .stations import nearby_memory

    if not getattr(config, "trial", False) or not getattr(config, "commander", None):
        raise ValueError("No player is authorized to give this agent orders")
    typed = Lines() if typed is None else typed
    knowledge = knowledge_for(config)
    requests = knowledge.policy["requests"]
    link = LiveLink(player.BRIDGE, cache, config.commander)
    typed.notify = link.interrupt
    folder = Path.home() / ".local/state/ai_agents"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    async def ask(action, plan):
        """Talking and listening are not world actions, so they are not logged."""
        events = await link.exchange(dict(v=1, config=config, action=action, direction="auto", blocks=5, plan=plan))
        if failure := events[-1]["result"].get("failure"):
            raise RuntimeError(f"Disconnected ({failure})")
        return events[-1]["result"]

    async def say(reply, **values):
        text = fill(requests["replies"][reply], **values)
        print(f"{requests['name']}: {text}", flush=True)
        await ask("say", dict(text=text))

    async def hear(seconds):
        """Requests from the owner's chat, then from this terminal, where the name is optional."""
        lines, typed[:] = list(typed), []
        heard = (await ask("listen", dict(seconds=0 if lines else seconds, typed=bool(lines))))["heard"]
        wanted = [intent(text, requests, knowledge.recipes) for text in heard]
        for text in lines:
            found = intent(text, requests, knowledge.recipes)
            named = f"{requests['name']} {text}"
            wanted.append(found if found not in (None, "unknown") else intent(named, requests, knowledge.recipes))
        return [found for found in wanted if found]

    async def execute(order, action, plan):
        events = []
        with contextlib.redirect_stdout(io.StringIO()):
            code = await player.execute(config, action, (plan or {}).get("direction", "auto"), cache, plan, events,
                                        task_id=order.run.id, link=link)
        return code == 0, events

    async def attend():
        """Answer during an order. The newest request that ends it wins."""
        ending = None
        for wanted in await hear(0):
            if wanted in ("stop", "come"):
                ending = wanted
            else:
                await say("unknown" if wanted == "unknown" else "busy")
        return ending

    async def perform(order, goal):
        """Run and record one order. Problems end the order, a lost connection ends the session."""
        link.working = True
        with (folder / "tasks.jsonl").open("a", encoding="utf-8") as log:
            record = dict(task_id=order.run.id, world=config["world"], goal=goal, source="chat")
            try:
                return await order.execute()
            except Interrupted as stop:
                return stop
            except (RuntimeError, ValueError, OSError):
                if link.process is None:
                    raise
                return order.run.state
            finally:
                link.working = False
                record.update(state=order.run.state, history=[asdict(event) for event in order.run.history])
                print(json.dumps(record), file=log, flush=True)
                for event in order.run.history:
                    print("  " + event.state.value, event.detail, flush=True)

    async def come():
        async def command(action, plan):
            if typed and action != "survey":
                return False, [dict(event="end", result=dict(failure="interrupted"))]
            return await execute(order, action, plan)

        async def stopping():
            return await attend() == "stop"

        order = ComeHere(command, stopping, say, knowledge)
        state = await perform(order, "come here")
        await say("arrived" if state == State.SUCCEEDED else
                  order.reason if order.reason in requests["replies"] else "blocked")

    async def make(product, quantity):
        """Return the request that ended the order early, if any."""
        if product is None:
            return await say("cannot", items=", ".join(name.replace("_", " ") for name in knowledge.recipes))
        if quantity > knowledge.policy["objective_max"]:
            return await say("limit", limit=knowledge.policy["objective_max"])
        label = product.replace("_", " ") if quantity == 1 else f"{quantity} {product.replace('_', ' ')}s"
        terrain, started = SessionTerrain(config), False

        async def pause():
            if ending := await attend():
                raise Interrupted(ending)

        async def command(action, plan):
            nonlocal started
            if typed or link.waiting:
                await pause()
            if action != "inspect" and not started:
                started = True
                await say("making", item=label)
            while True:
                passed, events = await execute(order, action, plan)
                result = events[-1]["result"]
                walked = passed and (result.get("movement") or {})
                if walked and walked.get("halted"):
                    await pause()
                    path = plan["path"][walked["steps"]:]
                    # Continue from the waypoint he stopped on.
                    plan = dict(plan, path=path, start=[path[0][0], plan["y"], path[0][1]])
                elif result.get("failure") == "interrupted":
                    await pause()
                else:
                    break
            if passed and action == "resources":
                terrain.observe(events)
            return passed, events

        order = CraftOrder(command, terrain, quantity, product, lambda: nearby_memory(config), wood_history(config),
                           excavation_depth=config.get("excavation", {}).get("max_depth", 5), knowledge=knowledge)
        state = await perform(order, f"make {product} {quantity}")
        if isinstance(state, Interrupted):
            if state.following == "stop":
                await say("stopped")
            return state.following
        if state == State.SUCCEEDED:
            await say("made" if started else "have", item=label)
        else:
            await say("stuck", why=order.run.history[-1].detail.split(". ")[0].rstrip(".")[:75])

    try:
        if await player.execute(config, "inspect", "auto", cache, link=link):
            return 1
        print(f"{requests['name']} is online and listening to {config.commander}. "
              "Say it in the game chat, or type it here. "
              "Press Enter on an empty line to sign out.", flush=True)
        finished = 0
        while not (enter and enter.is_set()):
            for wanted in await hear(1):
                if isinstance(wanted, tuple):
                    following = await make(*wanted[1:])
                    finished += 1
                    if following == "come":
                        await come()
                elif wanted == "come":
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
    typed = Lines()
    enter = asyncio.Event()
    loop = asyncio.get_running_loop()

    def pressed():
        line = sys.stdin.readline().strip()
        if line and line.lower() not in ("exit", "quit"):
            typed.add(line[:256])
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
