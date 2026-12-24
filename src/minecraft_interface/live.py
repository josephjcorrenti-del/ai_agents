"""Stay online, listen to one authorized player and carry out the requests knowledge describes."""
import asyncio
import contextlib
from dataclasses import asdict
import io
import json
from pathlib import Path
import sys
import time

from functools import partial
from math import dist as gap, floor

from ai_agent_core.task_core import State, TaskBlocked
from minecraft_knowledge.vanilla import knowledge_for
from . import sites
from .inventory import totals
from .scout_link import ScoutLink


JOBS = ("food", "come", "home", "settle")


def plural(name, quantity):
    name = name.replace("_", " ")
    mass = name in ("wood", "sand", "red sand", "cobblestone")
    return name if quantity == 1 else f"{quantity} {name}{'' if mass else 's'}"


class Errand:
    """Material to gather and bring home. Remembers its progress across danger and nights."""
    def __init__(self, item, quantity, body, knowledge):
        self.item, self.quantity, self.announced = item, quantity, False
        self.members = knowledge.tree_logs if item == "$log" else {item}
        self.name = "log" if item == "$log" else item
        self.before = self.held(body)

    def held(self, body):
        return {name: n for name, n in totals(body["inventory"]).items() if name in self.members}

    def gained(self, body):
        return {name: n - self.before.get(name, 0) for name, n in self.held(body).items() if n > self.before.get(name, 0)}

    def missing(self, body):
        return self.quantity - sum(self.gained(body).values())

    def label(self, gained):
        return ", ".join(plural(name, n) if n > 1 else f"1 {plural(name, 1)}" for name, n in gained.items())


def is_job(wanted):
    return isinstance(wanted, (tuple, Errand)) or wanted in JOBS


class LiveLink(ScoutLink):
    def __init__(self, bridge, cache, speaker, wary, farewell):
        super().__init__(bridge, cache)
        self.mode, self.speaker = "--live", speaker
        self.wary, self.farewell = wary, farewell
        self.waiting = self.working = False
        self.sealed, self.time = False, 0  # Inside a closed shelter, and the time of day in ticks.
        self.threats = []  # Hostile mobs that are too close, nearest first.

    async def exchange(self, request):
        if self.process is None and self.working and request["action"] != "listen":
            # A failed action signed him out in the middle of an order. The new session may continue it.
            events = await self.exchange(dict(request, action="listen", plan=dict(seconds=0, typed=True)))
            if "failure" in events[-1]["result"]:
                return events
        events = await super().exchange(dict(request, speaker=self.speaker, wary=self.wary, farewell=self.farewell))
        self.threats = events[-1].get("threats") or []
        self.sealed, self.time = events[-1].get("sealed", False), events[-1].get("time", 0)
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


class Leaving(RuntimeError):
    """Signing out is the safest thing left to do."""


class Interrupted(asyncio.CancelledError):
    """The owner ended the current order. Nested tasks record it as cancelled and let it pass."""
    def __init__(self, following=None):
        super().__init__("Owner asked to stop")
        self.following = following


async def live_session(config, cache, *, orders=None, enter=None, typed=None):
    """Return after a disconnect, when `enter` is set, or after a number of finished orders."""
    from minecraft_agent_core.come import ComeHere
    from minecraft_agent_core.crafting import CraftOrder
    from minecraft_agent_core.danger import Escape
    from minecraft_agent_core.explore import SessionTerrain, footprint
    from minecraft_agent_core.gather import Gather
    from minecraft_agent_core.stone_search import chunk_route
    from minecraft_agent_core import food
    from minecraft_agent_core.shelter import Shelter
    from minecraft_agent_core.requests import fill, intent
    from minecraft_agent_core.wood_search import history as wood_history
    from . import player
    from .stations import known_containers, known_material, nearby_memory

    if not getattr(config, "trial", False) or not getattr(config, "commander", None):
        raise ValueError("No player is authorized to give this agent orders")
    typed = Lines() if typed is None else typed
    knowledge = knowledge_for(config)
    requests, diet = knowledge.policy["requests"], knowledge.policy["food"]
    dug_in, stuck = False, 0  # In a shelter he has not climbed out of, and failed attempts to leave.
    postponed = None  # An order to take up again in the morning.
    exposed = 0  # Rounds to wait after finding no place to dig in.
    chased = 0, 0  # Escape moves so far, and when the last escape ended.
    body = {}  # Latest health, hunger and inventory.
    link = LiveLink(player.BRIDGE, cache, config.commander, knowledge.policy["danger"]["keep"],
                    requests["replies"]["leaving"])
    typed.notify = link.interrupt
    folder = Path.home() / ".local/state/ai_agents"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    def disturbed():
        """Danger or nightfall, which end an order for now."""
        if link.threats:
            return "danger"
        return "night" if link.time >= knowledge.policy["shelter"]["dusk"] and not exposed else None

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
        result = await ask("listen", dict(seconds=0 if lines else seconds, typed=bool(lines)))
        heard = result["heard"]
        body.update(result["state"])
        wanted = [intent(text, requests, knowledge.recipes, knowledge.gather) for text in heard]
        for text in lines:
            found = intent(text, requests, knowledge.recipes, knowledge.gather)
            named = f"{requests['name']} {text}"
            wanted.append(found if found not in (None, "unknown") else intent(named, requests, knowledge.recipes, knowledge.gather))
        return [found for found in wanted if found]

    async def execute(order, action, plan):
        events = []
        with contextlib.redirect_stdout(io.StringIO()):
            code = await player.execute(config, action, (plan or {}).get("direction", "auto"), cache, plan, events,
                                        task_id=order and order.run.id, link=link)
        body.update(events[-1]["result"].get("state") or {})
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

    async def walk(goal=None, quiet=False, **options):
        """Walk to the owner or a fixed place. Return the finished task and any request that ended it."""
        ending = None

        async def command(action, plan):
            if (typed or disturbed()) and action != "survey":
                return False, [dict(event="end", result=dict(failure="interrupted"))]
            return await execute(order, action, plan)

        async def stopping():
            nonlocal ending
            ending = disturbed() or await attend()
            return ending in ("stop", "danger", "night") or bool(ending and goal)

        async def announce(reply):
            if not goal and not quiet:
                await say(reply)

        order = ComeHere(command, stopping, announce, knowledge, goal=goal, **options)
        return order, await perform(order, f"walk to {goal}" if goal else "come here"), ending

    async def come():
        order, state, ending = await walk()
        if state != State.SUCCEEDED and (ending := disturbed() or ending) in ("danger", "night"):
            return ending
        await say("arrived" if state == State.SUCCEEDED else
                  order.reason if order.reason in requests["replies"] else "blocked")

    async def eat():
        """Eat the preferred carried food. Return False when there is none or it did not work."""
        item = food.choice(totals(body["inventory"]), diet)
        if not item or not (await execute(None, "eat", dict(item=item)))[0]:
            return False
        await say("ate", item=item.replace("_", " "))
        return True

    async def fetch():
        """Take food from the nearest known chest. Return the request that ended the trip, if any."""
        await say("fetching")
        tried, reply = set(), "foodless"
        await execute(None, "survey", None)
        for _ in range(diet["chests"]):
            chest = food.nearest(nearby_memory(config, known_containers), body["position"], diet["range"], tried)
            if chest is None:
                break
            tried.add(chest)
            order, state, ending = await walk(chest, food=True)
            if ending := ending or disturbed():
                if ending == "stop":
                    await say("stopped")
                return ending
            if state != State.SUCCEEDED:
                # Darkness or an injury would stop the next walk as well.
                reply = order.reason if order.reason in ("dark", "hurt") else reply
                continue
            limit = diet["carry"] - food.carried(totals(body["inventory"]), diet)
            passed, events = await execute(None, "take", dict(position=list(chest), wanted=diet["eat"],
                                                              limit=limit, forFood=True))
            if passed and (taken := events[-1]["result"]["taken"]):
                return await say("fed", items=", ".join(f"{n} {name.replace('_', ' ')}" for name, n in taken.items()))
        await say(reply)

    async def feed():
        """The owner asked him to eat or to get food."""
        stock = totals(body["inventory"])
        if food.carried(stock, diet) < diet["carry"]:
            if ending := await fetch():
                return ending
        elif body["hunger"] >= food.FULL:
            await say("stocked", items=", ".join(f"{stock[n]} {n.replace('_', ' ')}" for n in diet["eat"] if stock.get(n)))
        if body["hunger"] < food.FULL:
            await eat()

    def guarded(task):
        """A command that answers the owner, danger and nightfall between actions and on halted walks."""
        async def pause():
            if ending := disturbed() or await attend():
                raise Interrupted(ending)

        async def command(action, plan):
            if typed or link.waiting or disturbed():
                await pause()
            while True:
                passed, events = await execute(task(), action, plan)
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
                    return passed, events
        return command

    async def produce(product, quantity, begin=None):
        """Make or gather with the production planner. Return the order and its outcome."""
        terrain, inner = SessionTerrain(config), guarded(lambda: order)

        async def command(action, plan):
            if action != "inspect" and begin:
                await begin()
            passed, events = await inner(action, plan)
            if passed and action == "resources":
                terrain.observe(events)
            return passed, events

        order = CraftOrder(command, terrain, quantity, product, lambda: nearby_memory(config), wood_history(config),
                           excavation_depth=config.get("excavation", {}).get("max_depth", 5), knowledge=knowledge)
        return order, await perform(order, f"make {product} {quantity}")

    def reason(order):
        return order.run.history[-1].detail.split(". ")[0].rstrip(".")[:75]

    async def stopped(ending):
        if ending == "stop":
            await say("stopped")
        return ending

    async def make(product, quantity):
        """Return the request that ended the order early, if any."""
        if product is None:
            return await say("cannot", items=", ".join(name.replace("_", " ") for name in knowledge.recipes))
        if quantity > knowledge.policy["objective_max"]:
            return await say("limit", limit=knowledge.policy["objective_max"])
        label, started = plural(product, quantity), False
        if food.hungry(body, diet) and not food.choice(totals(body["inventory"]), diet):
            if ending := await feed():
                return ending

        async def begin():
            nonlocal started
            if not started:
                started = True
                await say("making", item=label)

        order, state = await produce(product, quantity, begin)
        if isinstance(state, Interrupted):
            return await stopped(state.following)
        if state != State.SUCCEEDED and (ending := disturbed()):
            return ending
        if state == State.SUCCEEDED:
            await say("made" if started else "have", item=label)
        else:
            await say("stuck", why=reason(order))

    async def go(goal, **options):
        """Walk to a fixed place. Return whether he arrived and what ended the walk early."""
        order, state, ending = await walk(goal, **options)
        arrived = state == State.SUCCEEDED
        return arrived, None if arrived else ending or disturbed()

    async def go_home():
        """Return whether he is home and what ended the walk early. Says why when he cannot get there."""
        rules, site = knowledge.policy["home"], sites.home(config)
        if site is None:
            await say("homeless")
            return False, None
        arrived, ending = await go(tuple(site["position"]), within=rules["range"], legs=rules["legs"])
        if not arrived and not ending:
            await say("lost")
        return arrived, ending

    async def return_home():
        if sites.home(config):
            await say("homeward")
        arrived, ending = await go_home()
        if arrived:
            await say("homecoming")
        return await stopped(ending)

    async def settle():
        """Home is where he stands beside the owner, so the arrival point is one he has reached."""
        order, state, ending = await walk(quiet=True)
        if state != State.SUCCEEDED:
            if ending := ending or disturbed():
                return await stopped(ending)
            return await say(order.reason if order.reason in requests["replies"] else "blocked")
        sites.settle(config, [floor(n) for n in body["position"]])
        await say("settled")

    async def gather_loose(errand):
        """Dig loose material one block at a time. Return what ended it early, or raise TaskBlocked."""
        rules, item, name = knowledge.policy["loose"], errand.item, errand.item.replace("_", " ")
        tried, seen, legs, misses, visits = set(), set(), 0, 0, 0
        command = guarded(lambda: None)
        for _ in range(rules["rounds"]):
            if errand.missing(body) <= 0:
                return None
            order = Gather(guarded(lambda: order), item, 1, knowledge=knowledge)
            state = await perform(order, f"gather {item}")
            if isinstance(state, Interrupted):
                return state.following
            if state == State.SUCCEEDED:
                continue
            if ending := disturbed():
                return ending
            if order.run.reason != "no_target":
                misses += 1
                if misses >= 3:
                    raise TaskBlocked(reason(order))
                continue
            passed, events = await command("resources", dict(seek=item))
            if not passed:
                raise TaskBlocked(f"I lost sight of the {name}")
            scan = events[-1]["result"]
            spot = next((tuple(p) for p in scan["seen"] if tuple(p) not in tried), None)
            if spot:
                tried.add(spot)
                # Stand beside the block, on the level of its top.
                _, ending = await go((spot[0], spot[1]+1, spot[2]), near=1.3)
                if ending:
                    return ending
                continue
            # Somewhere he has seen it before, then unexplored ground.
            place = food.nearest(nearby_memory(config, partial(known_material, item)), body["position"],
                                 knowledge.policy["home"]["range"], tried)
            if place and visits < 3:
                visits += 1
                tried.add(place)
                if gap(place, body["position"]) > 8:
                    _, ending = await go(place, within=knowledge.policy["home"]["range"])
                    if ending:
                        return ending
                    continue
            path = legs < rules["legs"] and chunk_route(scan, seen, knowledge)
            if not path:
                raise TaskBlocked(f"No {name} in sight")
            legs += 1
            x, y, z = scan["survey"]["center"]
            seen |= footprint(x, z)
            await command("navigate", dict(path=path, y=y, extended=True, daylightOnly=True,
                                           minimumHealth=events[1]["state"]["health"]))
        raise TaskBlocked(f"I spent too long looking for {name}")

    async def deliver(errand):
        """Take the gathered material home and put it in a chest there."""
        rules, site = knowledge.policy["home"], sites.home(config)
        if site is None:
            return await say("holding", item=errand.label(errand.gained(body)))
        arrived, ending = await go_home()
        if not arrived:
            return await stopped(ending)
        await execute(None, "survey", None)
        cargo, tried, home = errand.gained(body), set(), tuple(site["position"])
        label = errand.label(cargo)
        for _ in range(diet["chests"]):
            chest = food.nearest(nearby_memory(config, known_containers), home, rules["radius"], tried)
            if chest is None:
                break
            tried.add(chest)
            arrived, ending = await go(chest)
            if ending:
                return await stopped(ending)
            if arrived and (await execute(None, "store", dict(position=list(chest), items=errand.gained(body))))[0]:
                if not errand.gained(body):
                    return await say("delivered", item=label)
        await say("chestless", item=errand.label(errand.gained(body)))

    async def run_errand(errand):
        """Gather what is missing, then bring it home. May be repeated after an interruption."""
        if not errand.announced:
            errand.announced = True
            await say("getting", item=plural(errand.name, errand.quantity))
        if errand.missing(body) > 0:
            try:
                if knowledge.gather.get(errand.item, {}).get("rule") == "raised":
                    if ending := await gather_loose(errand):
                        return await stopped(ending)
                else:
                    order, state = await produce(errand.item, errand.missing(body))
                    if isinstance(state, Interrupted):
                        return await stopped(state.following)
                    if state != State.SUCCEEDED:
                        if ending := disturbed():
                            return ending
                        raise TaskBlocked(reason(order))
            except Interrupted as stop:
                return await stopped(stop.following)
            except TaskBlocked as exc:
                await say("stuck", why=exc)
                if not errand.gained(body):
                    return None
        return await deliver(errand)

    async def escape():
        nonlocal chased
        chased = chased if time.monotonic() - chased[1] < 60 else (0, 0)
        await say("danger", mob=link.threats[0]["name"].replace("_", " "))

        async def command(action, plan):
            return await execute(order, action, plan)

        order = Escape(command, knowledge, chased[0])
        await perform(order, "escape")
        chased = order.moves, time.monotonic()
        if order.leave:
            await say("leaving")
            raise Leaving("Signed out to stay alive.")
        if order.safe:
            await say("safe")

    async def shelter():
        """Dig in for the night. Danger comes first, so an escape may interrupt this."""
        nonlocal exposed, dug_in, stuck
        await say("dusk")

        async def command(action, plan):
            if link.threats and action != "survey":
                raise Interrupted("danger")
            return await execute(order, action, plan)

        order = Shelter(command, knowledge)
        state = await perform(order, "shelter")
        if state == State.SUCCEEDED:
            dug_in, stuck = True, 0
            await say("hidden")
        elif not link.threats:
            exposed = knowledge.policy["shelter"]["retry"]
            await say("exposed")

    async def morning(wishes):
        """Climb out and add the postponed order to the wishes. Keeps trying after a failure."""
        nonlocal postponed, exposed, dug_in, stuck
        if not stuck:
            await say("morning")
        if not (await execute(None, "emerge", None))[0]:
            stuck += 1
            if stuck == 3:
                await say("buried")
            return False
        if stuck >= 3:
            await say("out")
        exposed, dug_in = 0, False
        wanted, postponed = postponed, None
        if wanted:
            wishes.append(wanted)
        return True

    async def obey(wanted):
        """Carry out one order, and take it up again after danger or the night."""
        nonlocal postponed
        if isinstance(wanted, tuple) and wanted[0] == "get":
            _, item, quantity = wanted
            if item is None:
                return await say("ungettable")
            if quantity > knowledge.policy["objective_max"]:
                return await say("load", limit=knowledge.policy["objective_max"])
            wanted = Errand(item, quantity, body, knowledge)
        for _ in range(knowledge.policy["danger"]["interruptions"]):
            if isinstance(wanted, Errand):
                following = await run_errand(wanted)
            elif isinstance(wanted, tuple):
                following = await make(*wanted[1:])
            else:
                following = await dict(food=feed, come=come, home=return_home, settle=settle)[wanted]()
            if following == "come":
                wanted = "come"
            elif following == "danger":
                await escape()
            elif following == "night":
                postponed = wanted
                return
            else:
                return
        await say("risky")

    try:
        if await player.execute(config, "inspect", "auto", cache, link=link):
            return 1
        print(f"{requests['name']} is online and listening to {config.commander}. "
              "Say it in the game chat, or type it here. "
              "Press Enter on an empty line to sign out.", flush=True)
        finished = patience = 0
        complained = False
        while not (enter and enter.is_set()):
            wishes = await hear(1)
            patience -= 1
            exposed = max(0, exposed-1)
            if link.threats:
                await escape()
            elif not (link.sealed or dug_in) and disturbed() == "night":
                await shelter()
            if link.sealed or dug_in:
                if link.time < knowledge.policy["shelter"]["dusk"]:
                    if patience <= 0 and not link.threats and not await morning(wishes):
                        patience = 5
                if link.sealed or dug_in:
                    for wanted in wishes:
                        if is_job(wanted):
                            postponed = wanted
                            await say("tomorrow")
                        elif wanted == "stop":
                            postponed = None
                            await say("idle")
                    wishes = []
            if not food.hungry(body, diet):
                complained = False
            elif patience <= 0 and not await eat():
                # Do not try again every second.
                patience = 30
                if not complained and not wishes:
                    complained = True
                    await say("hungry")
            for wanted in wishes:
                if is_job(wanted):
                    await obey(wanted)
                    finished += 0 if postponed else 1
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
