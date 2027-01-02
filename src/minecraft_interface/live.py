"""Stay online, listen to one authorized player and carry out the requests knowledge describes."""
import asyncio
import contextlib
from dataclasses import asdict
import io
import json
import sys
import time
import traceback

from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from time import monotonic
from math import ceil, dist as gap, floor, hypot

from ai_agent_core.task_core import State, TaskBlocked
from minecraft_agent_core.production import production
from minecraft_agent_core.farm import Farming, Planting, batches, circuit, claim, meadow, near, places, square, stand, standing as grows, strays, within
from ai_agent_core.diary import Diary
from ai_agent_core.timing import walk_through
from ai_agent_core.wits import Wits
from ai_agent_core.goals import Goals
from ai_agent_core.ranges import Ranges
from ai_agent_core.wishes import Wishes
from minecraft_agent_core import advice, discovery
from minecraft_agent_core.means import Deed, Means, clusters, pack
from minecraft_agent_core.production import Lacking
from minecraft_agent_core.initiative import fed, ideas, surplus
from minecraft_agent_core.initiative import pressing as pressing_job
from minecraft_agent_core.motives import ranked, rest_for
from minecraft_agent_core.bases import Home, allowance, family, owned, supplies
from minecraft_agent_core.mine import CAVERNS, ENOUGH, WAYS, Mine, Mining, charge, excess, fillers, lumps, plenty, shortage, smelted, harvested, treasures, vein, worth
from minecraft_agent_core.smelting import done as burnt_out, inside, loads, products
from minecraft_knowledge.vanilla import knowledge_for
from . import sites
from minecraft_agent_core.inventory import totals
from .host import Returns
from .scout_link import ScoutLink
from uuid import uuid4

from ai_agent_core import inference_core, state
from minecraft_knowledge.names import label as spoken


JOBS = ("food", "come", "home", "settle", "stock", "chart", "sea", "farm", "tidy", "smelt", "press", "sort", "mining", "spelunk", "deepen", "haul", "unplace", "closet", "seeds", "trees", "fell", "cook_food")
QUESTIONS = ("find", "recipe", "origin", "held", "mark", "unmark")  # Answered at once, also during an order.
STRIDE = 17  # Places of a path the adapter walks in one go.
SMELTER = ("ore", "fuel", "smelted")  # What the signs at a furnace that runs by itself say.
FACING = {(0, -1): "north", (0, 1): "south", (-1, 0): "west", (1, 0): "east"}
NEARLY = "I nearly died there"  # Why an order waits for the owner's word.
SEA = "swimming"  # How the order to swim out is remembered.


class Sated(TaskBlocked):
    """He has done his share of work he cares little for. The rest is left for others, or for later."""


class Weary(TaskBlocked):
    """The walking allowed for one order is used up."""


class Nowhere(TaskBlocked):
    def __init__(self, label, size):
        super().__init__(label)
        self.size = size


class Enough:
    """When to stop hunting. With `replan` the planner chooses again after a sighting."""
    def __init__(self, test, replan=False):
        self.test, self.replan = test, replan

    def __call__(self):
        return self.test()


class Campaign:
    """A goal the planner breaks down. Keeps what is settled across danger and nights."""
    def __init__(self, goal, quantity, start):
        self.goal, self.quantity = goal, quantity
        self.start = tuple(floor(n) for n in start)  # Where to craft when there is no home.
        self.counted = self.homed = False
        self.kept = False  # It cannot be made yet and has become a wish.
        self.told = None
        self.trees = 0  # Searches for a tree so far.
        self.trip, self.barren = None, set()  # The trip to the mine he is on, and ore it did not give.
        self.entry, self.finished, self.trouble = None, False, ""


class Hopeless(TaskBlocked):
    """Trying again would not help."""


class Mapping:
    """Charting the land and what lies beyond the water. The chart itself is kept on disk."""
    def __init__(self, start, heading=None, sea=False):
        self.start = tuple(floor(n) for n in start)
        self.heading = heading  # The only side to chart, or None for all of them.
        self.sea, self.swum = sea, False  # One trip over the water and back, whatever is left to chart on land.
        self.told = None  # The explorer's last announcement.
        self.charted = None  # Size of the land already reported.
        self.entry, self.finished, self.trouble = None, False, ""
        self.nowhere = False  # Nothing is left that he can reach.
        self.edge = False  # Whether he has been where the chart ends.


def listed(items):
    return ", ".join(f"{n} {plural(name, n)}" if n == 1 else plural(name, n) for name, n in items.items())


def plural(name, quantity):
    name = spoken(name)
    counted = name.endswith(("log", "table", "axe", "stick", "bed", "sword"))
    return name if quantity == 1 else f"{quantity} {name}{'s' if counted else ''}"


class Errand:
    """Material to gather and bring home. Remembers its progress across danger and nights."""
    def __init__(self, item, quantity, body, knowledge):
        self.item, self.quantity, self.announced = item, quantity, False
        self.entry, self.finished, self.trouble = None, False, ""
        self.members = frozenset(knowledge.members(item))
        self.name = item.removeprefix("$")
        self.hunted = any(knowledge.gather[name]["rule"] == "hunt" for name in self.members)
        self.before = self.held(body)
        self.trip, self.barren = None, set()  # As for a campaign.

    def held(self, body):
        return {name: n for name, n in totals(body["inventory"]).items() if name in self.members}

    def gained(self, body):
        return {name: n - self.before.get(name, 0) for name, n in self.held(body).items() if n > self.before.get(name, 0)}

    def missing(self, body):
        return self.quantity - sum(self.gained(body).values())

    def label(self, gained):
        return ", ".join(plural(name, n) if n > 1 else f"1 {plural(name, 1)}" for name, n in gained.items())


def is_job(wanted):
    return isinstance(wanted, (tuple, Errand, Campaign, Mapping, Farming, Planting, Mining)) or wanted in JOBS


class LiveLink(ScoutLink):
    def __init__(self, bridge, cache, speaker, wary, farewell):
        super().__init__(bridge, cache)
        self.mode, self.speaker = "--live", speaker
        self.wary, self.farewell = wary, farewell
        self.waiting = self.working = False
        self.arrived = False  # Whether he has been in the world since the session began.
        self.storm = False  # Thunder, which lets monsters out by day.
        self.sealed, self.time = False, 0  # Inside a closed shelter, and the time of day in ticks.
        self.threats = []  # Hostile mobs that are too close, nearest first.

    def patience(self, request):
        """Smelting eight things takes 80 seconds, and the adapter allows 136."""
        return max(200, super().patience(request))

    async def exchange(self, request):
        if self.process is None and self.working and request["action"] != "listen":
            # A failed action signed him out in the middle of an order. The new session may continue it.
            events = await self.exchange(dict(request, action="listen", plan=dict(seconds=0, typed=True)))
            if "failure" in events[-1]["result"]:
                return events
        request, before = dict(request, speaker=self.speaker, wary=self.wary, farewell=self.farewell, revive=not self.arrived), self.process
        try:
            events = await super().exchange(request)
            late = before is not None and events[-1]["result"].get("failure") == "planner-timeout"
        except (ConnectionResetError, BrokenPipeError):
            if before is None:
                raise
            await before.wait()
            self.process, self.login, late = None, None, True
        if late:
            # We thought for too long and the adapter has signed out in the meantime. Nothing of this request was done, so he comes back for it.
            return await self.exchange(request)
        self.arrived = self.arrived or any(event["event"] == "ready" for event in events)
        self.threats = events[-1].get("threats") or []
        self.sealed, self.time = events[-1].get("sealed", False), events[-1].get("time", 0)
        self.storm = events[-1].get("storm", False)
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
    from minecraft_agent_core.come import SOFT, ComeHere, Ground, leg
    from minecraft_agent_core.crafting import CraftOrder, station_site
    from minecraft_agent_core.danger import bold, Escape, weapon, winnable
    from minecraft_agent_core.explore import SessionTerrain
    from minecraft_agent_core.gather import Gather
    from minecraft_agent_core import closet, hermione
    from ai_agent_core.assignments import Assignments
    from minecraft_agent_core.atlas import WALKABLE, Atlas
    from ai_agent_core.experience import Experience
    from minecraft_agent_core.caesar import better_weapon, decide, returnable
    from minecraft_agent_core.expedition import homeward
    from minecraft_agent_core.cookbook import Cookbook
    from minecraft_agent_core.chart import Chart, Voyage, bearing, launches, point_of
    from minecraft_agent_core.explorers import Explorers
    from minecraft_agent_core import food
    from minecraft_agent_core.shelter import Shelter
    from minecraft_agent_core.places import MINE, like_a_place, nameplates, purpose, recall, remark
    from minecraft_agent_core.requests import addressed, chat_lines, closest, fill, intents, object_of, understood
    from minecraft_agent_core.wood_search import history as wood_history
    from . import player
    from minecraft_knowledge.resolver import resolve as resolve_knowledge
    from .stations import first_seen, known_containers, known_tables, nearby_memory
    from minecraft_agent_core.world_map import remembered

    if not getattr(config, "trial", False) or not getattr(config, "commander", None):
        raise ValueError("No player is authorized to give this agent orders")
    typed = Lines() if typed is None else typed
    knowledge = knowledge_for(config)
    requests, diet = knowledge.policy["requests"], knowledge.policy["food"]
    stormy, rested = False, 0  # Why he took shelter, and when he may try his bed again.
    dug_in, stuck = False, 0  # In a shelter he has not climbed out of, and failed attempts to leave.
    postponed = None  # An order to take up again in the morning.
    exposed = 0  # Rounds to wait after finding no place to dig in.
    ledges = set()  # Ledges at the water he has already tried to leave.
    floating = None  # Since when he has been waiting beside someone in the water.
    chased = 0, 0  # Escape moves so far, and when the last escape ended.
    body = {}  # Latest health, hunger and inventory.
    folder = state.folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    world_key = state.key(sites.scope(config))  # Names the files of this world, which all agents share.
    own_key = world_key + knowledge.policy["council"]["files"]  # And those of this agent.
    spent = 0  # Actions since the last heard message. The adapter allows a limited number.
    animals = {}  # Animals in sight lately, by the server's ID for them.
    shunned = set()  # Animals he could not get at during this order.
    visits, searched, crumbs = {}, {}, []  # Remembered places looked at, tests for success on the way, and his trail.
    atlas = Atlas(folder / "atlas" / world_key)
    experience = Experience(folder / "experience" / (requests["name"].lower() + ".json"))
    assignments = Assignments(folder / "assignments" / (own_key + ".json"))
    owner_at = None  # Where the owner stood when he last listened.
    granted, resting, shelved, idle_since = False, False, False, monotonic()
    diary = Diary(folder / "initiative" / (own_key + ".json"))
    goals = Goals(folder / "goals" / (own_key + ".json"))
    hopes = Wishes(folder / "wishes" / (own_key + ".json"))
    doing, striving = None, False  # What he has chosen to do, in words, and whether that is for his goal.
    resumed = False  # Is at work on an old order that he took up again by himself.
    free, own, eager = True, False, False  # May find work for himself, is doing such work, and need not wait to begin.
    besieged = False  # A creeper stands outside his shelter, and he waits until it is gone.
    idled = [0]  # Stages in a row that brought nothing into the closet.
    allowed = until = None  # How many minutes he gives the work at hand, and when they are over. None for as long as it takes.
    puzzling_out = False  # Whether he is trying something else, because he was stuck.
    overtime = 0  # Actions beyond the usual number, for work he chose and has the time for.
    waiting, paused = (), (None, None)  # The kinds of work that could be done now, and the time left for sorting that goes on after a pause.
    moving = False  # There is more to do in the closet: to set it up, or with "sort" to sort what is in it. He goes on by himself, with a new allowance of actions each time.
    kiln = None  # The metal he was told to smelt, or "" for all of it. He goes on with that until nothing is left.
    pressing = []  # Orders that ended work he had chosen himself.
    queue = deque()  # Orders to carry out after the one he is working on.
    unclear = ""  # The last order he did not understand, without his name.
    unforged = set()  # Weapons he has already tried to make for this order.
    landed = {}  # Animals that came down from a tree, where he last saw them.
    treed = set()  # Animals in trees he has mentioned.
    news = []  # Things learned that he has not told yet.
    puzzling = set()  # The chests that have such a sign.
    belong = {}  # The items that go with what is written on signs, by its words.
    named = []  # Places that got their name from a sign and that nobody has told the owner about yet.
    strange_places = {}  # The same for signs that stand by themselves and speak of a farm or an entrance.
    riddles = {}  # What is written at chests and means nothing to him, and whether he has said so.
    advisor, keeper = (resolve_knowledge(config["version"], world=config["world"], agent=knowledge.policy["council"][role])
                       for role in ("planner", "keeper"))
    taught = knowledge, advisor  # Shared knowledge, before anything the server adds.
    cookbook = Cookbook(folder / "recipes" / (world_key + ".json"))
    planner, keeper = advisor.policy["requests"]["name"], keeper.policy["requests"]["name"]
    scouts = {direction: resolve_knowledge(config["version"], world=config["world"], agent=agent).policy["requests"]
              for direction, agent in knowledge.policy["council"]["explorers"].items()}
    guides, hails = {direction: known["name"] for direction, known in scouts.items()}, {known["name"]: known["hail"] for known in scouts.values()}
    # Whoever does not lead leaves orders to the planner and the keeper to the one who does. Otherwise two would answer.
    team = (requests["name"], *((planner, keeper) if knowledge.policy["council"]["leads"] else ()), *guides.values())
    explorers = Explorers(guides, knowledge.policy["expedition"],
                          folder / "explorers" / (own_key + ".json"))
    def reaches():
        """How far each kind of trip goes before Caesar widens it."""
        return dict(explore=knowledge.policy["chart"]["reach"], tunnels=knowledge.policy["mine"]["length"], caves=knowledge.policy["mine"]["caves"]["deepest"])

    ranges = Ranges(reaches(), knowledge.policy["ranges"]["steps"], knowledge.policy["tiers"], folder / "ranges" / (own_key + ".json"))
    chart = Chart(dict(knowledge.policy["chart"], reach=ranges.far("explore")), folder / "explorers" / (own_key + "-chart.json"))
    mine = Mine(folder / "mines" / (world_key + ".json"))
    claims = state.Claims(folder / "claims" / world_key)
    wits = Wits(folder / "lessons" / (world_key + ".json"), requests["name"])  # What to do when he is stuck, shared by all.
    worded = {}  # The reason behind each sentence he has said about trouble.
    scales = []  # His choices when he last thought about what to do, with what speaks for each.
    motive = ""  # Why he does what he does now.
    chore, latest, tricky = "own", None, 0  # What he is at, the last idea of his own, and how often he had trouble so far.
    hut = folder / "shelters" / (own_key + ".json")  # The blocks he put around himself, also for the next session.

    def shell():
        with contextlib.suppress(OSError, ValueError):
            return [[int(n) for n in p] for p in json.loads(hut.read_text(encoding="utf-8"))]
        return []

    def keep_shell(blocks):
        with contextlib.suppress(OSError):
            state.write(hut, json.dumps(blocks) + "\n")

    async def come_out():
        """Take the blocks around him away, or climb out of the hole. Return whether he is out."""
        blocks = shell()
        nonlocal besieged
        passed, events = await execute(None, "emerge", dict(shell=blocks) if blocks else None)
        lurks = events[-1]["result"].get("failure") == "creeper-outside"
        if lurks and not besieged:
            await say("besieged")
        besieged = lurks
        if blocks and "shell" in events[-1]["result"]:
            keep_shell(events[-1]["result"]["shell"] if not passed else [])
        return passed

    link = LiveLink(player.BRIDGE, cache, config.commander, knowledge.policy["danger"]["keep"],
                    requests["replies"]["leaving"])
    typed.notify = link.interrupt
    advising = set()  # Questions to the model that are not answered yet.
    model = None
    if knowledge.policy["advice"]["mode"] != "off":
        model = inference_core.connect(getattr(config, "inference", None), seconds=knowledge.policy["advice"]["seconds"])

    def labour(wanted):
        """What kind of work it is, by name."""
        name = wanted[0] if isinstance(wanted, tuple) else wanted
        return {Farming: "farm", Planting: "trees", Mining: "mine", Mapping: "explore", Campaign: "make", Errand: "stock"}.get(type(wanted)) or {"mining": "mine", "chart": "explore"}.get(name, name) or "own"

    def reckon(wanted):
        """The first step of every piece of work: how long to keep at it. The questions for that are in the knowledge files."""
        nonlocal allowed, until, overtime
        rules, kind = knowledge.policy["timing"], labour(wanted)
        allowed, until, overtime = None, None, 0
        if kind not in rules["work"]:
            return
        if own and kind == "mine":
            overtime = max(0, rules["work"][kind]["actions"]-knowledge.policy["mine"]["actions"])
        short = None
        if own and kind == "farm":
            short = not fed(Counter(totals(body["inventory"]))+Counter(at_hand()), knowledge)
        elif own and kind == "mine" and getattr(wanted, "goal", None) in knowledge.policy["mine"]["wants"]:
            short = plenty(wanted.goal, wealth(), knowledge.policy["mine"]) < 1
        left = (knowledge.policy["shelter"]["dusk"]-link.time)/1200  # So many ticks are a minute.
        facts = dict(ordered=not own, short=short, waiting=bool(set(waiting)-{kind, "explore", "mine"}), health=body.get("health"), daylight=None if left <= 0 else left)
        allowed, answers = walk_through(kind, facts, rules, knowledge.policy["interests"])
        for question, answer in answers:
            print(f"  {question} {('yes' if answer else 'no') if isinstance(answer, bool) else round(answer, 1)}")
        print(f"  {rules['work'][kind]['lead'].capitalize()}: {kind}, " + ("until it is done" if allowed is None else f"{allowed:.1f} minutes"), flush=True)

    def stamina():
        """How many actions one piece of work may take, with the way home. Who mines because he likes it gets more, and the adapter has the last word."""
        return knowledge.policy["expedition"]["actions"]+overtime

    def begin_work():
        """He has arrived, so the time starts to count."""
        nonlocal until
        if allowed is not None and until is None:
            until = monotonic()+allowed*60

    def time_up():
        return until is not None and monotonic() > until

    def dark():
        """Night, or a storm that is as good as one."""
        return link.storm or link.time >= knowledge.policy["shelter"]["dusk"]

    def overhead():
        """Whether everything after him flies. Then a roof helps and running does not."""
        return bool(link.threats) and all("flies" in knowledge.mechanics["mobs"][t["name"]] for t in link.threats)

    hurried = 0  # Until when he hurries in the mine.

    def disturbed():
        """Danger or nightfall, which end an order for now."""
        if link.threats:
            return "danger"
        if abroad():
            return None
        return "night" if dark() and not exposed and not underground() else None

    def abroad():
        """In the Nether. Day and night, the map and all the places he knows do not count there."""
        return body.get("world") == "the_nether"

    def underground():
        """Down in the mine it is the same by day and by night, and the map of the land does not apply."""
        return bool(body) and not abroad() and mine.inside(tuple(floor(n) for n in body["position"]))

    def note(kind, **entry):
        """What he was told and what he said, so that a misunderstanding can be looked up. Only lines addressed to the team."""
        path = folder / "talk.jsonl"
        with contextlib.suppress(OSError):
            if not path.exists():
                path.touch(mode=0o600)
            state.append(path, json.dumps(dict(timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"), world=config["world"], agent=requests["name"], kind=kind, **entry)))

    def beaten():
        """The adapter has signed him out, nearly dead. Signing in again at once would be the end of him."""
        ranges.hold(knowledge.policy["ranges"]["hold_minutes"])
        if mine.entrance and body.get("position") and (underground() or gap(standing(), mine.entrance) <= 12):
            if underground():
                spot = standing()
                mine.driven[spot] = max(mine.driven.get(spot, 0), knowledge.policy["mine"]["caves"]["driven"])
                mine.save()
            # He does not go back there by himself. The owner says when.
            diary.missed("mine", knowledge.policy["initiative"]["full_minutes"])
            for entry in assignments.items:
                if entry["kind"] == "mine" and entry["state"] == "open":
                    entry.update(state="paused", why=NEARLY)
            assignments.save()
        raise Leaving("Signed out to stay alive at {} {} {}.".format(*standing()) if body.get("position") else "Signed out to stay alive.")

    async def ask(action, plan):
        """Talking and listening are not world actions, so they are not logged."""
        events = await link.exchange(dict(v=1, config=config, action=action, direction="auto", blocks=5, plan=plan))
        if len(events) > 1 and events[1].get("dimension"):
            body["world"] = events[1]["dimension"]
        if failure := events[-1]["result"].get("failure"):
            if failure == "last-resort":
                beaten()
            raise RuntimeError(f"Disconnected ({failure})")
        return events[-1]["result"]

    async def say(reply, by=None, **values):
        """Agents without a body speak through this one."""
        text = fill(requests["replies"][reply], **{"me": requests["name"], **values})
        if hail := hails.get(by):
            text = f"{hail} {text}"  # So that one hears at once that a scout is speaking.
        print(f"{by or requests['name']}: {text}", flush=True)
        note("said", by=by or requests["name"], text=text)
        for line in chat_lines(text, by or ""):
            await ask("say", dict(text=line))
        if reply in requests["located"]:
            stumble(reply, values.get("why"))
            await say("whereabouts", **dict(zip("xyz", (floor(n) for n in body["position"]))))

    def because(key, **values):
        """Why something is over or does not work, in the words of the settings."""
        text = fill(requests["reasons"][key], **values)
        worded[text] = key
        return text

    def stumble(reply, why):
        """Trouble has a name that does not depend on the spot or the thing, so that it is known again elsewhere."""
        nonlocal tricky
        rules = knowledge.policy["stuck"]
        said = str(why or "")  # It may be the error itself.
        trouble = getattr(why, "reason", None) or worded.get(said) or "".join("#" if c.isdigit() else c for c in said) or reply
        if puzzling_out or not body.get("position") or {reply, trouble} & set(rules["ignore"]):
            return
        tricky += 1
        wits.trouble(trouble, standing(), chore, rules)

    def blocked(key, kind=TaskBlocked, **values):
        """The error for it. Decisions go by its `reason`, which is the key."""
        error = kind(because(key, **values))
        error.reason = key
        return error

    async def hear(seconds, resume=False):
        """Requests from the owner's chat, then from this terminal, where the name is optional."""
        lines, typed[:] = list(typed), []
        result = await ask("listen", dict(seconds=0 if lines else seconds, typed=bool(lines), resume=resume, sight=knowledge.policy["marks"]["sight"]))
        heard = result["heard"]
        body.update(result["state"])
        nonlocal spent, granted, unclear, owner_at
        owner_at = (result.get("speaker") or {}).get("place")
        granted = result.get("granted") is True
        if heard or lines or granted:
            spent = 0

        def meaning(text):
            """An order may be addressed to any agent of the team."""
            nonlocal unclear
            marks = sites.kept(config, "marks")
            for name in team:
                if told := remark(text, dict(requests, name=name, satellites=knowledge.policy["satellites"]), marks):
                    return [told]
            things = [thing for names in knowledge.mechanics["kinds"].values() for thing in names]
            found = [(intents(text, dict(requests, name=name), knowledge.recipes, knowledge.gather, guides, knowledge.mechanics["crops"], knowledge.mechanics["found"], things), name)
                     for name in team]
            best, name = next((f for f in found if f[0] and understood(f[0][0])), next((f for f in found if f[0]), ([], None)))
            if best and not understood(best[0]):
                unclear = " ".join(addressed(text, dict(requests, name=name)) or ())
            return best

        def take(text, found):
            if found:
                note("heard", text=text, understood=found)
                queue.extend(found[1:])  # "Harvest the wheat and then make bread."
            return found[:1]

        wanted = [found for text in heard for found in take(text, meaning(text))]
        for text in lines:
            found = meaning(text)
            if not found or not understood(found[0]):
                found = meaning(f"{requests['name']} {text}")
            wanted += take(text, found)
        return wanted

    async def refresh():
        """Take over the knowledge files when they have changed, between two pieces of work. What does not hold up is refused, and the old settings stay."""
        nonlocal knowledge, requests, diet, advisor, keeper, planner, taught, guides, hails, team
        if (watch := getattr(config, "watch", None)) is None:
            return
        try:
            if (new := watch.poll()) is None:
                return
            if new.policy["requests"]["name"] != requests["name"] or new.policy["council"] != knowledge.policy["council"]:
                raise ValueError("another name or council takes a restart")
            # This program may be older than the files. What it needs has to be there still.
            if gone := [name for name, part in knowledge.policy.items() if name not in new.policy or isinstance(part, dict) and not part.keys() <= new.policy[name].keys()] or \
                    [name for name in requests["replies"] if name not in new.policy["requests"]["replies"]]:
                raise ValueError(f"{gone[0]} has lost something, which takes a restart")
            roles = [resolve_knowledge(config["version"], world=config["world"], agent=new.policy["council"][role]) for role in ("planner", "keeper")]
            known = {direction: resolve_knowledge(config["version"], world=config["world"], agent=agent).policy["requests"] for direction, agent in new.policy["council"]["explorers"].items()}
            if not (await ask("settings", None))["reloaded"]:
                raise ValueError("the adapter refused them")
        except ValueError as exc:
            print("The new settings are not in use.", exc, flush=True)
            return await say("settings_bad", why=str(exc)[:80])
        config.knowledge = knowledge = new
        requests, diet, advisor, taught = new.policy["requests"], new.policy["food"], roles[0], (new, roles[0])
        with contextlib.suppress(ValueError):
            knowledge, advisor = (cookbook.teach(entry) for entry in taught)
        planner, keeper = (role.policy["requests"]["name"] for role in roles)
        guides, hails = {direction: entry["name"] for direction, entry in known.items()}, {entry["name"]: entry["hail"] for entry in known.values()}
        team = (requests["name"], *((planner, keeper) if new.policy["council"]["leads"] else ()), *guides.values())
        ranges.set(reaches(), new.policy["ranges"]["steps"], new.policy["tiers"])
        chart.rules = dict(new.policy["chart"], reach=ranges.far("explore"))
        explorers.names, explorers.rules = guides, new.policy["expedition"]
        belong.clear()
        await say("settings")

    async def study(asked=False):
        """The keeper reads the recipes the server announces. The planner uses them from then on."""
        nonlocal knowledge, advisor
        pages = [await ask("recipes", dict(start=0))]
        while (read := sum(len(page["recipes"]) for page in pages)) < pages[0]["total"]:
            pages.append(await ask("recipes", dict(start=read)))
            if not pages[-1]["recipes"]:
                break
        if not pages[0]["total"]:
            print("The server has sent no recipes, or none that can be read. Shared knowledge still counts.", flush=True)
            return await say("bookless", by=keeper) if asked else None
        changed = cookbook.take(pages)
        try:
            knowledge, advisor = (cookbook.teach(known) for known in taught)
        except ValueError as exc:
            print("The server's recipes don't fit the rules, so they can only be looked up.", exc)
        if changed or asked:
            await say("recipes", by=keeper, n=len(cookbook.recipes), size=cookbook.added)
            if cookbook.strange:
                await say("strange", by=keeper, n=cookbook.strange)

    async def explain(item):
        """How something is made, whether or not he can make it himself."""
        name = knowledge.members(item)[0] if item else object_of(unclear.split(), requests).removeprefix("a ").removeprefix("an ").replace(" ", "_")
        if (recipe := cookbook.lookup(name, knowledge)) is None:
            return await say("cannot", by=keeper, item=spoken(name))
        made, inputs, place = recipe
        await say("recipe_"+place, by=keeper, item=plural(name, made) if made > 1 else spoken(name),
                  items=listed(inputs))

    async def whence(item):
        """Where something comes from: made, gathered, or from a place that is known only by name."""
        if item in knowledge.recipes:
            return await explain(item)
        _, words = discovery.origin(knowledge.members(item)[0], knowledge) if item else (None, None)
        name = spoken(item) if item else object_of(unclear.split(), requests).removesuffix(" come from").removesuffix(" from")
        await (say("origin", by=keeper, item=name, place=words) if words else say("origin_unknown", by=keeper, item=name))

    async def long_for(goal, quantity):
        """He was asked for something and cannot make it yet. He tells what is missing and where that is, and keeps it in mind. Return whether that was the trouble."""
        lacks = discovery.missing(goal, quantity, totals(body["inventory"]), at_hand(), advisor)
        if not lacks:
            return False
        await recall_land()
        if scheme := chain(goal, quantity):
            # He sees a way, so he goes and does it instead of telling what is missing.
            await say("wish_plan", by=planner, item=spoken(goal), items=", ".join(map(in_words, scheme.deeds)))
            hopes.want(goal, quantity, lacks)
            goals.forget("wish")
            goals.chores = None
            return True
        await say("needs", by=planner, item=spoken(goal), items=listed(lacks))
        for item in list(lacks)[:3]:
            await whence(item)
        if first := discovery.way(lacks, wealth(), knowledge):
            await say("wish_way", by=planner, items=listed(first))
        hopes.want(goal, quantity, lacks)
        goals.forget("wish")
        await say("wish_kept", item=spoken(goal))
        return True

    async def puzzled():
        """Say what he did not understand, with the nearest thing he knows."""
        phrase = closest(unclear, requests, requests["alike"]["guess"])
        await say("guess", item=phrase) if phrase else await say("unknown")

    mended = Counter()  # What he hoed in a field and has not told yet.
    pit = [None]  # Where he found no way out of a hole, or was in none.

    async def climb_out_of_pit():
        """When no way leads on, he may be in a hole, on a tree or inside a pumpkin that grew there. Then he cuts steps into its side, the leaves under his feet, or the pumpkin.
        Return whether he got out."""
        spot = tuple(floor(n) for n in body["position"])
        if spot == pit[0] or underground() or disturbed():
            return False
        passed, events = await execute(None, "climb", None)
        if passed and (events[-1]["result"]["climbed"] or events[-1]["result"].get("freed")):
            return True
        pit[0] = spot
        return False

    worn = []  # What he had on when he last looked.
    room = {}  # The closet, as he has measured it.
    looked_up = set()  # The wider steps for which he has taken up exploring again.
    perch = [None]  # Where he stands on something and found no way down.

    def meant(name):
        """What a place with this name is for, or None."""
        return purpose(name, knowledge.policy["satellites"], requests["items"]["crops"])

    def satellites(kind):
        """The places of home that are for this, as (position, crops), the nearest to home first."""
        if (site := sites.home(config)) is None:
            return []
        found = [(tuple(m["position"]), use[1]) for m in sites.kept(config, "marks") if (use := meant(m["name"])) and use[0] == kind]
        return sorted((s for s in found if gap(s[0], site["position"]) <= knowledge.policy["home"]["range"]), key=lambda s: gap(s[0], site["position"]))

    async def execute(order, action, plan):
        events = []
        held = (next((entry["items"] for blocks, entry in ledger().items() if tuple(plan["position"]) in blocks), None)
                if action in ("look", "take", "store", "withdraw") and "position" in (plan or {}) else None)
        with contextlib.redirect_stdout(io.StringIO()):
            code = await player.execute(config, action, (plan or {}).get("direction", "auto"), cache, plan, events,
                                        task_id=order and order.run.id, link=link)
        nonlocal spent
        spent += 1
        result = events[-1]["result"]
        body.update(result.get("state") or events[1].get("state") or {} if len(events) > 1 else {})
        if len(events) > 1 and (world := (result.get("passed") or {}).get("world") or events[1].get("dimension")):
            body["world"] = world
        if result.get("failure") == "last-resort":
            beaten()
        if abroad():
            return code == 0, events  # Nothing he sees over there belongs on the map of this world.
        # Refused before it began, or cut short by a mob: neither says anything about the ground.
        if begun := len(events) > 1 and events[1].get("state"):
            if code == 0 or not disturbed():
                learn(action, plan or {}, code == 0, result, begun["health"])
        if code == 0 and "atlas" in result and not underground():
            atlas.take(result["atlas"], result["animals"])
        if code == 0 and "animals" in result:
            here, shown = events[1]["state"]["position"], {a["id"]: a for a in result["animals"]}
            # One that should be in view and is not has gone.
            for old in [i for i, a in animals.items() if i not in shown and gap(a["position"], here) <= 12]:
                del animals[old]
            animals.update({i: a for i, a in shown.items() if i not in shunned})
        if code == 0 and "labels" in result:
            now = hermione.reread(sites.kept(config, "signs"), result["labels"], [floor(n) for n in events[1]["state"]["position"]])
            if now != sites.kept(config, "signs"):
                sites.keep(config, "signs", now)
            for label in result["labels"]:
                (puzzling.update if label["text"] and not label["kind"] else puzzling.difference_update)(tuple(p) for p in label["blocks"])
                if label["text"] and not label["kind"]:
                    riddles.setdefault(label["text"], False)
            if "boards" in result:
                marks = sites.kept(config, "marks")
                now, new = nameplates(marks, result["boards"]["signs"], events[1]["state"]["position"], result["boards"]["reach"]-8, knowledge.policy["marks"]["same"], meant)
                if now != marks:
                    sites.keep(config, "marks", now)
                named.extend(new)
                for board in result["boards"]["signs"]:
                    if like_a_place(board["text"], knowledge.policy["satellites"]) and not meant(board["text"]):
                        strange_places.setdefault(board["text"], False)
        elif result.get("failure") == "chest-changed" and held:
            most = dict(sorted(held.items(), key=lambda known: -known[1])[:5])
            news.append(("loss", dict(zip("xyz", plan["position"]), items=listed(most) + (" and more" if len(held) > len(most) else ""))))
        elif result.get("failure") == "chest-private":  # The sign is new to him.
            sites.change(config, "signs", lambda now: [*now, dict(blocks=[list(plan["position"])], kind="private")])
        if code == 0 and action == "survey" and result.get("perched") and (spot := tuple(body["position"])) != perch[0]:
            # On top of a chest or a bed no walk can begin. He steps down first and then looks again.
            down, after = await execute(order, "alight", None)
            if down:
                return await execute(order, action, plan)
            if after[-1]["result"].get("failure") == "terrain-obstruction":
                perch[0] = spot  # There is no way down until something changes.
        return code == 0, events

    def learn(action, plan, passed, result, health):
        """Add how a move went to what he knows. The first success of a kind is worth telling."""
        failure = result.get("failure")
        if action not in ("navigate", "down", "swim", "trim", "shake") or failure in ("interrupted", "start-mismatch", "daylight-required", "survival-stop"):
            return
        hurt = max(0, ceil(health - result.get("state", {}).get("health", health)))
        if plan.get("ashore"):
            return
        if action == "swim" or action == "down" and plan.get("depth") == 2:
            what, size = ("swim", plan["cells"]) if action == "swim" else ("drop", 2)
            if experience.record(what, passed, hurt, size):
                news.append((what, dict(size=size)))
        elif action in ("trim", "shake"):
            for name in result.get("leaves", ()):
                if experience.record(name, passed, hurt):
                    news.append(("leaves", dict(item=spoken(name))))
        elif action == "navigate":
            for name in (result.get("movement") or {}).get("plants", ()):
                experience.record("plants", passed, hurt)
                if experience.record(name, passed, hurt):
                    news.append(("plant", dict(item=spoken(name))))
            if blocker := (result.get("blocker") or {}).get("block"):
                experience.record(blocker, False)

    async def answer(wanted):
        """Questions that can be answered at any time. Return whether this was one. A question that goes wrong does not sign him out."""
        try:
            return await respond(wanted)
        except (AttributeError, LookupError, TypeError):
            note("trouble", text=traceback.format_exc()[-2000:])
            await puzzled()
            return True

    async def respond(wanted):
        nonlocal free, eager, exposed, rested
        if wanted == "sleep":
            if dark():
                exposed = rested = 0  # This ends what he is doing, and he goes to bed.
            else:
                await say("wakeful")
        elif wanted == "where":
            await say("whereabouts", **dict(zip("xyz", (floor(n) for n in body["position"]))))
        elif wanted == "tasks":
            left = [plural(i["goal"].removeprefix("$"), i["quantity"]) for i in assignments.items]
            if own and doing:
                await say("chosen", item=doing)
                if motive:
                    await say("chosen_why", why=motive)
                if allowed is not None:
                    await say("chosen_time", n=ceil(allowed))
            if left:
                await say("pending", by=planner, items=", ".join(left))
            elif not (own and doing):
                await say("nothing", by=planner)
            if goals.now:
                await say("aim", item=knowledge.policy["goals"]["names"][goals.now["kind"]])
            if hopes.items:
                await say("wishing", items=", ".join(spoken(i["goal"]) for i in hopes.items[-3:]))
        elif wanted == "goal":
            await (say("aim", item=knowledge.policy["goals"]["names"][goals.now["kind"]]) if goals.now else say("aimless"))
        elif wanted == "aspire":
            if goals.now:
                goals.chores = None
                await say("aim", item=knowledge.policy["goals"]["names"][goals.now["kind"]])
            else:
                goals.wake()
                await say("aspiring")
            free = eager = True
        elif wanted == "unaspire":
            if goals.now:
                goals.drop(knowledge.policy["goals"]["aside_minutes"])
                await say("aim_dropped")
            else:
                await say("aimless")
        elif wanted == "busy":
            free = eager = True
            await say("self_starting")
        elif wanted == "rest":
            free = False
            await say("waiting")
        elif wanted == "ideas":
            names, options = knowledge.policy["initiative"]["names"], consider()
            await (say("could", by=planner, items=", ".join(names[i.kind].replace("{item}", idea_label(i)) for i in options[:4])) if options
                   else say("idealess", by=planner))
        elif wanted == "recipes":
            await study(asked=True)
        elif isinstance(wanted, tuple) and wanted[0] == "recipe":
            await explain(wanted[1])
        elif isinstance(wanted, tuple) and wanted[0] == "origin":
            await whence(wanted[1])
        elif isinstance(wanted, tuple) and wanted[0] == "held" and wanted[1] is None:
            await say("untracked", by=keeper, item=object_of(unclear.split(), requests))
        elif isinstance(wanted, tuple) and wanted[0] == "held":
            # As the chests were when someone last looked, and what he carries.
            owned = Counter(totals(body["inventory"])) + Counter(at_hand())
            known = {name: owned[name] for name in knowledge.members(wanted[1]) if owned[name]}
            await (say("owned", by=keeper, items=listed(known)) if known
                   else say("unheld", by=keeper, item=spoken(wanted[1])))
        elif isinstance(wanted, tuple) and wanted[0] == "mark":
            _, name, position = wanted
            position = position or owner_at and [floor(n) for n in owner_at]
            if not position:
                await say("unlocated", by=keeper, item=name)
                return True
            others = lambda marks: [m for m in marks if m["name"] != name or gap(m["position"], position) > knowledge.policy["marks"]["same"]]
            sites.change(config, "marks", lambda marks: [*others(marks), dict(name=name, position=position, recorded=datetime.now(timezone.utc).isoformat(timespec="seconds"))])
            await say("noted", by=keeper, item=name, **dict(zip("xyz", position)))
        elif isinstance(wanted, tuple) and wanted[0] == "unmark":
            marks = sites.kept(config, "marks")
            if place := recall(marks, wanted[1], body["position"], requests["items"]):
                sites.change(config, "marks", lambda now: [m for m in now if m != place])
                await say("unmarked", by=keeper, item=place["name"])
        elif wanted == "nameless":
            await say("nameless", by=keeper)
        elif wanted == "places":
            marks = sorted(sites.kept(config, "marks"), key=lambda m: gap(m["position"], body["position"]))
            if not marks:
                await say("placeless", by=keeper)
            for mark in marks[:4]:
                await say("marked", by=keeper, item=mark["name"], **dict(zip("xyz", mark["position"])))
        elif isinstance(wanted, tuple) and wanted[0] == "find" and (mark := recall(sites.kept(config, "marks"),
                spoken(wanted[1]) if wanted[1] else object_of(unclear.split(), requests), body["position"], requests["items"])):
            await say("marked", by=keeper, item=mark["name"], **dict(zip("xyz", mark["position"])))
        elif isinstance(wanted, tuple) and wanted[0] == "find":
            if wanted[1] is None:
                await say("untracked", by=keeper, item=object_of(unclear.split(), requests))
                return True
            names = {knowledge.gather[n].get("source", n) for n in knowledge.members(wanted[1])}
            label = spoken(wanted[1])
            below = [at for at, name in mine.ores.items() if name.removeprefix("deepslate_") in names]
            place = min([*atlas.find(names, body["position"], 10**6), *below], key=lambda p: gap(p, body["position"]), default=None)
            await (say("spotted", by=keeper, item=label, **dict(zip("xyz", place))) if place
                   else say("unspotted", by=keeper, item=label))
        else:
            return False
        return True

    async def attend(resume=False):
        """Answer during an order. The newest request that ends it wins. With `resume` the next piece of the work gets actions of its own."""
        nonlocal free
        ending = None
        for wanted in await hear(0, resume=resume):
            if own and wanted in ("stop", "rest"):
                free, ending = False, "stop"
                pressing.clear()
            elif striving and wanted == "unaspire":
                await answer(wanted)
                ending = "stop"
            elif (own or resumed) and wanted != "come" and is_job(wanted) and not (isinstance(wanted, tuple) and wanted[0] in ("hint", *QUESTIONS)):
                pressing.append(wanted)  # An order goes before what he chose himself, also before an old one.
                ending = "stop"
            elif wanted in ("stop", "come"):
                if wanted == "stop":
                    pressing.clear()
                ending = wanted
            elif wanted == "forget":
                pressing.clear()
                assignments.drop()
                hopes.drop()
                await say("forgotten")
                ending = "stop"
            elif isinstance(wanted, tuple) and wanted[0] == "hint":
                ending = ending or "hint"
            elif await answer(wanted):
                pass
            elif is_job(wanted):
                queue.append(wanted)
                await say("queued")
            else:
                await (puzzled() if wanted == "unknown" else say("busy"))
        return ending

    async def perform(order, goal):
        """Run and record one order. Problems end the order, a lost connection ends the session."""
        busy, link.working = link.working, True
        record = dict(task_id=order.run.id, world=config["world"], agent=requests["name"], goal=goal, source="chat")
        try:
            return await order.execute()
        except Interrupted as stop:
            return stop
        except (RuntimeError, ValueError, OSError):
            if link.process is None:
                raise
            return order.run.state
        finally:
            link.working = busy
            atlas.flush()
            record.update(state=order.run.state, history=[asdict(event) for event in order.run.history])
            state.append(folder / "tasks.jsonl", json.dumps(record))
            for event in order.run.history:
                print("  " + event.state.value, event.detail, flush=True)

    async def walk(goal=None, quiet=False, until=None, **options):
        """Walk to the owner or a fixed place. Return the finished task and any request that ended it."""
        ending = None
        if goal and satellites("closet") and not underground():
            options = dict(within=knowledge.policy["closet"]["across"]) | options  # The closet may lie on one side of home and a chest on the other.
        if goal and room and in_closet(body["position"]) and (floor(goal[0]), floor(goal[2])) not in room["floor"]:
            await cross((goal[0], room["y"], goal[2]), options.get("food", False))  # No way leads through the walls. Failing that, the walk says so.

        async def command(action, plan):
            if (typed or disturbed() or until and until()) and action != "survey":
                return False, [dict(event="end", result=dict(failure="interrupted"))]
            return await execute(order, action, plan)

        async def stopping():
            nonlocal ending
            ending = disturbed() or await attend() or (until and until() and "sighted")
            return ending in ("stop", "danger", "night") or bool(ending and goal)

        async def announce(reply):
            if not goal and not quiet:
                await say(reply)

        for again in (True, False):
            order = ComeHere(command, stopping, announce, knowledge, goal=goal, atlas=atlas, experience=experience, **options)
            if room and in_closet(body["position"]):
                # From above the map shows only the roof, and he sees no further than a few blocks. The floor he has measured.
                there = {(at[0], at[2]) for at in nearby_memory(config, known_containers)}
                order.ground.level.update({cell: (room["y"], False) for cell in room["floor"]-there})
            state = await perform(order, f"walk to {goal}" if goal else "come here")
            if state == State.SUCCEEDED or ending or order.reason != "blocked" or not again or not await climb_out_of_pit():
                break
        while news:
            what, values = news.pop(0)
            await say("learned_"+what, **values)
        while named:
            place = named.pop(0)
            await say("noted", by=keeper, item=place["name"], **dict(zip("xyz", place["position"])))
        for texts, reply in ((riddles, "riddle"), (strange_places, "riddle_place")):
            for text in [text for text, told in texts.items() if not told]:
                texts[text] = True
                await say(reply, by=keeper, item=text[:40])
        return order, state, ending

    async def come():
        if owner_at and mine.inside(tuple(floor(n) for n in owner_at)):
            return await follow_down(owner_at)

        async def through():
            """Go through the door of the closet when only one of them is inside. Return whether he did and what ended it early."""
            _, events = await execute(None, "survey", None)
            owner = (events[-1]["result"].get("speaker") or {}).get("position")
            if not owner or not await measured(owner) or in_closet(owner) == in_closet(body["position"]):
                return False, None
            ending = await cross(owner)
            return ending is None, ending

        _, ending = await through()
        if ending in ("stop", "danger", "night"):
            return await stopped(ending)
        order, state, ending = await walk()
        for _ in range(3):
            if state == State.SUCCEEDED or ending or disturbed() or order.reason not in ("water", "blocked"):
                break
            # The owner may have gone in since, or from far away he could not tell where the walls are.
            passed, ending = await through()
            if ending in ("stop", "danger", "night"):
                return await stopped(ending)
            if passed:
                order, state, ending = await walk(quiet=order.announced)
                continue
            try:
                met, ending = await swim_over()
            except TaskBlocked as exc:
                return await say("stuck", why=str(exc))
            if met == "beside":
                return await say("arrived")
            if ending in ("stop", "danger", "night"):
                return await stopped(ending)
            if not met:
                break
            order, state, ending = await walk()
        if state != State.SUCCEEDED and (ending := disturbed() or ending) in ("danger", "night"):
            return ending
        await say("arrived" if state == State.SUCCEEDED else
                  order.reason if order.reason in requests["replies"] else "blocked")

    async def swim_over():
        """Get to the land or the water where the owner is, over the water or the long way round. Return how it went and what ended it."""
        nonlocal floating
        result, ground = await look_far()
        owner = (result.get("speaker") or {}).get("position")
        if not owner or not ground:
            return None, None

        def swimming(result):
            place = (result.get("speaker") or {}).get("position")
            return place if place and (atlas.at((floor(place[0]), floor(place[2]))) or (0, ""))[1] == "~" else None

        wet, there = bool(swimming(result)), chart.land(owner)
        around = not wet and there in ground and chart.way(ground, there)
        if around and len(around)*4 <= knowledge.policy["travel"]["direct"]:
            arrived, ending = await travel(there, ground)
            return arrived, ending
        route = chart.swim_to(ground, body["position"], owner, wet)
        if not route:
            if not around:
                return None, None
            return await travel(there, ground)
        await say("swimming")
        outcome, ending = await sail(route[0], ground, target=route[1], follow=swimming if wet else None, daylight=knowledge.policy["chart"]["short_swim"])
        floating = monotonic() if outcome and outcome[0] == "beside" else None
        return outcome and outcome[0], ending

    async def eat():
        """Eat the preferred carried food. Return False when there is none or it did not work."""
        item = food.choice(totals(body["inventory"]), diet)
        if not item or not (await execute(None, "eat", dict(item=item)))[0]:
            return False
        await say("ate", item=spoken(item))
        return True

    async def fetch():
        """Take food from the nearest known chest. Return the request that ended the trip, if any."""
        await say("fetching")
        tried, reply = set(), "foodless"
        await execute(None, "survey", None)
        known = ledger()
        # Those with food in them when last opened go first, wherever they stand, and the other half of a chest holds the same.
        filled = {p for blocks, entry in known.items() if any(entry["items"].get(name) for name in diet["eat"]) for p in blocks}
        for _ in range(diet["chests"]):
            chest = (food.nearest([c for c in boxes() if c in filled], body["position"], diet["range"], tried)
                     or food.nearest(boxes(), body["position"], diet["range"], tried))
            if chest is None:
                break
            tried |= {chest, *next((blocks for blocks in known if chest in blocks), ())}
            arrived, ending = await go_to_chest(chest, food=True)
            if ending := ending or disturbed():
                if ending == "stop":
                    await say("stopped")
                return ending
            if not arrived:
                # Darkness or an injury would stop the next walk as well.
                reply = "dark" if dark() else "hurt" if body["health"] < 10 else reply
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
        return order.run.history[-1].detail.split(". ")[0].rstrip(".")

    async def stopped(ending):
        nonlocal kiln, moving
        if ending == "stop":
            kiln, moving = None, False
        if ending == "stop" and not pressing:
            queue.clear()
            await say("stopped")
        return ending

    async def make(product, quantity):
        """Refuse what cannot be planned at all."""
        if product is None:
            return await say("cannot", item=object_of(unclear.split(), requests))
        if quantity > knowledge.policy["objective_max"]:
            return await say("limit", limit=knowledge.policy["objective_max"])

    async def part(product, quantity):
        """Make something the plan needs. Raises when that fails or is interrupted."""
        order, state = await produce(product, quantity)
        site = sites.home(config)
        if state == State.BLOCKED and order.run.reason == "place.no_site" and site and gap(site["position"], body["position"]) <= knowledge.policy["home"]["near"]:
            # Beside the chests or a field there may be no room for a table. The home spot is open ground.
            arrived, ending = await go(tuple(site["position"]), near=1.5)
            if ending:
                raise Interrupted(ending)
            if arrived:
                order, state = await produce(product, quantity)
        if isinstance(state, Interrupted):
            raise state
        if state != State.SUCCEEDED:
            if ending := disturbed():
                raise Interrupted(ending)
            raise TaskBlocked(reason(order))
        return order

    def shaft():
        """Where the owner said the mine begins, or None."""
        return next((tuple(m["position"]) for m in sites.kept(config, "marks") if m["name"] == MINE), None)

    def standing():
        return tuple(floor(n) for n in body["position"])

    around = []  # Everything hostile he saw when he last looked around in the mine, also far away.

    async def look_below():
        """Look around in the mine and add it to what is known of it."""
        passed, events = await execute(None, "survey", dict(mine=True))
        if not passed:
            raise blocked("dark")
        view = events[-1]["result"]["mine"]
        known, lit = set(mine.spawners), set(mine.lit)
        mine.take(view, standing())
        around[:] = view.get("foes", ())
        for at in sorted(mine.lit-lit):
            await say("spawner_lit", by=keeper, **dict(zip("xyz", at)))
        for at in sorted((mine.spawners-known | lit & mine.spawners)-mine.lit):
            await say("spawner", by=keeper, far=knowledge.policy["mine"]["keep_off"], **dict(zip("xyz", at)))
        return view

    async def tread(path):
        """Follow a known way in the mine, in a hurry when something is after him. Return whether he got to its end. A step that is refused is not tried again on this trip."""
        while len(path) > 1:
            part = path[:STRIDE]
            passed, events = await execute(None, "tread", dict(path=[list(p) for p in part], danger=monotonic() < hurried))
            if passed and not events[-1]["result"]["trod"].get("halted"):
                path = path[len(part)-1:]
                continue
            here = standing()
            if not passed and here in part[:-1]:
                mine.doubt(here, part[part.index(here)+1], events[-1]["result"].get("failure"))
            return False
        return True

    async def reach_mine(top):
        """Get to where the mine begins. It may be under a roof, where the map of the land does not help. Return whether he is there and what ended it early."""
        for near in (12, 6, 3, None):
            passed, events = await execute(None, "survey", dict(mine=True))
            if passed and gap(top, body["position"]) < knowledge.policy["mine"]["stretch"]:
                yard = Mine()
                yard.begin(standing())
                yard.look(events[-1]["result"]["mine"])
                way = (door := yard.beside(top, 1.8)) and standing() in yard.places and yard.way(standing(), door)
                if way and (len(way) == 1 or await tread(way)):
                    return True, None
            if ending := disturbed() or (typed or link.waiting) and await attend():
                return False, ending
            if near and gap(top, body["position"]) > near:
                _, ending = await go(top, near=near, within=knowledge.policy["home"]["range"], legs=knowledge.policy["home"]["legs"])
                if ending:
                    return False, ending
        return False, None

    def indoors():
        """At the top of the mine, but still under a roof."""
        return mine.entrance is not None and gap(mine.entrance, body["position"]) <= 8 and standing() in mine.places-mine.sky

    async def step_out():
        """From the top of the mine to the open sky, on the side of home, where the map of the land applies."""
        view, site = await look_below(), sites.home(config)
        yard = Mine()
        yard.begin(standing())
        yard.look(view)
        cost, _ = yard.costs(standing())
        outside = [p for p in map(tuple, view["sky"]) if p in cost]
        if standing() not in outside and outside:
            goal = min(outside, key=lambda p: cost[p] + (gap(p, site["position"]) if site else 0))
            await tread(yard.way(standing(), goal))

    async def mend_step(top):
        """Put back a step of the stairs that is gone, so that he can get to the top again. Return whether he could."""
        for stand, hole in mine.gaps(standing(), top)[:knowledge.policy["mine"]["turns"]]:
            way = mine.way(standing(), stand)
            if way is None or len(way) > 1 and not await tread(way):
                continue
            passed, events = await execute(None, "plug", dict(cell=list(hole), step=True))
            if passed and events[-1]["result"]["plugged"]:
                mine.places.discard(hole)
                await look_below()
                if mine.way(standing(), top):
                    await say("step_mended", **dict(zip("xyz", hole)))
                    return True
        return False

    async def climb_out():
        """Go up to where the mine begins. Return what ended it early."""
        for _ in range(12):
            if ending := disturbed() or (typed or link.waiting) and await attend():
                if ending == "danger":
                    await retreat()
                    continue
                return ending
            here = standing()
            top = mine.beside(mine.entrance, 6)
            if here not in mine.places or top is None:
                await look_below()
                here, top = standing(), mine.beside(mine.entrance, 6)
            if here == top or not underground() and not dark():
                if not dark():
                    await step_out()
                return None
            way = mine.way(here, top) if top else None
            if way is None:
                await look_below()
                mine.shut.clear()
                if (way := mine.way(standing(), top)) is None:
                    if top and await mend_step(top):
                        continue
                    raise blocked("mine_exit")
            if dark():
                # Up there are the monsters of the night, so he stays below the first steps.
                way = [p for p in way if mine.inside(p)]
                if len(way) < 2:
                    await say("underground")
                    return "night"
            await tread(way)
        if standing() == mine.beside(mine.entrance, 6):
            return None  # The last try did it.
        raise blocked("mine_trapped")

    def menaced():
        """Whether what he sees is more than he should take on: a creeper, or several monsters."""
        return any("explodes" in knowledge.mechanics["mobs"][m["name"]] for m in around) or len(around) >= knowledge.policy["mine"]["caves"]["crowd"]

    def careful(path):
        """How far he goes at once: to the mouth of a cave, and in it only a few steps before he looks and lights it."""
        first = next((n for n, p in enumerate(path) if n and mine.wide(p)), None)
        return path[:knowledge.policy["mine"]["stretch"]] if first is None else path[:first] if first > 1 else path[:knowledge.policy["mine"]["caves"]["steps"]]

    async def fall_back():
        """Out of the cave and a few steps into a narrow way, where only one monster at a time can get at him. Return whether he got there."""
        nonlocal hurried
        for _ in range(12):
            top, here = mine.beside(mine.entrance, 6), standing()
            if here not in mine.places:
                x, y, z = body["position"]
                here = mine.beside((x-.5, y, z-.5), .8) or here
            way = mine.way(here, top) if top and here in mine.places else None
            if not way:
                return False
            narrow = next((n for n in range(len(way)) if not any(mine.wide(p) for p in way[n:n+3])), None)
            if narrow is None:
                return False
            if narrow == 0:
                return True
            hurried = monotonic()+knowledge.policy["mine"]["hurry_seconds"]
            near = [t["position"] for t in link.threats]
            if any(gap(p, t) < gap(here, t) - .5 for p in way[1:4] for t in near):
                await escape()  # It stands in the way.
            else:
                await tread(way[:narrow+3][:STRIDE])
            await execute(None, "survey", None)
        return False

    async def close_off(chased):
        """Close the tunnel towards the cave. Another trip to the caverns can open it again. Return whether it is closed.
        The main way down he closes only when he is `chased`, also when he cannot see it on the stairs. The next trip opens it."""
        here, top = standing(), mine.beside(mine.entrance, 6)
        if others_below() or here not in mine.places or not top:
            return False  # Nobody is locked in.
        out, spine = mine.way(here, top), mine.spine()
        back = [p for p in mine.around(here) if not out or p not in out[:2]]
        main = [p for p in back if p in spine]
        if len(back) != 1 or main and (not chased or back[0][1] > here[1]):
            return False
        cell = back[0][0]+.5, here[1], back[0][2]+.5
        if any(max(abs(t["position"][0]-cell[0]), abs(t["position"][2]-cell[2])) < .8 and here[1]-(.9 if t["name"].endswith("spider") else 1.8) < t["position"][1] < here[1]+2
               for t in link.threats):
            return False  # It stands where the stones would go. Trying only costs time. Further up the stairs there is room over its head.
        passed, events = await execute(None, "plug", dict(cell=[back[0][0], here[1], back[0][2]]))
        if not passed or not events[-1]["result"]["plugged"]:
            return False
        if main:
            mine.stop(here, back[0])
            mine.save()
            await say("plugged")
            return True
        mine.places.discard(back[0])
        side = next(name for name, (dx, dz) in WAYS.items() if (here[0]+dx, here[2]+dz) == (back[0][0], back[0][2]))
        mine.seal(here, side)
        mine.save()
        await say("plugged")
        return True

    async def withdraw_from(spot, rules):
        """Leave this cave alone: back into the tunnel, and close it when something comes after him."""
        nonlocal hurried
        again = any(gap(spot, p) <= knowledge.policy["mine"]["wary"] for p in mine.wary)
        mine.wary.add(spot)
        crowd, chased = menaced(), bool(link.threats)
        if not again and mine.drive(spot, rules):
            await say("cave_bad", **dict(zip("xyz", spot)))
        mine.save()

        async def barred():
            """Close the way when there is more behind him than he should fight, before it comes after him."""
            nonlocal chased
            chased = chased or bool(link.threats)
            alone = link.threats and winnable(link.threats, body["health"], totals(body["inventory"]), knowledge.policy["danger"],
                                              knowledge.mechanics["weapons"], knowledge.mechanics["mobs"])
            if not (crowd or link.threats and not alone) or not await close_off(chased):
                return False
            await look_below()
            return True

        # Where it is narrow he closes the way at once. Running with something at his heels only gets him bitten.
        if not await barred():
            await fall_back()
            for steps in (4, 4, knowledge.policy["mine"]["caves"]["charge"], knowledge.policy["mine"]["caves"]["charge"]):  # From three steps on he runs. On fewer every bite would stop him.
                await look_below()
                if await barred() or not link.threats and not crowd:
                    break
                # No good place to close, or no time for it. A few steps on there may be.
                way = mine.way(standing(), mine.beside(mine.entrance, 6)) if standing() in mine.places else None
                if not way or len(way) < 2:
                    break
                hurried = monotonic()+knowledge.policy["mine"]["hurry_seconds"]
                await tread(way[:steps])
        if link.threats:
            await retreat()

    def daring():
        """Whether this is a lone archer he should charge."""
        return bold(link.threats, body["health"], body.get("worn", ()), totals(body["inventory"]), knowledge.policy["danger"], knowledge.mechanics["weapons"])

    async def rush():
        """Run up to a lone archer and hit it. He gives up when he is hurt, when it cannot be reached or when it gets company."""
        rules, held = knowledge.policy["danger"], weapon(totals(body["inventory"]), knowledge.mechanics["weapons"])
        await say("fighting", mob=spoken(link.threats[0]["name"]))
        for _ in range(rules["charge"]["rushes"]):
            if len(link.threats) != 1 or link.threats[0]["name"] not in rules["charge"]["foes"]:
                return
            foe = link.threats[0]
            # Beside it he goes on hitting. Turning his back would only bring more arrows.
            if body["health"] <= (rules["charge"]["stop"] if foe["distance"] > 2.5 else rules["leave_below"]):
                return
            if foe["distance"] > 2.5:
                x, y, z = body["position"]
                here = standing() if standing() in mine.places else mine.beside((x-.5, y, z-.5), .8)
                goal = mine.beside(tuple(floor(n) for n in foe["position"]), 2.5)
                way = mine.way(here, goal) if here and goal else None
                if way is None:
                    return
                if len(way) > 1:
                    await execute(None, "tread", dict(path=[list(p) for p in way[:6]], danger=True, charge=True))
                    continue
            await execute(None, "fight", dict(danger=True, foes=[foe["name"]], weapon=held, retreat=rules["leave_below"], patience=20))

    async def retreat():
        """Something hostile is near in the mine. Fight it when that goes well, otherwise get away up the stairs."""
        nonlocal hurried
        if daring():
            await rush()
            await execute(None, "survey", None)
        for _ in range(16):
            if not link.threats:
                return
            hurried = monotonic()+knowledge.policy["mine"]["hurry_seconds"]
            top, here = mine.beside(mine.entrance, 6), standing()
            if here not in mine.places:
                # A bite stopped him on the edge of a step. He belongs on the place right beside it.
                x, y, z = body["position"]
                here = mine.beside((x-.5, y, z-.5), .8) or here
            way = mine.way(here, top) if top and here in mine.places else None

            def barred(threats):
                """Whether the way up leads nowhere, or towards one of them."""
                return way is None or len(way) < 2 or any(gap(p, t["position"]) < gap(here, t["position"]) - .5 for p in way[1:4] for t in threats)

            blocked = barred(link.threats)
            if blocked or winnable(link.threats, body["health"], totals(body["inventory"]), knowledge.policy["danger"],
                                   knowledge.mechanics["weapons"], knowledge.mechanics["mobs"]):
                # With what follows him knocked back he runs on, also when he is too badly hurt to go on fighting.
                await escape(lambda threats: threats[0]["distance"] > 2 and standing() == here and not barred(threats))
            else:
                await tread(way[:STRIDE])
            await execute(None, "survey", None)

    async def follow_down(place):
        """Go to the owner, who is in the mine."""
        if not underground():
            arrived, ending = await reach_mine(mine.entrance)
            if not arrived:
                return ending or await say("blocked")
        await say("following")
        for _ in range(12):
            if ending := disturbed() or (typed or link.waiting) and await attend():
                if ending == "danger":
                    await retreat()
                    continue
                return await stopped(ending)
            await look_below()
            goal = mine.beside(place, 4)
            way = mine.way(standing(), goal) if goal and standing() in mine.places else None
            if way is None:
                return await say("blocked")
            if len(way) <= 3:
                return await say("arrived")
            await tread(way[:-1])
        await say("tired")

    def armed(stock):
        """The best sword or axe in there. He can hit with a pickaxe, but nobody goes down to fight with one."""
        return weapon({name: n for name, n in stock.items() if not name.endswith("_pickaxe")}, knowledge.mechanics["weapons"])

    async def outfit(job):
        """Take along what a trip to the mine needs, from the chests at home. Return what ended it early."""
        rules, site = knowledge.policy["mine"], sites.home(config)
        if site and gap(site["position"], body["position"]) > knowledge.policy["home"]["near"]:
            # From far away no walk leads straight to a chest.
            arrived, ending = await go_home()
            if not arrived:
                return ending or "lost"
        if site and (ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None)):
            return ending
        if site and not job.haul:
            # What is worth something does not belong in the bag down there.
            def riches():
                packs = knowledge.mechanics["packs"]
                kinds = {name for pair in packs.items() if pair[0] not in ("coal", "wheat") for name in pair} | smelted(knowledge).keys()
                return {n: c for n, c in surplus(totals(body["inventory"]), knowledge).items() if n in kinds}
            if (cargo := riches()):
                if ending := await stow(tuple(site["position"]), riches):
                    return ending
                if safe := dict(Counter(cargo)-Counter(riches())):
                    await say("returned", items=listed(safe))
        if job.goal is None:
            have = wealth()
            # He was sent, so he goes also when there is little left to find.
            job.goal = shortage(have, rules, sought()) or shortage(have, rules)
            await say(lead(job.goal, have), by=planner, item=spoken(job.goal.replace("raw_", "")))

        async def uses():
            """How many blocks his pickaxes are still good for that can break iron ore."""
            passed, events = await execute(None, "survey", dict(mine=True))
            tools = events[-1]["result"]["mine"]["tools"] if passed else []
            return sum(t["remaining"] for t in tools if t["name"] in (*knowledge.tools["hard_pickaxe"], *rules["swift"]) and not t.get("fine"))

        claims.take("mine-goal-"+job.goal)
        carried, stock = totals(body["inventory"]), at_hand()
        meals = food.carried(carried, diet)
        wanted = {}
        if (torches := min(rules["torches"]-carried.get("torch", 0), stock.get("torch", 0))) > 0:
            wanted["torch"] = torches
        if (mine.too_hard() or job.goal in (CAVERNS, *rules["precious"])) and not carried.get(rules["better"]) and stock.get(rules["better"]):
            wanted[rules["better"]] = 1  # For ore he had to leave behind, or came for.
        for name in diet["eat"]:
            if meals < diet["carry"] and stock.get(name) and knowledge.mechanics["foods"].get(name):
                wanted[name] = min(stock[name], diet["carry"]-meals)
                meals += wanted[name]
        if armed(carried) is None and (sword := armed(stock)):
            wanted[sword] = 1
        if job.goal == CAVERNS and site:
            if ending := await arm_up(wanted):
                return ending
            wanted = {}
        # A fast one of his own comes along on every trip. With that he needs no others, unless it is worn.
        own_picks = [name for name in rules["swift"] if name in knowledge.policy["goals"]["gear"]]
        if site and not any(carried.get(name) for name in own_picks) and (quick := next((name for name in own_picks if stock.get(name)), None)):
            if ending := await withdraw({quick: 1}):
                return ending
        # The pickaxes we have go first, the most worn before the others. He makes one only when they do not last for a trip.
        lasting = {}
        if (lack := rules["wear"] - await uses()) > 0 and stock.get(rules["pickaxe"]):
            wanted[rules["pickaxe"]], lasting[rules["pickaxe"]] = min(stock[rules["pickaxe"]], rules["picks"]), lack
        if wanted and site:
            if ending := await withdraw(wanted, lasting):
                return ending
        if await uses() < rules["wear"]:
            have = totals(body["inventory"]).get(rules["pickaxe"], 0)
            if ending := await campaign(Campaign(rules["pickaxe"], have+1, body["position"])):
                return ending
            if not await uses():
                await say("pickless")
                raise blocked("pickless")
        if totals(body["inventory"]).get("torch", 0) < rules["torches"]//4:
            with contextlib.suppress(KeyError, ValueError):
                plan = decide("torch", 8, totals(body["inventory"]), at_hand(), {}, advisor)
                # Torches are worth a little wood, but no search for coal.
                if set(plan.gather) <= set(knowledge.tree_logs) and not plan.hunt and (ending := await campaign(Campaign("torch", 8, body["position"]))):
                    return ending
        if site and (ending := await furnish(job)):
            return ending
        # This comes last, because he puts such stones away before he makes anything.
        # Something to close holes with, when there is ore in the floor.
        holes = rules["holes"] if job.goal == CAVERNS else min(rules["holes"], sum(mine.floors(at) and at not in mine.refused for at in mine.ores))
        for rubble in ("cobblestone", "cobbled_deepslate") if site else ():
            if (stones := min(holes - sum(fillers(totals(body["inventory"]), knowledge).values()), at_hand().get(rubble, 0)//4)) > 0:
                if ending := await withdraw({rubble: stones}):
                    return ending
        return None

    async def arm_up(wanted):
        """Get ready for the caverns: a sword, and armour as far as there is some or enough iron for it. Return what ended it early."""
        def worn():
            return events[-1]["result"]["worn"] if passed else []

        passed, events = await execute(None, "wear", None)
        before = worn()
        missing = [name for name in knowledge.policy["mine"]["armor"] if not any(on.endswith(name[name.index("_"):]) for on in before)]
        stock = at_hand()
        for name in missing:
            if found := next((n for n in (name, *stock) if stock.get(n) and n.endswith(name[name.index("_"):])), None):
                wanted[found] = 1
        if wanted and (ending := await withdraw(wanted)):
            return ending
        made = [name for name in missing if not any(n.endswith(name[name.index("_"):]) for n in wanted)]
        if armed(totals(body["inventory"])) is None:
            made.insert(0, "stone_sword")
        for name in made:
            # Iron is for other things as well, so he makes armour only when there is enough for three.
            if makes(name, 1 if name == "stone_sword" else knowledge.policy["initiative"]["enough"]) and (ending := await campaign(Campaign(name, 1, body["position"]))):
                return ending
        if armed(totals(body["inventory"])) is None:
            raise blocked("swordless")
        passed, events = await execute(None, "wear", None)
        if (now := worn()) and set(now) != set(before):
            await say("wearing", items=listed(dict.fromkeys(now, 1)))
        return None

    async def furnish(job):
        """Bring what the room in the mine needs, and a shovel, as far as the chests at home give it. Return what ended it early."""
        room = knowledge.policy["mine"]["room"]

        def carried(item):
            return totals(body["inventory"]).get(item, 0)

        wanted = {}
        # Only one of them brings furniture.
        if mine.trips and not others_below() and len(mine.nooks) < knowledge.policy["outpost"]["tries"] and not mine.ready():
            wanted = mine.lacking(room["stations"])
            if short := {item: n-carried(item) for item, n in wanted.items() if carried(item) < n and not makes(item, n)}:
                await say("room_short", by=planner, items=listed(short))
                wanted = {}  # Nothing is made for a room that cannot be finished.
        # By himself he makes it only when there is enough for three. Otherwise he asks, and goes without it for now.
        better = knowledge.policy["mine"]["better"]
        if mine.too_hard():
            await ask_first([better])
        after = job.goal in knowledge.policy["mine"]["precious"]
        better = {better: 1} if (mine.too_hard() or after) and makes(better, 1 if after and job.entry else knowledge.policy["initiative"]["enough"]) else {}
        for item, quantity in {knowledge.policy["mine"]["shovel"]: 1, **better, **wanted}.items():
            if carried(item) < quantity and makes(item, quantity) and (ending := await campaign(Campaign(item, quantity, body["position"]))):
                return ending
        job.build = bool(wanted) and all(carried(item) >= n for item, n in wanted.items())
        if job.build or mine.ready():
            for name, n in supplies(room["supplies"], at_hand(), mine.held(), totals(body["inventory"]), knowledge).items():
                if ending := await withdraw({name: n}):
                    return ending
        return None

    async def build(job, rules):
        """The next bit of work on the room. Return whether there was any."""
        if mine.room is None:
            if not mine.plot(rules):
                job.build = False
                await say("room_failed")
                return False
            await say("room_begin")
        lots, here = mine.room.lots(), standing()
        if not mine.room.dug:
            chain = [mine.room.start, *lots["dig"]]
            left = next((i for i, c in enumerate(chain) if c not in mine.places), None)
            if left is None:
                mine.room.dug = True
                return True
            if here != chain[left-1]:
                path = mine.way(here, chain[left-1])
                if path is None:
                    job.build = False
                    return False
                await tread(path[:knowledge.policy["mine"]["stretch"]])
                return True
            cells = chain[left:left+8]
            passed, events = await execute(None, "delve", dict(cells=[list(c) for c in cells]))
            done = events[-1]["result"].get("delved") or dict(steps=0, why="refused") if passed else dict(steps=0, why="refused")
            mine.places |= set(cells[:done["steps"]])
            if done.get("why") not in (None, "stopped", "worn"):
                # Something is in the way here. The next room is tried somewhere else.
                mine.nooks.append((mine.room.start, mine.room.direction))
                mine.room = None
                if len(mine.nooks) >= knowledge.policy["outpost"]["tries"]:
                    job.build = False
                    await say("room_failed")
            return True
        placed = {at for _, at in mine.room.placed}
        for item, stand, at in lots["put"]:
            if at in placed:
                continue
            before = totals(body["inventory"])
            path = mine.way(here, stand) if before.get(item) and job.walks < 20 else None
            if path is None:
                job.build = False
                return False
            job.walks += 1
            if len(path) > 1:
                await tread(path[:knowledge.policy["mine"]["stretch"]])
                return True
            after = {n: c - (n == item) for n, c in before.items() if c > (n == item)}
            passed, _ = await execute(None, "place", dict(item=item, position=list(at), before=before, after=after, minimumHealth=body["health"], below=True))
            if passed:
                mine.room.placed.append((item, at))
                mine.places.discard(at)
            return True
        if not mine.room.lit:
            path = mine.way(here, lots["torch"])
            if path and len(path) > 1:
                await tread(path[:knowledge.policy["mine"]["stretch"]])
                return True
            mine.room.lit = True
            if path and totals(body["inventory"]).get("torch"):
                await execute(None, "torch", None)
        job.build, job.walks = False, 0
        await say("room_ready", by=keeper, **dict(zip("xyz", lots["post"])))
        return True

    async def fetch_below(items):
        """Take things out of the chests of the room. Return whether he has them all."""
        for blocks, held in list(mine.room.chests):
            wanted = {n: min(c, held.get(n, 0), 64) for n, c in items.items() if held.get(n) and c > 0}
            for name, n in wanted.items():
                passed, events = await execute(None, "withdraw", dict(position=list(blocks[0]), items={name: n}))
                if passed:
                    mine.room.note(events[-1]["result"]["contents"])
                    items = {**items, name: items[name]-events[-1]["result"]["withdrawn"].get(name, 0)}
        return not any(n > 0 for n in items.values())

    def steps_below(product, quantity):
        """How to make something in the room from what is there and on him, or None."""
        stock = Counter(totals(body["inventory"])) + mine.held()
        stock.pop(product, None)
        with contextlib.suppress(KeyError, ValueError):
            steps = production(dict(stock), product, quantity, {"crafting_table"}, knowledge)
            if all(s.action == "craft" and not knowledge.recipes.get(s.product, {}).get("smelt") for s in steps):
                return steps
        return None

    async def make_below(product, quantity):
        """Craft in the room. Return whether it worked."""
        if not (steps := steps_below(product, quantity)):
            return False
        lack, pool = Counter(), Counter(totals(body["inventory"]))
        for step in steps:
            for name, n in step.inputs:
                lack[name] += max(0, n-pool[name])
                pool[name] = max(0, pool[name]-n)
            pool[step.product] += step.made
        if +lack and not await fetch_below(dict(+lack)):
            return False
        for step in steps:
            before, (raw, used) = totals(body["inventory"]), step.inputs[0]
            plan = dict(before=before, after=step.apply(before), minimumHealth=body["health"], ingredient=raw, used=used, product=step.product, made=step.made, below=True)
            if step.station:
                plan["station"] = list(mine.room.spots(step.station)[0])
            if not (await execute(None, "craft", plan))[0]:
                return False
        return True

    async def serve(job, leaving):
        """At the stations of the room: open the chests, tend the furnace, craft, and put away what he does not need."""
        rules, room, posts = knowledge.policy["mine"], knowledge.policy["mine"]["room"], knowledge.policy["outpost"]

        async def opened(action, at, **plan):
            passed, events = await execute(None, action, dict(position=list(at), **plan))
            if passed and "contents" in events[-1]["result"]:
                mine.room.note(events[-1]["result"]["contents"])
            elif not passed and events[-1]["result"].get("failure") == "chest-changed":
                mine.room.lose(at)  # Somebody took it away. He brings a new one next time.
            return events[-1]["result"] if passed else None

        for at in mine.room.spots("chest"):
            if job.haul or not any(at in blocks for blocks, _ in mine.room.chests):
                await opened("look", at)
        for at in mine.room.spots("furnace"):
            stock = Counter(totals(body["inventory"])) + mine.held()
            if job.quota:
                stock.pop(job.goal, None)  # What was ordered stays with him.
            load = None if job.haul else charge(stock, knowledge)  # Ore he came to fetch goes home as it is.
            if load:
                raw, n, fuel = load
                have = totals(body["inventory"])
                if fuel in knowledge.planks and (lack := lumps(n, fuel, knowledge)-have.get(fuel, 0)) > 0:
                    # He saws the planks first, from the same logs.
                    if not await make_below(fuel, lumps(n, fuel, knowledge)):
                        load = None
                    have = totals(body["inventory"])
                if load and not await fetch_below({raw: n-have.get(raw, 0), fuel: lumps(n, fuel, knowledge)-have.get(fuel, 0)}):
                    load = None
            raw, n, fuel = load or (next(iter(smelted(knowledge))), 0, next(iter(knowledge.mechanics["fuels"])))
            result = await opened("stoke", at, input=raw, fuel=fuel, quantity=n)
            if result and result["stoked"]["got"]:
                job.smelting.clear()
            if result and result["stoked"]["loaded"] and raw in smelted(knowledge):
                job.smelting[raw] = n
        made = Counter()
        while not leaving and (lack := rules["torches"]-totals(body["inventory"]).get("torch", 0)) >= 4:
            n = next((n for n in (16, 8, 4) if n <= lack and steps_below("torch", n)), 0)
            if not n or not await make_below("torch", n):
                break
            made["torch"] += n
        passed, events = await execute(None, "survey", dict(mine=True))
        tools = events[-1]["result"]["mine"]["tools"] if passed else []
        if not leaving and passed and sum(t["remaining"] for t in tools if not t.get("fine")) < rules["wear"]//2:
            if not await fetch_below({rules["pickaxe"]: 1}) and await make_below(rules["pickaxe"], 1):
                made[rules["pickaxe"]] += 1
        if not totals(body["inventory"]).get(rules["shovel"]) and await make_below(rules["shovel"], 1):
            made[rules["shovel"]] += 1
        if made:
            await say("room_made", items=listed(made))

        fuels = [goal for goal in room["supplies"] if len(family(goal, knowledge)) == 1]
        shares = {goal: allowance(goal, at_hand(), mine.held(), totals(body["inventory"]), knowledge) for goal in fuels}

        def spare():
            left, rubble = surplus(totals(body["inventory"]), knowledge), knowledge.mechanics["blocks"]["rubble"]
            for name in ("torch", *([job.goal] if job.quota else ()), *(n for n in left if n.endswith("_pickaxe"))):
                left.pop(name, None)  # He needs these down here.
            stones = max(0, room["spare"]-mine.held()["cobblestone"])
            if not leaving and "cobblestone" in left:
                left["cobblestone"] = max(0, left["cobblestone"]-rules["holes"])  # To close holes with.
            left = {n: min(c, stones) if n == "cobblestone" else c for n, c in left.items() if n == "cobblestone" or n not in rubble}
            if leaving:
                # His logs and a share of the coal stay here, everything else goes home with him.
                keep = {n: max(0, shares.get(goal, posts["stack"])-sum(mine.held()[m] for m in family(goal, knowledge))) for goal in room["supplies"] for n in family(goal, knowledge)}
                left = {n: min(c, keep.get(n, 0)) if n != "cobblestone" else c for n, c in left.items()}
            return {n: c for n, c in left.items() if c > 0}

        for at in mine.room.spots("chest"):
            while left := spare():
                await opened("store", at, items=batches(left)[0])
                if spare() == left:
                    break  # It is full.
        if leaving:
            held = mine.held()
            home = {n: min(held[n], posts["stack"]) for n in smelted(knowledge).values() if held[n]}
            home |= {n: min(held[n]-posts["stack"], posts["stack"]) for n in smelted(knowledge) if held[n] > posts["stack"]}
            home |= {n: held[n]-most for n, most in shares.items() if held[n] > most}
            home |= treasures(held, knowledge)
            if job.haul:
                # A chest gives a stack of each at a time. He goes on until nothing more comes, or his bag is full.
                while home := harvested(mine.held(), shares, knowledge):
                    before = mine.held()
                    await fetch_below(home)
                    if mine.held() == before or disturbed():
                        break
            else:
                await fetch_below(home)
        mine.save()

    def crew():
        """The places in the mine, one for each who may work there at the same time."""
        return [f"mine-{n}" for n in range(1, knowledge.policy["mine"]["crew"]+1)]

    def others_below():
        """Whether somebody else is at work in the mine."""
        return any(claims.taken(place) for place in crew())

    def leave_mine():
        """Give up his place in the mine, and all he had chosen there."""
        for what in [what for what in claims.held if what.startswith("mine-")]:
            claims.free(what)

    def mining_rules(tunnels=None, caves=None):
        """The rules for the mine, with the limits Caesar has set for him."""
        rules = knowledge.policy["mine"]
        return dict(rules, length=tunnels or ranges.far("tunnels"), caves=dict(rules["caves"], deepest=caves or ranges.far("caves")))

    def graded():
        """What Hermione makes of his equipment. A pickaxe may lie in a chest at home."""
        return hermione.tier([*worn, *body.get("worn", ()), *totals(body["inventory"]), *(name for name in at_hand() if name.endswith("_pickaxe"))], knowledge.policy["tiers"])

    async def wider(kind):
        """Ask Caesar to let him go further, when there is nothing left within his limits. Return whether he may."""
        await dressed()
        if (far := ranges.widen(kind, graded())) is None:
            return False
        await say("wider_"+kind, by=planner, far=far)
        return True

    async def roam_further(ground, origin, side, sea):
        """Chart further away from home, if Caesar allows it and there is something to find. Return whether he does."""
        await dressed()
        now = chart.rules["reach"]
        chart.rules["reach"] = ranges.next("explore", graded()) or now
        if chart.rules["reach"] > now and (chart.soonest(ground, body["position"], origin) if sea else
                                           chart.frontier(ground, origin, heading=side) or chart.across(ground, origin, side)) and await wider("explore"):
            return True
        chart.rules["reach"] = now
        return False

    def sought():
        """What the mine still has to offer that nobody else is after."""
        busy = {int(y) for y in claims.others("mine-height-")}
        after = claims.others("mine-goal-")
        rules = mining_rules(ranges.next("tunnels", graded()))  # Caesar lets him dig longer tunnels before a height is given up.
        better, enough = rules["better"], knowledge.policy["initiative"]["enough"]
        equipped = totals(body["inventory"]).get(better) or at_hand().get(better) or makes(better, enough)
        return [goal for goal in rules["wants"] if goal not in after and (equipped or goal not in rules["precious"]) and mine.offers(goal, rules, busy)]

    def lead(goal, have):
        """How Caesar sends somebody to the mine. He only says that we are low on something when we are."""
        if plenty(goal, have, knowledge.policy["mine"]) < 1:
            return "idea_mine"
        return "idea_mine_more" if goal == shortage(have, knowledge.policy["mine"], {goal, *sought()}) else "idea_mine_try"

    async def go_mining(job):
        """One trip to the mine, when there is a place for him."""
        if not any(place in claims.held for place in crew()) and not any(claims.take(place) for place in crew()):
            job.trouble = because("mine_taken")
            await say("claimed", item="mine")
            return None
        if not underground():
            mine.refresh()
        try:
            return await mining_trip(job)
        finally:
            if not underground():
                leave_mine()  # After an interruption down there it stays his.

    async def mining_trip(job):
        """One trip to the mine: down, take the ore in sight, dig a tunnel when there is none, and home. Return what ended it early."""
        rules, top = mining_rules(), shaft()
        if top is None:
            job.finished = True
            return await say("mineless", by=keeper)
        mine.begin(top, rules["tries"])
        mine.wary.clear()
        if job.haul and not mine.ready():
            job.finished = True
            return await say("roomless")
        try:
            if job.haul and not job.fitted:
                # For this he needs nothing but room in his bag.
                job.goal, job.fitted = job.goal or next(iter(rules["wants"])), True
                job.visit, job.why = "leaving", because("emptied")
                site = sites.home(config)
                if not underground() and site and gap(site["position"], body["position"]) > knowledge.policy["home"]["near"]:
                    arrived, ending = await go_home()
                    if not arrived:
                        job.fitted = False
                        return await stopped(ending) if ending else None
            if not job.fitted:
                if underground():
                    job.goal = job.goal or shortage(totals(body["inventory"]), rules)
                elif ending := await outfit(job):
                    return None if ending == "lost" else ending if ending in ("danger", "night", "come") else await stopped(ending)
                job.fitted = True
            if not job.haul:
                claims.take("mine-goal-"+job.goal)  # Again, after an interruption. When somebody has it, he was sent for the same.
            if job.before is None:
                job.before = totals(body["inventory"])
            if job.phase == "down" and not underground() and not job.started:
                arrived, ending = await reach_mine(top)
                if not arrived:
                    if ending:
                        return await stopped(ending)
                    raise blocked("mine_unreached")
                job.started = True
                await say("descending")
            if job.phase == "down" and spent >= knowledge.policy["mine"]["fresh"] and not job.renewed:
                # Getting ready and the way here are one piece of work, and the digging is the next.
                job.renewed = True
                if ending := await attend("own"):
                    return await stopped(ending)
            if job.phase == "down":
                if ending := await dig(job, rules):
                    return await stopped(ending)
                job.phase = "up"
                await say("ascending", why=job.why)
            if job.phase == "up":
                if ending := await climb_out():
                    return await stopped(ending)
                job.phase = "home"
                mine.trips += not job.haul
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            job.trouble = str(exc)
            await say("stuck", why=str(exc))
            return None
        finally:
            mine.save()
        job.finished = True
        crops = knowledge.mechanics["crops"]
        grown = {*crops, *(crop["seed"] for crop in crops.values() if crop.get("seed")), *knowledge.mechanics["foods"]}  # None of it comes out of a mine.
        found = {n: c-job.before.get(n, 0) for n, c in totals(body["inventory"]).items()
                 if c > job.before.get(n, 0) and n in knowledge.mechanics["gather"] | dict.fromkeys([*knowledge.mechanics["found"], *smelted(knowledge).values()]) and n not in knowledge.mechanics["blocks"]["rubble"] and n not in grown}
        if job.haul:
            found = dict(Counter(totals(body["inventory"]))-Counter(job.before))
        job.found = found
        await (say("hauled", items=listed(found)) if found and job.haul else say("mined", items=listed(found)) if found else say("unhauled") if job.haul else say("mined_below", items=listed(job.smelting)) if job.smelting else say("unmined"))
        site = sites.home(config)

        def held():
            return surplus(totals(body["inventory"]), knowledge)

        return await put_away(tuple(site["position"]), held) if site and held() else None

    def mineable(job, item):
        """Whether the mine is where he looks for this first."""
        return bool(knowledge.ore(item)) and shaft() is not None and item in knowledge.policy["mine"]["depths"] and item not in job.barren

    def digs_for(item):
        """Whether he can go and dig for this in the mine, though no recipe plans with it."""
        rules = knowledge.policy["mine"]
        return not own and not striving and item in rules["depths"] and shaft() is not None and any(
            stock.get(rules["better"]) for stock in (totals(body["inventory"]), at_hand()))

    async def dig_for(job, item, quantity):
        """Fetch ore for an order from the mine. May be repeated after an interruption. Return what ended it early and how much he brought home."""
        trip = job.trip = job.trip or Mining(item, quantity)
        ending = await go_mining(trip)
        if ending and not trip.finished:
            return ending, 0
        job.trip = None
        if not trip.finished and underground():
            raise TaskBlocked(trip.trouble or because("mine_left"))
        found = worth(trip.found, knowledge)[item]
        if not found:
            job.barren.add(item)
        return ending, found

    async def dig(job, rules):
        """Work in the mine until something says it is time to go. Sets why. Return what ended it early."""
        said, begun, room, posts, synced, waits = None, spent, rules["room"], knowledge.policy["outpost"], monotonic(), 0

        def leave(why):
            """Go home because of this, over the room when there is one. Return whether he goes at once."""
            job.why = why
            if mine.ready() and "leaving" not in job.done:
                job.visit, job.walks = "leaving", 0
                return False
            return True

        def pop_in(why):
            """Go to the room for this, once until it helps no more. Return whether he does."""
            if not mine.ready() or why in job.done or job.visit:
                return False
            job.visit, job.walks = why, 0
            return True

        depth, caving = rules["depths"].get(job.goal), job.goal == CAVERNS
        if caving and job.spared is None:
            job.spared = mine.spare()
            await say("spelunking")
        while True:
            if ending := disturbed() or (typed or link.waiting) and await attend():
                if ending != "danger":
                    return ending
                name = link.threats[0]["name"] if link.threats else "monster"
                brave = winnable(link.threats, body["health"], totals(body["inventory"]), knowledge.policy["danger"],
                                 knowledge.mechanics["weapons"], knowledge.mechanics["mobs"]) or daring()
                spot = tuple(floor(n) for n in link.threats[0]["position"]) if link.threats else None
                if caving:
                    await look_below()  # There may be more of them further off.
                    if link.threats and not brave or menaced():
                        await say("cave_full", mobs=listed(Counter(m["name"] for m in around or link.threats)), **dict(zip("xyz", spot or (floor(n) for n in (around or [body])[0]["position"]))))
                        await withdraw_from(spot or standing(), rules)
                        if link.threats:
                            job.why = because("monster", item=name.replace('_', ' '))
                            return None
                        continue
                    if link.threats and (link.threats[0]["name"] in knowledge.policy["danger"]["charge"]["foes"]):
                        if daring() and link.threats[0]["distance"] <= knowledge.policy["mine"]["caves"]["charge"]:
                            await rush()
                            await look_below()
                        if link.threats:
                            await say("cave_full", mobs=listed(Counter(m["name"] for m in around or link.threats)), **dict(zip("xyz", spot)))
                            await withdraw_from(spot, rules)
                        if link.threats:
                            job.why = because("monster", item=name.replace('_', ' '))
                            return None
                        continue
                    if link.threats:
                        await fall_back()
                await retreat()
                if (brave or caving) and not link.threats and job.fights < rules["fights"]:
                    job.fights += 1
                    if not brave and spot:
                        mine.wary.add(spot)  # It is still there. He looks around somewhere else.
                    continue  # He won, or it went away.
                job.why = because("monster", item=name.replace('_', ' '))
                return None
            if spent - begun >= rules["actions"]+overtime or spent >= stamina():
                job.why = because("trip_over")
                return None
            begin_work()
            if time_up() and job.visit != "leaving":
                if leave(because("time_up")):
                    return None
                continue
            # Both limits count: the one for the mine, and the one for the whole order with all he did at home before.
            left = min(rules["actions"]+overtime-(spent-begun), stamina()-spent)
            if left <= 4*posts["errand"] and mine.ready() and job.visit != "leaving" and "leaving" not in job.done:
                away = mine.way(standing(), mine.room.lots()["post"]) or ()
                if left <= posts["errand"]+len(away)//knowledge.policy["mine"]["paces"] and not leave(because("trip_over")):
                    continue
            if food.hungry(body, diet) and not await eat() and body["hunger"] <= 8:
                job.why = because("hungry")
                return None
            if body.get("poisoned"):
                # Every step stops when he gets hurt. It passes in a few seconds, and then he knows how badly it went.
                await asyncio.sleep(1)
                await execute(None, "survey", None)
                continue
            if caving and body["health"] < rules["caves"]["health"] and job.rested < rules["caves"]["rest"]:
                # He goes on only when he is well again, and waits for that where it is narrow.
                if not job.rested:
                    await fall_back()
                    await say("healing")
                job.rested += 1
                if body["hunger"] < 18:
                    await eat()
                await asyncio.sleep(1)
                await execute(None, "survey", None)
                continue
            if body["health"] < (rules["caves"]["health"] if caving else rules["health"]):
                job.why = because("hurt")
                return None
            job.rested = 0
            if monotonic()-synced >= knowledge.policy["mine"]["sync"]:
                mine.save()
                synced = monotonic()
            view, here = await look_below(), standing()
            if here not in mine.places:
                # A blow may have caught him in the air or on the edge of a step. He lands, or gets back on it, and looks again.
                x, y, z = body["position"]
                edge = mine.beside((x-.5, y, z-.5), .8)
                way = mine.way(edge, mine.beside(mine.entrance, 6)) if edge else None
                if way and len(way) > 1:
                    await execute(None, "tread", dict(path=[list(p) for p in way[:2]], danger=True))
                else:
                    await asyncio.sleep(.3)
                view, here = await look_below(), standing()
            if here not in mine.places:
                raise blocked("mine_unknown")
            if caving and menaced():
                # He looks before he goes in, and does not wait until they have seen him.
                await say("cave_full", mobs=listed(Counter(m["name"] for m in around)), **dict(zip("xyz", (floor(n) for n in around[0]["position"]))))
                await withdraw_from(tuple(floor(n) for n in around[0]["position"]), rules)
                if link.threats:
                    job.why = because("monsters")
                    return None
                job.fights += 1
                if job.fights >= rules["fights"]:
                    job.why = because("many_monsters")
                    return None
                continue
            stock = totals(body["inventory"])
            if job.quota and worth(stock, knowledge)[job.goal]-worth(job.before, knowledge)[job.goal] >= job.quota:
                job.why = because("got_it")
                return None
            if view["room"] < 2:
                # Rubble makes room for something better.
                waste = excess(stock, knowledge)
                extra = max(waste, key=waste.get, default=None)
                if extra and (await execute(None, "shed", dict(items={extra: min(waste[extra], 128)})))[0]:
                    continue
                if not job.visit and not pop_in("full") and leave(because("bag_full")):
                    return None
            if job.visit == "leaving" and job.why == because("explored") and (mine.frontier(here, rules) or mine.breach(here, rules)):
                job.visit = None  # On the way out he learned that there is more, such as behind a spawner that is lit by now.
                await say("onward")
            if job.visit:
                post, reason = mine.room.lots()["post"], job.visit
                path = mine.way(here, post) if job.walks < 20 else None
                job.walks += 1
                if path and waits*knowledge.policy["mine"]["wait"] < 60 and claims.taken("mine-room"):
                    # Somebody else is in there. He comes close and waits a little.
                    if len(path) > knowledge.policy["mine"]["door"]+1:
                        await tread(path[:-knowledge.policy["mine"]["door"]][:knowledge.policy["mine"]["stretch"]])
                    else:
                        waits, job.walks = waits+1, job.walks-1
                        await asyncio.sleep(knowledge.policy["mine"]["wait"])  # The next look tells him of danger and calls.
                    continue
                if path and len(path) > 1:
                    await tread(path[:knowledge.policy["mine"]["stretch"]])
                    continue
                job.visit = None
                if path and claims.take("mine-room"):
                    try:
                        mine.save()
                        await serve(job, reason == "leaving")
                    finally:
                        claims.free("mine-room")
                waits = 0
                have = totals(body["inventory"])
                if (not path or reason in ("arriving", "leaving") or reason == "torches" and not have.get("torch")
                        or reason == "pickaxe" and not have.get(rules["pickaxe"]) or reason == "full"):
                    job.done.add(reason)
                if reason == "leaving":
                    return None
                continue
            uses = sum(t["remaining"] for t in view["tools"] if not t.get("fine"))
            if uses < 3*rules["last_uses"]:
                if steps_below(rules["pickaxe"], 1) and pop_in("pickaxe"):
                    continue
                if uses <= rules["last_uses"]:
                    if leave(because("worn_out")):
                        return None
                    continue
            if stock.get("torch", 0) < 2 and steps_below("torch", 4) and pop_in("torches"):
                continue
            # Where a tunnel is about to begin, a torch would hang on the rock that goes next. It gets one after the first blocks.
            begins = any(not t["why"] and not t["length"] and t["start"] == here for t in mine.tunnels)
            # The same goes for a room he is still digging.
            begins |= bool(job.build and mine.room and not mine.room.dug and here in (mine.room.start, *mine.room.lots()["dig"]))
            if not begins and view["light"] <= (rules["caves"]["light"] if caving and mine.wide(here) else rules["light"]):
                if stock.get("torch"):
                    passed, events = await execute(None, "torch", None)
                    if passed and events[-1]["result"]["placed"]:
                        continue  # Look again, so that he knows where it hangs.
                elif leave(because("torchless")):
                    return None
                else:
                    continue
            if body["health"] >= rules["caves"]["health"] and not link.threats and not around and (found := mine.reopen(here, rules)):
                place, path = found
                if len(path) > 1:
                    await tread(path[:knowledge.policy["mine"]["stretch"]])
                    continue
                passed, events = await execute(None, "delve", dict(cells=[list(place)], breach=True))
                mine.fresh.add((here, place))  # One try on each trip.
                if passed and events[-1]["result"]["delved"]["steps"]:
                    mine.places.add(place)
                    mine.reopen(here, rules)
                continue
            filler = bool(fillers(stock, knowledge))
            if close := mine.beside_ores(here, filler):
                low = [at for at in close if mine.floors(at)]
                close = [at for at in close if at not in low]
                if not close:
                    # Ore in the floor comes last and one at a time. The next look says whether the floor is whole again.
                    close = low[:1]
                    x, y, z = close[0]
                    mine.places.discard((x, y+1, z))
                passed, events = await execute(None, "delve", dict(ores=[list(p) for p in close[:8]], breach=caving))
                taken = {tuple(p) for p in events[-1]["result"]["delved"]["taken"]} if passed else set()
                why = events[-1]["result"]["delved"].get("why") if passed else "refused"
                for at in close[:8]:
                    if at in taken:
                        mine.ores.pop(at, None)
                    elif why != "stopped":
                        mine.miss(at, here, why or "refused")
                continue
            found = mine.ore(here, rules, filler, job.goal, job.spared or (), claims.others("mine-ore-"))
            target = "mine-ore-"+vein(found[0]) if found else None
            for what in [what for what in claims.held if what.startswith("mine-ore-") and what != target]:
                claims.free(what)
            if target and not claims.take(target):
                continue  # The other one was quicker.
            if caving and found and len(found[3]) > rules["aside"] and (near := mine.frontier(here, rules) or mine.breach(here, rules)) and len(near[1]) < len(found[3]):
                found = None  # What is close by comes first.
            if found:
                at, stand, cells, path = found
                if len(path) > knowledge.policy["mine"]["sight"] and said != at:
                    said = at
                    await say("leftover", by=keeper, item=spoken(mine.ores[at]), **dict(zip("xyz", at)))
                if len(path) > 1:
                    await tread(careful(path) if caving else path[:knowledge.policy["mine"]["stretch"]])
                    continue
                passed, events = await execute(None, "delve", dict(cells=[list(c) for c in cells[:4]], breach=caving))
                steps = events[-1]["result"]["delved"]["steps"] if passed else 0
                mine.places |= set(cells[:steps])
                if steps < len(cells[:4]) and not (passed and events[-1]["result"]["delved"].get("why") == "stopped"):
                    mine.refuse(at, "no way there")
                continue
            if caving:
                if found := mine.frontier(here, rules):
                    await tread(careful(found[1]))
                    continue
                if found := mine.breach(here, rules):
                    tunnel, path = found
                    if len(path) > 1:
                        await tread(path[:knowledge.policy["mine"]["stretch"]])
                        continue
                    await say("breach", direction=tunnel["direction"], y=tunnel["start"][1])
                    cells = mine.cells(dict(tunnel, limit=tunnel["length"]+knowledge.policy["mine"]["caves"]["breach"]), rules, knowledge.policy["mine"]["caves"]["breach"])
                    passed, events = await execute(None, "delve", dict(cells=[list(c) for c in cells], breach=True))
                    done = events[-1]["result"].get("delved") or dict(steps=0, why="refused") if passed else dict(steps=0, why="refused")
                    tunnel["length"] += done["steps"]
                    mine.places |= set(cells[:done["steps"]])
                    if done.get("why") not in ("stopped", "worn"):
                        tunnel["why"] = done.get("why") or "opened"
                    continue
                await dressed()
                if (far := ranges.next("caves", graded())) and (mine.frontier(here, mining_rules(caves=far)) or mine.breach(here, mining_rules(caves=far))) and await wider("caves"):
                    rules = mining_rules()
                    continue
                if leave(because("explored")):
                    return None
                continue
            if not mine.toured:
                # First he follows the way down to its end, and lights it.
                spine = mine.spine()
                path = mine.way(here, spine[-1]) if spine else None
                if path and len(path) > 1:
                    await tread(path[:13])
                    continue
                if path is None:
                    job.why = because("way_blocked")
                    return None
                mine.toured = True
            if job.build:
                if not claims.take("mine-room"):
                    job.build = False  # Somebody else is at it.
                    continue
                mine.save()
                worked = await build(job, rules)
                if not job.build:
                    claims.free("mine-room")
                if worked:
                    continue
            # The room can wait until he comes by, or until he leaves.
            if mine.ready() and "arriving" not in job.done and len(mine.way(here, mine.room.lots()["post"]) or range(99)) <= posts["nearby"] and pop_in("arriving"):
                continue
            if not overtime and job.dug >= (room["trip"] if mine.ready() else rules["trip"]):  # Otherwise his time decides.
                if leave(because("trip_over")):
                    return None
                continue
            mine.save()
            synced = monotonic()
            if job.goal in rules["precious"] and not claims.taken("mine-stairs") and (stairs := mine.deepen(depth, rules)) and claims.take("mine-stairs"):
                head = mine.head(stairs, 1)
                path = mine.way(here, head)
                if path is None:
                    stairs["why"] = "I can't get there"
                    continue
                if job.told != "stairs":
                    job.told = "stairs"
                    await say("stairs", y=head[1])
                if here != head:
                    await tread(path[:knowledge.policy["mine"]["stretch"]])
                    continue
                cells = mine.cells(stairs, stairs, 6, 1)
                passed, events = await execute(None, "delve", dict(cells=[list(c) for c in cells]))
                done = events[-1]["result"].get("delved") or dict(steps=0, why="refused") if passed else dict(steps=0, why="refused")
                stairs["length"] += done["steps"]
                job.dug += done["steps"]
                mine.places |= set(cells[:done["steps"]])
                if (why := done.get("why")) and why not in ("stopped", "worn"):
                    stairs["why"] = why
                    await say("stairs_end", direction=stairs["direction"], y=mine.head(stairs, 1)[1], why=requests["ends"].get(why, why))
                elif stairs["length"] >= stairs["limit"]:
                    stairs["why"] = ENOUGH
                continue
            tunnel = mine.tunnel(depth, rules, rules["reach"], {int(y) for y in claims.others("mine-height-")})
            if tunnel and (level := f"mine-height-{tunnel['start'][1]}") not in claims.held:
                # One of them digs at a height, so that they do not meet in the rock.
                for what in [what for what in claims.held if what.startswith("mine-height-")]:
                    claims.free(what)
                if not claims.take(level):
                    continue
                mine.save()  # So that the others see at once where he digs.
                continue
            if tunnel is None:
                await dressed()
                if (far := ranges.next("tunnels", graded())) and mine.openings(depth, mining_rules(tunnels=far), rules["reach"], {int(y) for y in claims.others("mine-height-")}) and await wider("tunnels"):
                    rules = mining_rules()
                    continue
                if leave(because("dug_out")):
                    return None
                continue
            head = mine.head(tunnel)
            path = mine.way(here, head, mine.caves()) or mine.way(here, head)  # Out of a cave he takes any way.
            if path is None:
                tunnel["why"] = "I can't get there"
                continue
            if tunnel["length"] < mine.limit(tunnel, rules):
                if job.told != (tunnel["start"], tunnel["direction"]):
                    job.told = tunnel["start"], tunnel["direction"]
                    await say("tunnel", by=guides[tunnel["direction"]], direction=tunnel["direction"], y=tunnel["start"][1])
            if here != head:
                await tread(path[:knowledge.policy["mine"]["stretch"]])
                continue
            cells = mine.cells(tunnel, rules, 8)
            if not cells:
                tunnel["why"] = ENOUGH
                continue
            passed, events = await execute(None, "delve", dict(cells=[list(c) for c in cells]))
            done = events[-1]["result"].get("delved") or dict(steps=0, why="refused") if passed else dict(steps=0, why="refused")
            tunnel["length"] += done["steps"]
            job.dug += done["steps"]
            mine.places |= set(cells[:done["steps"]])
            if (why := done.get("why")) and why not in ("stopped", "worn"):
                tunnel["why"] = why
                if tunnel["length"]:
                    await say("tunnel_end", direction=tunnel["direction"], y=tunnel["start"][1], why=requests["ends"].get(why, why))

    async def measured(near):
        """The closet, once somebody has seen it: its floor, the height for his feet and its door. None where there is none."""
        if (sign := next((at for at, _ in satellites("closet")), None)) is None or min(gap(near, sign), gap(body["position"], sign)) > knowledge.policy["closet"]["roomy"]:
            return None
        if room.get("sign") != sign and gap(body["position"], sign) <= knowledge.policy["closet"]["roomy"]:
            _, events = await execute(None, "survey", dict(closet=list(sign)))
            if seen := events[-1]["result"].get("closet"):
                room.clear()
                room.update(sign=sign, floor={tuple(p) for p in seen["floor"]}, y=seen["y"], door=tuple(seen["door"]))
        return room if room.get("sign") == sign else None

    def in_closet(place):
        """Whether a place is in the closet."""
        return (floor(place[0]), floor(place[2])) in room["floor"] and room["y"]-1 <= place[1] <= room["y"]+3

    async def cross(goal, food=False):
        """Go through the door of the closet when he is on the wrong side of it. With `food` also when very hungry. Return None when the way is free, otherwise what ended it, or ""."""
        if sites.home(config) is None or underground():
            return None
        if not await measured(goal):
            # Since he signed in he has not been near it. A chest of the closet or the place before it is no use to him without the door.
            sign = next((at for at, _ in satellites("closet")), None)
            if not sign or (floor(goal[0]), floor(goal[2])) not in {(p[0], p[2]) for entry in sites.kept(config, "closet") for p in entry["blocks"]+entry["stands"]}:
                return None
            _, state, ending = await walk((sign[0], sign[1]-1, sign[2]), near=3, food=food)
            if state != State.SUCCEEDED or not await measured(goal):
                return ending or disturbed() or ""
        if in_closet(goal) == in_closet(body["position"]):
            return None
        (x, z), y = room["door"], room["y"]
        inner = next((x+dx, z+dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x+dx, z+dz) in room["floor"])
        outer = 2*x-inner[0], 2*z-inner[1]
        stand = inner if in_closet(body["position"]) else outer
        order, state, ending = await walk((stand[0], y, stand[1]), near=.4, food=food)
        if state != State.SUCCEEDED:
            return ending or disturbed() or ""
        passed, _ = await execute(None, "pass", dict(door=[x, y, z]) | (dict(forFood=True) if food else {}))
        if not passed:
            return disturbed() or ""
        await execute(None, "survey", None)  # Now he knows on which side he stands.
        return None

    async def go(goal, **options):
        """Walk to a fixed place, through the door of the closet if need be. Return whether he arrived and what ended the walk early."""
        if (ending := await cross(goal, options.get("food", False))) is not None:
            return False, ending or None
        order, state, ending = await walk(goal, **options)
        arrived = state == State.SUCCEEDED
        return arrived, None if arrived else ending or disturbed()

    async def go_back(place):
        """Walk to a place he has been before. From far away he follows his own trail."""
        rules = knowledge.policy["home"]
        while gap(place, body["position"]) > knowledge.policy["travel"]["direct"]:
            crumb = homeward(crumbs, body["position"], place, knowledge.policy["travel"]["hop"])
            if crumb is None:
                break
            arrived, ending = await go(crumb, near=6, within=knowledge.policy["travel"]["hop"]+16)
            if ending:
                return False, ending
            crumbs.remove(crumb)  # Reached or not, it has served.
        if gap(place, body["position"]) > knowledge.policy["travel"]["hop"]:
            # The trail of this session does not lead there. The chart may.
            chart.shut.clear()
            _, ground = await look_far()
            if (cell := chart.land(place)) in ground:
                with contextlib.suppress(Weary, TaskBlocked):
                    _, ending = await travel(cell, ground, tries=5)
                    if ending:
                        return False, ending
        return await go(place, within=rules["range"], legs=rules["legs"])

    async def explore(what, label, showing, names):
        """Search the triangles the explorers propose around home until `showing` says it is in sight. Return what ended it early.
        A later call goes on where this one stopped."""
        rules, site = knowledge.policy["expedition"], sites.home(config)
        origin = tuple(site["position"]) if site else tuple(floor(n) for n in body["position"])
        origin, tried = explorers.begin(what, origin, bool(site)), visits.setdefault(what, set())
        roaming = any(knowledge.gather.get(n, {}).get("rule") == "hunt" for n in names)
        hidden = not set(names).isdisjoint(knowledge.mechanics["sights"])

        def explored(cell):
            """Animals move about, and ores only show from close by."""
            return atlas.explored(cell, rules["fresh_minutes"] if roaming else None, hidden)

        reach = knowledge.policy["home"]["range"]
        visited = []
        for _ in range(rules["remembered"]):
            # Someone has seen it there before. From one place he sees everything close to it.
            place = next((p for p in atlas.find(set(names), body["position"], reach) if p not in tried
                          and all(gap(p, v) > 12 for v in visited)), None)
            if place is None or spent >= rules["actions"]:
                break
            tried.add(place)
            order, walked, ending = await walk((place[0], None, place[2]), near=5, within=reach+16, legs=90,
                                               until=lambda: what in searched and searched[what]())
            if ending == "sighted":
                return None
            if ending := ending or walked != State.SUCCEEDED and disturbed():
                return ending
            if walked == State.SUCCEEDED:
                visited.append(place)
                if await showing():
                    return None
                atlas.forget(place, names)
        if gap(origin, body["position"]) < 16:
            crumbs.clear()
        crumbs.append(tuple(floor(n) for n in body["position"]))
        while trip := explorers.next(what, body["position"], explored):
            direction, (size, _, turn), points, hop = trip
            misses = 0
            if hop == 0:
                await say("searching", by=guides[direction], item=label, size=size, direction=direction, turn=turn)
            while hop < len(points) and misses < rules["misses"]:
                if spent >= rules["actions"]:
                    raise Weary(label)
                x, z = points[hop]
                far = hypot(x-body["position"][0], z-body["position"][2])
                order, walked, ending = await walk((x, None, z), near=rules["near"], within=max(64, ceil(far)+16),
                                                   until=lambda: what in searched and searched[what]())
                if ending == "sighted":
                    return None
                if ending := ending or walked != State.SUCCEEDED and disturbed():
                    return ending
                if order.reason in ("dark", "hurt"):
                    raise TaskBlocked(reason(order))
                hop += 1
                explorers.reached(what, direction, hop)
                if walked == State.SUCCEEDED:
                    misses = 0
                    crumbs.append(tuple(floor(n) for n in body["position"]))
                    if await showing():
                        return None
                else:
                    misses += 1
            broken = hop < len(points) or misses
            explorers.finished(what, direction)
            shunned.clear()  # From another side they may be within reach.
            if broken:
                arrived, ending = await go_back(origin)
                if ending:
                    return ending
                if not arrived:
                    raise blocked("start_lost")
        explorers.restart(what)
        raise Nowhere(label, rules["step"]*rules["rings"])

    async def arm(goal=None, quantity=1):
        """Make a better weapon first when that takes nothing he has to gather or needs for the goal."""
        def missing(stock):
            return sum(decide(goal, quantity, stock, {}, {}, advisor).missing.values())

        carried = totals(body["inventory"])
        name = better_weapon(carried, lambda left: goal is None or missing(left) <= missing(carried), knowledge)
        if not name or name in unforged or goal and name in knowledge.members(goal):
            return
        unforged.add(name)  # One attempt for each order.
        await say("arming", item=spoken(name))
        with contextlib.suppress(TaskBlocked):
            await part(name, 1)

    async def fetch_down(target, animal):
        """Stand under an animal in a tree and cut the leaves it stands on. Return whether it worked and what ended it early."""
        x, _, z = (floor(n) for n in animal["position"])
        if target not in treed:
            treed.add(target)
            await say("treed", animal=knowledge.gather[animal["item"]]["animal"])
        arrived, ending = await go((x, None, z), near=2.5)
        if not arrived:
            return False, ending
        passed, events = await execute(None, "shake", dict(target=target, item=animal["item"]))
        result = events[-1]["result"]
        if passed and not result["reached"]:
            # It may have landed behind other leaves, so he looks there next.
            landed[target] = dict(animal, position=result["at"], perched=False)
        return passed and result["reached"], None

    async def hunt(names, enough):
        """Win items from animals. Return what ended it early, or None. Searches when no animal is known."""
        rules = knowledge.policy["hunt"]
        misses, lowered = Counter(), set()
        label = names[0].split("_")[-1] if len(names) > 1 else spoken(names[0])

        def known():
            return {i: a for i, a in animals.items() if a["item"] in names}

        def missed(animal):
            misses[animal] += 1
            if misses[animal] >= rules["misses"]:
                shunned.add(animal)
                animals.pop(animal, None)

        async def showing():
            return bool(known())

        searched["$hunt"] = lambda: bool(known())
        await execute(None, "survey", None)
        for _ in range(rules["rounds"]):
            if enough():
                return None
            if spent >= stamina():
                raise Weary(label)
            if ending := disturbed() or (typed or link.waiting) and await attend():
                return ending
            here, near = body["position"], known()
            if not near:
                if ending := await explore("$hunt", label, showing, names):
                    return ending
                await say("sighted", animal=knowledge.gather[names[0]]["animal"])
                if len(names) > 1 and enough.replan:
                    return None
                continue
            target = min(near, key=lambda i: gap(near[i]["position"], here))
            animal = near[target]
            at = animal["position"]
            if gap(at, here) <= 2.8 or target in lowered:
                lowered.discard(target)
                passed, events = await execute(None, "strike", dict(
                    target=target, item=near[target]["item"], weapon=weapon(totals(body["inventory"]), knowledge.mechanics["weapons"])))
                if not passed:
                    missed(target)
                elif events[-1]["result"]["struck"]["killed"]:
                    animals.pop(target, None)
                    for drop in events[-1]["result"]["struck"]["drops"]:
                        if drop["name"] in names:
                            _, ending = await go(tuple(floor(n) for n in drop["position"]), near=.9)
                            if ending:
                                return ending
            else:
                # He may have seen it from far away, or followed another one since.
                arrived, ending = await go(tuple(floor(n) for n in at), near=1.3, within=max(48, ceil(gap(at, here))+16), legs=90)
                if not arrived and not ending and animal.get("perched"):
                    arrived, ending = await fetch_down(target, animal)
                    if arrived:
                        lowered.add(target)
                if ending:
                    return ending
                if not arrived:
                    missed(target)
            await execute(None, "survey", None)
            for seen in [t for t in landed if t not in shunned]:
                animals.setdefault(seen, landed[seen])
            landed.clear()
        raise blocked("uncaught", item=label)

    async def go_to_chest(chest, **options):
        """Walk to a chest. One that stands on up to four others is still in reach from the ground beside them."""
        x, y, z = chest
        for lower in range(4):
            arrived, ending = await go((x, y-lower, z), **options)
            if arrived or ending or y-lower <= floor(body["position"][1]):
                break
        return arrived, ending

    async def stow(home, held):
        """Put what `held` names into the chests at home, he being there. Return what ended it early."""
        tried, shut, added = set(), False, False
        while held():  # Ends because every chest is tried once and at most one is added.
            # What has a chest of its own goes there while that has room. Nothing else goes in.
            chests, radius, own, packed = boxes(), knowledge.policy["home"]["radius"], allotted(), hermione.full(stored())
            # Signs that name it go first, then the keeper's plan, then signs for whole kinds, and the one for the fewest things among these.
            fitting = [c for c in chests if own.get(c, set()) & held().keys() and c not in tried | packed]
            least = min((hermione.rank(own[c]) for c in fitting), default=None)
            chest = food.nearest([c for c in fitting if hermione.rank(own[c]) == least], body["position"], knowledge.policy["home"]["range"])
            item = own.get(chest)
            # Then the one for unsorted things, and then others with room. A full one may still take a little of what it holds already.
            chests, loose = [c for c in chests if c not in own], signed("unsorted")
            chest = chest or food.nearest([c for c in chests if c in loose], body["position"], knowledge.policy["home"]["range"], tried | packed) or food.nearest(chests, home, radius, tried | packed) or food.nearest(chests, home, radius, tried)
            if chest is None:
                # All chests are full, or there is none.
                if shut or added or not (added := await add_chest(home, held())):
                    break
                continue
            tried.add(chest)
            arrived, ending = await go_to_chest(chest)
            if ending:
                return ending
            shut = shut or not arrived and not item
            while arrived and (left := {name: n for name, n in held().items() if item is None or name in item}):
                # One visit to the chest moves at most a stack.
                passed, _ = await execute(None, "store", dict(position=list(chest), items=batches(left, 9*64)[0]))
                if not passed or held().items() >= left.items():
                    break
            if arrived:  # The other half of a double chest holds the same things.
                tried.update(*(blocks for blocks in stored() if chest in blocks))
        return None

    async def return_materials(home, goal, quantity):
        """Put materials he still carries into a chest at home, so that they are counted with the rest."""
        if not (cargo := returnable(goal, quantity, totals(body["inventory"]), advisor)):
            return None
        with contextlib.suppress(KeyError, ValueError):
            if not decide(goal, quantity, totals(body["inventory"]), {}, {}, advisor, {"crafting_table", "furnace"}).missing:
                return None  # He has it all on him.

        def held():
            return {n: count for n, count in totals(body["inventory"]).items() if n in cargo}

        await say("return", by=planner, items=listed(cargo))
        arrived, ending = await go_home()
        if not arrived:
            return ending or "lost"
        await execute(None, "survey", None)
        if ending := await stow(home, held):
            return ending
        # Without room he keeps the rest, which is counted as carried.
        if stored := dict(Counter(cargo)-Counter(held())):
            await say("returned", items=listed(stored))
        return None

    async def check_chests(minutes, goal="", quantity=1):
        """Open the chests at home that nobody has looked into lately. Return what ended it early."""
        goal = knowledge.policy["campaign"]["return_for"] if goal == "" else goal
        site, rules = sites.home(config), knowledge.policy["home"]
        if site is None or gap(site["position"], body["position"]) > rules["range"] or underground() and dark():
            return None
        home = tuple(site["position"])

        def unread():
            own = allotted()
            near = [c for c in boxes() if gap(c, home) <= rules["radius"] or c in own or c in signed("unsorted")]
            return [c for c in hermione.stale(near, ledger(), minutes) if c not in visited]

        if goal and (ending := await return_materials(home, goal, quantity)):
            return ending
        visited, told = set(), False  # Each chest is opened once per check, whatever comes of it.
        # The first visit may be needed to notice a chest at all.
        while (chests := unread()) or not told and not any(gap(c, home) <= rules["radius"] for c in boxes()):
            if not told:
                told = True
                await say("counting", by=keeper)
                arrived, ending = await go_home()
                if not arrived:
                    return ending or "lost"
                await execute(None, "survey", None)
                continue
            chest = min(chests, key=lambda c: gap(c, body["position"]))
            arrived, ending = await go_to_chest(chest)
            if ending:
                return ending
            visited.add(chest)
            if arrived:
                passed, events = await execute(None, "look", dict(position=list(chest)))
                if passed:
                    visited.update(tuple(p) for p in events[-1]["result"]["contents"]["blocks"])
            if not unread():
                await execute(None, "survey", None)  # From here he may see some that he did not know.
        return None

    def closet_spots():
        """The places of the chests in the closet, once all of them stand and have their signs. Before that none."""
        named = {tuple(p) for sign in sites.kept(config, "signs") if sign["kind"] in ("item", "unsorted") for p in sign["blocks"]}
        # One that is added later counts from its sign on.
        entries = [places for entry in sites.kept(config, "closet") if (places := {tuple(p) for p in entry["blocks"]}) & named or not entry.get("extra")]
        return set().union(*entries) if entries and all(entry & named for entry in entries) else set()

    def outside():
        """The chests at home that the closet takes the place of: what they hold, by their places. Private ones and those with a sign nobody understands stay."""
        spots, home = closet_spots(), sites.home(config)
        if not spots or not home:
            return {}
        leave = {*signed("private"), *puzzling, *(mine.room.spots("chest") if mine.room else ())}
        return {blocks: entry for blocks, entry in stored().items() if blocks.isdisjoint(spots | leave) and all(gap(p, home["position"]) <= knowledge.policy["home"]["radius"] for p in blocks)}

    def signed(*kinds):
        """The chests with a sign of one of these kinds, by place. Private ones count anywhere, the others within reach of home."""
        home, rules = sites.home(config), knowledge.policy["home"]
        spots = closet_spots() if {*kinds} - {"private"} else set()  # Once the closet is ready, the signs around home count no more.
        return {tuple(p): kept_for(sign.get("of", ())) for sign in sites.kept(config, "signs") if sign["kind"] in kinds for p in sign["blocks"]
                if sign["kind"] == "private" or home and gap(p, home["position"]) <= rules["range"]
                and (not spots or tuple(p) in spots or gap(p, home["position"]) > rules["radius"])}

    def kept_for(words, planned=False):
        """The items that go into a chest kept for these, by a sign or as `planned` by the keeper."""
        key = tuple(words), planned
        if key not in belong:
            groups = knowledge.policy["signs"]["groups"]
            belong[key] = kept = hermione.Kept(hermione.members(key[0], groups, knowledge.mechanics))
            kept.tier = 1 if planned else 2 if hermione.broad(key[0], groups) else 0
        return belong[key]

    def allotted():
        """The chests that are kept for something: the items that go in, by the place of the chest. What the owner wrote on a sign goes before his own plan."""
        other = signed("private", "unsorted")
        return {at: item for at, item in ({tuple(entry["position"]): kept_for([entry["item"]], True) for entry in sites.kept(config, "stores")} | signed("item")).items()
                if at not in other}

    def smelter():
        """The chests of a furnace that runs by itself: by what its sign says the nearest place of each, or {} when one of the three is missing."""
        if not (home := sites.home(config)):
            return {}
        found = {}
        for sign in sites.kept(config, "signs"):
            for p in sign["blocks"] if sign["kind"] in SMELTER else ():
                if gap(p, home["position"]) <= knowledge.policy["home"]["near"]:
                    found.setdefault(sign["kind"], []).append(tuple(p))
        return {kind: min(found[kind], key=lambda p: gap(p, home["position"])) for kind in SMELTER} if len(found) == len(SMELTER) else {}

    def untouched():
        """The chests nothing is put away in or tidied out of: private ones, and those that feed a furnace."""
        return {*signed("private"), *(tuple(p) for sign in sites.kept(config, "signs") if sign["kind"] in SMELTER for p in sign["blocks"])}

    def boxes():
        """The chests we know and may open. One with a sign for us counts also where only the sign was noticed."""
        private, ours = untouched(), signed("item", "unsorted")
        return [at for at in dict.fromkeys([*nearby_memory(config, known_containers), *ours]) if at not in private]

    def ledger():
        """What the chests held when last opened. Those nobody tidies are left out."""
        private = untouched()
        return {blocks: entry for blocks, entry in (nearby_memory(config, hermione.ledger) or {}).items() if blocks.isdisjoint(private)}

    def stored():
        """Containers at home and what they held when last opened. Those kept for one thing count wherever they stand."""
        site = sites.home(config)
        return hermione.near(ledger(), tuple(site["position"]),
                             knowledge.policy["home"]["radius"], {**allotted(), **signed("unsorted")}) if site else {}

    def at_hand():
        """What the chests at home hold. Blocks count as what he gets out of them."""
        return hermione.stock(hermione.loosened(stored(), knowledge.mechanics["packs"]))

    def bases():
        """Home and the outposts. What is short is counted over all of them, what he can use at home is not."""
        site = sites.home(config)
        return [*([Home(site["position"], hermione.loosened(ledger(), knowledge.mechanics["packs"]), knowledge.policy["home"]["radius"], {**allotted(), **signed("unsorted")})] if site else []),
                *([mine.room] if mine.room else [])]

    def wealth():
        """All we have, wherever it lies, also what is in the furnaces. Ingots count like ore."""
        return worth(owned(bases(), totals(body["inventory"])) + inside(sites.kept(config, "furnaces") + sites.kept(config, "smelter")), knowledge)

    async def take_stock():
        ending = await check_chests(0)
        if ending:
            return None if ending == "lost" else await stopped(ending)
        here = Counter(totals(body["inventory"])) + Counter(hermione.stock(stored()))
        away = [base for base in bases()[1:] if base.held()]
        if not here and not away:
            return await say("bare", by=keeper)
        for base, held in ((None, here), *((base, base.held()) for base in away)):
            if held:
                items = listed(dict(held.most_common(6))) + (" and more" if len(held) > 6 else "")
                await (say("owned_there", by=keeper, base=base.name, items=items) if base else say("owned", by=keeper, items=items))

    async def withdraw(items, uses=None, strewn=False, only=None):
        """Take items out of the chests at home, out of blocks when there are too few loose ones. Return what ended it early.
        `uses` tells for how many blocks a tool is needed. With `strewn` the chests that are kept for one thing are left alone.
        With `only` he takes them out of that chest and no other."""
        loose, packs = hermione.stock(stored()), {} if strewn else knowledge.mechanics["packs"]
        opened = {name: min(ceil((n-loose.get(name, 0))/hermione.PACK), loose.get(packs[name], 0))
                  for name, n in items.items() if name in packs and n > loose.get(name, 0)}
        if opened := {name: n for name, n in opened.items() if n > 0}:
            blocks = {packs[name]: n for name, n in opened.items()}
            # Of these only what lies there loose. To ask for more would open blocks for ever.
            if ending := await withdraw({name: min(n, loose.get(name, 0)) if name in opened else n for name, n in items.items() if name not in opened or loose.get(name)} | blocks, uses):
                return ending
            for name in opened:
                if n := min(totals(body["inventory"]).get(packs[name], 0), blocks[packs[name]]):
                    await craft_many(packs[name], 1, name, hermione.PACK, n)
            return None
        left, uses = Counter(items), dict(uses or {})
        own, got = allotted(), {}
        # Out of the mixed chests first, which need the room most.
        for blocks, entry in sorted(stored().items(), key=lambda known: not known[0].isdisjoint(own)):
            if strewn and not blocks.isdisjoint(own):
                break
            if only and blocks != only:
                continue
            wanted = {name: min(n, entry["items"].get(name, 0)) for name, n in left.items() if entry["items"].get(name) and uses.get(name, 1) > 0}
            if not (wanted := {name: n for name, n in wanted.items() if n}):
                continue
            if strewn:  # One visit to a chest moves no more than this. He comes back for the rest.
                wanted = hermione.cut(wanted, 27, knowledge.mechanics)
            chest = min(blocks, key=lambda p: gap(p, body["position"]))
            arrived, ending = await go_to_chest(chest)
            if ending:
                return ending
            limits = {name: n for name, n in uses.items() if name in wanted}
            plan = dict(position=list(chest), items=wanted) | (dict(uses=limits) if limits else {})
            passed, events = await execute(None, "withdraw", plan) if arrived else (False, None)
            if not passed and arrived and events[-1]["result"].get("failure") in ("chest-changed", "chest-private"):
                continue  # Somebody took that chest away, or it is not for us any more. The planner goes on with what is left.
            if not passed and strewn and got:
                break  # Half stacks fill his bag sooner than counted. He puts away what he has and comes back.
            if not passed:
                raise blocked("chest_unreached")
            for name, n in events[-1]["result"].get("uses", {}).items():
                uses[name] -= n
            if taken := events[-1]["result"]["withdrawn"]:
                got = taken
                await say("withdrew", items=listed(got))
                left -= Counter(got)

    async def craft_many(ingredient, used, product, made, times, station=None):
        """Craft the same thing so many times, at the table he stands at or in his hands."""
        while times > 0:
            n, before = min(times, 16), totals(body["inventory"])
            after = Counter(before)
            after.subtract({ingredient: used*n})
            after[product] += made*n
            plan = dict(ingredient=ingredient, used=used, product=product, made=made, times=n, before=before, after=dict(+after), minimumHealth=body["health"])
            passed, _ = await execute(None, "craft", plan | (dict(station=station) if station else {}))
            if not passed:
                if ending := disturbed():
                    raise Interrupted(ending)
                raise blocked("uncrafted", item=spoken(product))
            times -= n

    def to_press():
        """What Hermione wants pressed into blocks next, and how many blocks."""
        return hermione.press(hermione.stock(stored()), knowledge.mechanics["packs"], knowledge.policy["chests"])

    async def press():
        """Press what there is a lot of into blocks, so that it takes less room. Return what ended it early."""
        if sites.home(config) is None:
            return await say("homeless")
        home, packs, made = tuple(sites.home(config)["position"]), knowledge.mechanics["packs"], Counter()
        ours, ending = await chests_free()
        if not ours:
            return await stopped(ending)
        try:
            arrived, ending = await go_home()
            if not arrived:
                return await stopped(ending)
            if ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None):
                return None if ending == "lost" else await stopped(ending)
            begin_work()
            for _ in range(knowledge.policy["chests"]["loads"]):
                if time_up() or spent >= stamina()*3//4 or not (load := to_press()):
                    break
                name, blocks = load
                # As much as fits into his bag, with some room left for the blocks.
                blocks = min(blocks, max(0, body.get("room", 0)-4)*64//hermione.PACK)
                if blocks < 1:
                    raise blocked("bag_is_full")
                held = totals(body["inventory"]).get(name, 0)
                tables = [t["position"] for t in nearby_memory(config) if gap(t["position"], home) <= knowledge.policy["home"]["radius"]]
                table = {"crafting_table"} if tables else set()
                plan = decide(packs[name], 1, {n: c for n, c in totals(body["inventory"]).items() if n not in (name, packs[name])}, at_hand(), {}, advisor, table)
                if plan.missing:
                    raise blocked("tableless")
                if ending := await withdraw(plan.withdraw | {name: blocks*hermione.PACK}):
                    return await stopped(ending)
                blocks = min(blocks, (totals(body["inventory"]).get(name, 0)-held)//hermione.PACK)
                if blocks < 1:
                    break
                # The last chest may be out of reach of the table. He walks back to it, rather than put down another.
                if tables and gap(near := min(tables, key=lambda at: gap(at, body["position"])), body["position"]) > 3:
                    if ending := (await go(tuple(near), near=2.5))[1]:
                        raise Interrupted(ending)
                # The first one is made with a fresh look at the table, the others follow there.
                order = await part(packs[name], totals(body["inventory"]).get(packs[name], 0)+1)
                made[packs[name]] += 1
                if blocks > 1:
                    await craft_many(name, hermione.PACK, packs[name], 1, blocks-1, order.bench)
                    made[packs[name]] += blocks-1

                def held_now():
                    return {n: c for n, c in totals(body["inventory"]).items() if n in (name, packs[name])}
                if ending := await stow(home, held_now):
                    return await stopped(ending)
            await (say("pressed", items=listed(made)) if made else say("unpressed", by=keeper))
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            await say("stuck", why=str(exc))
        finally:
            claims.free("chests")
        return None

    def usable():
        """The chests that are kept for something and that he can go to."""
        stands = set(boxes())
        return {at: kept for at, kept in allotted().items() if at in stands}

    def crowded():
        """The signs at home whose chests are all full."""
        reach = {*signed("item"), *signed("unsorted")}
        return hermione.crowded([sign for sign in sites.kept(config, "signs") if any(tuple(p) in reach for p in sign["blocks"])], stored())

    def wanting():
        """What the closet needs one more chest for: a thing there is a lot of, and signs whose chests are all full."""
        rules, known, own, got = knowledge.policy["closet"], stored(), usable(), {frozenset(entry["words"]) for entry in sites.kept(config, "closet")}
        loose = hermione.stock(hermione.mixed(known, own))
        # Kinds of things that would fill a few slots of a chest they do not have yet.
        kinds = [tuple(words) for words in rules["more"] if frozenset(words) not in got and
                 sum(hermione.slots(name, n, knowledge.mechanics) for name, n in loose.items() if n and name in kept_for(words)) >= rules["least"]]
        new = hermione.sort(known, own, knowledge.policy["chests"])
        return [*kinds, *([(new[0],)] if new else []), *(tuple(words) for words, _ in crowded())]

    def release():
        """Give planned chests back that are not needed for their item any more."""
        plans = {tuple(entry["position"]): entry["item"] for entry in sites.kept(config, "stores")}
        if gone := hermione.spent(plans, stored(), usable(), signed("private", "unsorted", "item")):
            sites.change(config, "stores", lambda now: [entry for entry in now if tuple(entry["position"]) not in gone])

    def to_sort():
        """What Hermione wants sorted next, and how much of it: what needs a chest of its own, or a stack and more of what lies in the wrong one."""
        known, own = stored(), usable()
        fits = not closet_spots() or closet.grow(sites.kept(config, "closet"), (), knowledge.policy["closet"]["high"])
        if fits and (load := hermione.sort(known, own, knowledge.policy["chests"])):
            return load
        astray = Counter(hermione.due(known, own))
        for _, items in hermione.strays(known, own):
            astray.update(items)
        return astray.most_common(1)[0] if astray.total() >= 64 else None

    async def sort(item=None):
        """Bring what lies in the wrong chest where it belongs, and gather what we have a lot of in chests of its own.
        With an `item` only that. In the closet he goes on with the rest by himself. Return what ended it early."""
        nonlocal moving, paused
        moving, later, stood = False, False, 0
        if sites.home(config) is None:
            return await say("homeless")
        names = item and {name for one in knowledge.members(item) for name in kept_for([one])}
        least = {"stray": float("inf"), "due": float("inf"), "loose": float("inf")}  # How much lay about before the last round. Without progress he leaves it.
        raised = set()  # Signs he has tried to put up another chest for.
        home, moved, cleared, boxed, lifted = tuple(sites.home(config)["position"]), Counter(), Counter(), Counter(), 0
        ours, ending = await chests_free()
        if not ours:
            return await stopped(ending)
        try:
            arrived, ending = await go_home()
            if not arrived:
                return await stopped(ending)
            if ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None):
                return None if ending == "lost" else await stopped(ending)
            await execute(None, "survey", None)  # The signs may be newer than the last look into the chests.
            begin_work()
            for _ in range(knowledge.policy["chests"]["loads"]):
                if time_up():
                    await say("enough_work")
                    break
                if spent >= stamina()*(2 if closet_spots() else 3)//4:
                    later = bool(closet_spots())
                    break  # A load for the closet takes more steps.
                release()
                known, own = stored(), usable()
                wrong = hermione.strays(known, own, names)
                if wrong and (n := sum(sum(items.values()) for _, items in wrong)) < least["stray"]:
                    least["stray"] = n
                    if ending := await clear_out(home, *wrong[0], cleared):
                        return await stopped(ending)
                    continue
                load = hermione.due(known, own, names)
                if load and sum(load.values()) < least["due"]:
                    least["due"] = sum(load.values())
                elif closet_spots() and not names and (more := next((words for words in wanting() if words not in raised), None)):
                    raised.add(more)
                    load = None
                    if await extend(more, home):
                        stood += 1
                        least = dict.fromkeys(least, float("inf"))
                elif closet_spots() and not names:
                    # What has no place of its own goes to the unsorted things.
                    inbox, old = signed("unsorted"), outside()
                    loose, free = hermione.unboxed({b: e for b, e in known.items() if b in old or not b.isdisjoint(inbox)}, own, inbox, puzzling)
                    if not loose or (n := sum(sum(items.values()) for _, items in loose)) >= least["loose"]:
                        break
                    load, least["loose"] = None, n
                    if ending := await clear_out(home, *loose[0], boxed, free):
                        return await stopped(ending)
                elif new := hermione.sort(known, own, knowledge.policy["chests"], names):
                    await allot(new[0], home)
                    load, least["due"] = dict([new]), float("inf")
                elif more := next(((words, at) for words, at in ([] if names else crowded()) if words not in raised), None):
                    # The owner's chest for this is full. Another one like it, and then he looks again what belongs there.
                    raised.add(more[0])
                    load = None
                    if await add_like(*more, home):
                        least = dict.fromkeys(least, float("inf"))
                else:
                    # At last, what has no place of its own goes from chests without a sign into the one for unsorted things.
                    inbox = signed("unsorted")
                    loose, free = ([], 0) if names else hermione.unboxed(known, own, inbox, puzzling)
                    if not loose or (n := sum(sum(items.values()) for _, items in loose)) >= least["loose"]:
                        break
                    load, least["loose"] = None, n
                    if ending := await clear_out(home, *loose[0], boxed, free):
                        return await stopped(ending)
                if not load:
                    continue
                before = Counter(totals(body["inventory"]))
                # As much as fits into his bag.
                if not (load := hermione.cut(load, body.get("room", 0)-2, knowledge.mechanics)):
                    raise blocked("bag_is_full")

                def held_now():
                    return dict(Counter(totals(body["inventory"]))-before)
                if ending := await withdraw(load, strewn=True):
                    return await stopped(ending)
                if not (cargo := held_now()):
                    break
                if ending := await stow(home, held_now):
                    return await stopped(ending)
                # What only found room where it does not belong is not sorted.
                moved += Counter(cargo)-Counter(held_now())-Counter(hermione.due(stored(), usable(), names))
            if not names:
                with contextlib.suppress(TaskBlocked):  # It can wait.
                    await name_plans(home)
                spare = [n for n in knowledge.mechanics["families"]["sign"] if totals(body["inventory"]).get(n)]
                if spare and (ending := await stow(home, lambda: {n: c for n, c in totals(body["inventory"]).items() if n in spare})):
                    return await stopped(ending)
                lifted, ending = await pick_up(home)
                if ending:
                    return await stopped(ending)
                if later and (stood or +moved or +cleared or +boxed):
                    moving, paused = "sort", (allowed, until)
            for key, found in (("unmixed", cleared), ("boxed", boxed)):
                if +found:
                    await say(key, items=listed(dict(found.most_common(6))) + (" and more" if len(found) > 6 else ""))
            if lifted:
                await say("lifted", items=listed(dict(chest=lifted)))
            if +moved or not (+cleared or +boxed or lifted or raised and closet_spots()):
                await (say("sorted", items=listed(dict(moved.most_common(6))) + (" and more" if len(moved) > 6 else "")) if +moved else say("unsorted", by=keeper))
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            await say("stuck", why=str(exc))
        finally:
            claims.free("chests")
        return None

    async def unplace():
        """Pick up the empty chests at home that nobody needs, when that is all he is asked for. Return what ended it early."""
        if sites.home(config) is None:
            return await say("homeless")
        ours, ending = await chests_free()
        if not ours:
            return await stopped(ending)
        try:
            arrived, ending = await go_home()
            if not arrived:
                return await stopped(ending)
            if ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None):
                return None if ending == "lost" else await stopped(ending)
            await execute(None, "survey", None)
            release()
            lifted, ending = await pick_up(tuple(sites.home(config)["position"]))
            if ending:
                return await stopped(ending)
            await (say("lifted", items=listed(dict(chest=lifted))) if lifted else say("unlifted", by=keeper))
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            await say("stuck", why=str(exc))
        finally:
            claims.free("chests")
        return None

    async def pick_up(home):
        """Take away empty chests without a sign and store them, for when one is needed. Return how many and what ended it early."""
        def carried():
            return totals(body["inventory"]).get("chest", 0)

        before, tried = carried(), set()
        leave = {*signed("unsorted", "private"), *puzzling, *(mine.room.spots("chest") if mine.room else ())}
        spots = closet_spots()
        while body.get("room", 0) >= 3 and spent < stamina()*3//4:
            idle = [blocks for blocks in hermione.idle(stored(), allotted(), leave, nearby_memory(config, first_seen) or {}, knowledge.policy["chests"]["settled"],
                                                                0 if spots else knowledge.policy["chests"]["reserve"],  # The closet has its own chest for loose things.
                                                                piled=bool(spots)) if blocks not in tried]
            if not idle:
                break
            blocks = min(idle, key=lambda known: min(gap(at, body["position"]) for at in known))
            tried.add(blocks)
            chest = min(blocks, key=lambda at: gap(at, body["position"]))
            arrived, ending = await go_to_chest(chest)
            if ending:
                return carried()-before, ending
            if not arrived:
                continue
            had = carried()
            passed, events = await execute(None, "unplace", dict(position=list(chest)) | (dict(signed=True) if spots else {}))
            if not passed:
                if ending := disturbed():
                    return carried()-before, ending
                continue
            removed = events[-1]["result"]["removed"]
            for at in removed:
                if carried() < had+len(removed):  # The rest fell where it stood.
                    # From a pile it falls on the chest below, where he reaches it from beside.
                    low = tuple(at) if at[1] <= body["position"][1]+.5 else (at[0], floor(body["position"][1]), at[2])
                    _, ending = await go(low, near=.6 if low == tuple(at) else 1.3)
                    if ending:
                        return carried()-before, ending
                    await execute(None, "survey", None)
        lifted = carried()-before
        if lifted > 0:
            ending = await stow(home, lambda: {"chest": n} if (n := carried()-before) > 0 else {})
            return lifted, ending
        return 0, None

    async def clear_out(home, blocks, items, cleared, slots=27):
        """Take out of a chest what it is not kept for, as much as fits into his bag, and put it into the others. Return what ended it early."""
        load, before = hermione.cut(items, min(27, slots, body.get("room", 0)-3), knowledge.mechanics), Counter(totals(body["inventory"]))

        def held_now():
            return dict(Counter(totals(body["inventory"]))-before)
        if not load:
            raise blocked("bag_is_full")
        if ending := await withdraw(load, only=blocks):
            return ending
        if not (cargo := held_now()):
            raise blocked("chest_unreached")
        if ending := await stow(home, held_now):
            return ending
        cleared.update(Counter(cargo)-Counter(held_now()))
        if held_now():
            raise blocked("chests_full")
        return None

    def origin(item, home):
        """Where a thing comes from, if that is worth a chest there: near the mine for what is dug, near its field for what grows."""
        crops = knowledge.mechanics["crops"]
        if item in knowledge.mechanics["blocks"]["rubble"]:
            return shaft()
        grown = {crop.get("block", name) for name, crop in crops.items() if item in (name, crop.get("seed"))}
        fields = atlas.find(grown, home, knowledge.policy["farm"]["range"]) if grown else []
        return min(fields, key=lambda at: gap(at, home), default=None)

    async def gather_for(item, quantity, home, carried):
        """Fetch what it takes to make this out of the chests at home. What is not there any more he looks for in the others.
        Return whether he has it all. He never goes out for it."""
        for _ in range(4):
            table = {"crafting_table"} if any(gap(t["position"], home) <= knowledge.policy["home"]["radius"] for t in nearby_memory(config)) else set()
            try:
                plan = decide(item, quantity, carried(), at_hand(), {}, advisor, table)
            except (KeyError, ValueError):
                return False
            if plan.missing or plan.gather or plan.hunt:
                return False
            if not plan.withdraw:
                return True
            if ending := await withdraw(plan.withdraw):
                raise Interrupted(ending)
        return False

    async def allot(item, home):
        """Put up a double chest for one thing, near where that comes from. Raises when that fails."""
        def keep(at):
            entry = dict(item=item, position=[int(n) for n in at], recorded=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            sites.change(config, "stores", lambda now: [*(e for e in now if e["position"] != entry["position"]), entry])

        source, aside = origin(item, home), knowledge.policy["chests"]["aside"]
        # As near to it as there is level ground, but off the way in. A field close to home needs no way there.
        for at in await stand_up(home, [(source, n) for n in aside if source and gap(source, home) > n]):
            keep(at)
        await say("allotted", item=plural(item, 2).removeprefix("2 "))

    async def stand_up(home, places):
        """Find a double chest for a new use: an empty one without a sign, or else a new one near the first of these `places` that will do, or at home.
        Return where its halves are. Raises when that fails."""
        taken = {*allotted(), *signed("unsorted"), *puzzling}
        empty = [blocks for blocks, entry in stored().items() if len(blocks) == 2 and not any(entry["items"].values()) and blocks.isdisjoint(taken)]
        for blocks in sorted(empty, key=lambda known: min(gap(at, home) for at in known)):
            chest = min(blocks, key=lambda at: gap(at, body["position"]))
            arrived, ending = await go_to_chest(chest)
            if ending:
                raise Interrupted(ending)
            # Somebody may have put something in since.
            if arrived and (await execute(None, "look", dict(position=list(chest))))[0] and not any(stored().get(blocks, dict(items={"?": 1}))["items"].values()):
                return list(blocks)
        if totals(body["inventory"]).get("chest", 0) < 2:
            if not await gather_for("chest", 2, home, lambda: totals(body["inventory"])):
                raise blocked("chest_woodless")
            _, ending = await go(home, near=1.5)
            if ending:
                raise Interrupted(ending)
            if totals(body["inventory"]).get("chest", 0) < 2:
                await part("chest", 2)
        # Where only a single one fits, he looks on, and comes back to that when there is nothing better.
        places = [*places, (home, 1.5)]
        for (place, near), double in [*((at, True) for at in places), *((at, False) for at in reversed(places))]:
            arrived, ending = await go(tuple(place), near=near)
            if ending:
                raise Interrupted(ending)
            if not arrived and place != home:
                continue
            with contextlib.suppress(TaskBlocked):
                spot = await put_down("chest", alone=True, double=double)
                break
        else:
            raise blocked("chest_placeless")

        second = await put_beside(tuple(spot))
        return [tuple(at) for at in (spot, second) if at]

    async def fetch_sign(home):
        """See that he carries a sign, from what is at home. Return whether he does."""
        kinds, held = knowledge.mechanics["families"]["sign"], totals(body["inventory"])
        if any(held.get(name) for name in kinds):
            return True
        name = next((name for name in kinds if at_hand().get(name)), None) or next((name for name in kinds if makes(name, 1)), None)
        if not name or not await gather_for(name, 1, home, lambda: totals(body["inventory"])):
            return False
        if not totals(body["inventory"]).get(name):
            _, ending = await go(home, near=1.5)
            if ending:
                raise Interrupted(ending)
            await part(name, 1)
        return True

    async def write_on(blocks, words):
        """Hang a sign for these things on a chest. Return whether it hangs there."""
        if not (text := hermione.lettering(words)):
            return False
        for chest in sorted(blocks, key=lambda at: gap(at, body["position"])):
            arrived, ending = await go_to_chest(tuple(chest))
            if ending:
                raise Interrupted(ending)
            if arrived and (await execute(None, "post", dict(position=list(chest), text=text)))[0]:
                await execute(None, "survey", None)  # From now on the sign counts.
                return True
            if ending := disturbed():
                raise Interrupted(ending)
        return False

    async def add_like(words, full, home):
        """Put up another chest with the same sign as one that is full. Return whether it stands."""
        item = "unsorted things" if words == ("unsorted",) else " and ".join(spoken(word) for word in words)
        try:
            if not hermione.lettering(words) or not await fetch_sign(home):
                raise blocked("signless")
            if not await write_on(await stand_up(home, [(tuple(full[0]), 2)]), words):
                raise blocked("sign_failed")
        except TaskBlocked as exc:
            await say("unmatched", item=item, why=str(exc))
            return False
        await say("matched", item=item)
        return True

    async def supply(item, quantity, home):
        """See that he carries so many of something that is made at the table, from what is at home. Raises when that fails."""
        def held():
            return totals(body["inventory"])
        if held().get(item, 0) >= quantity:
            return
        if not await gather_for(item, quantity, home, held):
            raise blocked("unmade", item=plural(item, 2).removeprefix('2 '))
        if held().get(item, 0) < quantity:
            _, ending = await go(home, near=1.5)
            if ending:
                raise Interrupted(ending)
            await part(item, quantity)

    def missing(entry):
        """The halves of a planned chest in the closet that do not stand yet."""
        there = nearby_memory(config, known_containers)
        return [(at, stand) for at, stand in zip(entry["blocks"], entry["stands"]) if tuple(at) not in there]

    def bare(entry):
        """Whether a planned chest in the closet has no sign yet."""
        return not {tuple(at) for at in entry["blocks"]} & {*signed("item", "unsorted")}

    async def stack_up(some, sign, home):
        """Put up these planned chests in the closet and hang their signs. Raises when that fails."""
        # The chests at home may be too far for one walk from the closet, and the closet from them. Home is within reach of both.
        if (ending := await cross(home)) is not None:
            raise Interrupted(ending or None)
        arrived, ending = await go_home()
        if not arrived:
            raise Interrupted(ending)
        if chests := sum(len(missing(entry)) for entry in some):
            await supply("chest", chests, home)
        kinds = knowledge.mechanics["families"]["sign"]
        have = next((name for name in kinds if totals(body["inventory"]).get(name)), None) or next((name for name in kinds if at_hand().get(name) or makes(name, 1)), None)
        if not have:
            raise blocked("signless")
        await supply(have, sum(bare(entry) for entry in some), home)
        if gap(body["position"], sign) > knowledge.policy["requests"]["come"]["range"]:
            arrived, ending = await go_home()
            if not arrived:
                raise Interrupted(ending)
        for entry in some:
            for at, stand in missing(entry):
                arrived, ending = await go(tuple(stand), near=.4)
                if ending:
                    raise Interrupted(ending)
                before = totals(body["inventory"])
                after = {n: c-(n == "chest") for n, c in before.items() if c > (n == "chest")}
                if not arrived or not (await execute(None, "place", dict(item="chest", position=at, facing=entry["facing"], wall=True, before=before, after=after,
                                                                         minimumHealth=body["health"])))[0]:
                    if ending := disturbed():
                        raise Interrupted(ending)
                    raise blocked("closet_chest")
                await execute(None, "survey", None)
        # The signs hang where he stood, so they come last.
        for entry in some:
            if bare(entry) and not await write_on([tuple(at) for at in entry["blocks"]], entry["words"]):
                raise blocked("sign_failed")

    async def extend(words, home):
        """Put up one more chest for these things in the closet, on top of others. Return whether it stands."""
        # A sign that was read may name them in another order than the plan.
        words = next((entry["words"] for entry in sites.kept(config, "closet") if {*entry["words"]} == {*words}), words)
        item = "unsorted things" if tuple(words) == ("unsorted",) else " and ".join(spoken(word) for word in words)
        entry = next((e for e in sites.kept(config, "closet") if e.get("extra") and e["words"] == list(words) and (missing(e) or bare(e))), None)  # Begun before.
        entry = entry or closet.grow(sites.kept(config, "closet"), words, knowledge.policy["closet"]["high"])
        sign = next((at for at, _ in satellites("closet")), None)
        like = any(e["words"] == list(words) and (not entry or e["blocks"] != entry["blocks"]) for e in sites.kept(config, "closet"))
        try:
            if not entry or not sign:
                raise blocked("closet_full")
            sites.change(config, "closet", lambda now: [*(e for e in now if e["blocks"] != entry["blocks"]), entry])
            await stack_up([entry], sign, home)
            # Only what he has looked into counts as having room.
            arrived, ending = await go_to_chest(tuple(entry["blocks"][0]))
            if ending:
                raise Interrupted(ending)
            if arrived:
                await execute(None, "look", dict(position=entry["blocks"][0]))
        except TaskBlocked as exc:
            if entry and len(missing(entry)) == len(entry["blocks"]):
                sites.change(config, "closet", lambda now: [e for e in now if e["blocks"] != entry["blocks"]])
            await (say("unmatched", item=item, why=str(exc)) if like else say("stuck", why=str(exc)))
            return False
        await (say("matched", item=item) if like else say("allotted", item=item))
        return True

    async def fit_out():
        """Put up the chests of the closet with their signs, as Hermione has planned them, and move everything in. Return what ended it early.
        He does it in stages, for each order allows only so many actions."""
        nonlocal moving
        going, moving = moving, False
        site, rules = sites.home(config), knowledge.policy["closet"]
        if site is None:
            return await say("homeless")
        if not (sign := next((at for at, _ in satellites("closet")), None)):
            return await say("closetless", by=keeper)
        ours, ending = await chests_free()
        if not ours:
            return await stopped(ending)
        home = tuple(site["position"])
        try:
            if not sites.kept(config, "closet"):
                arrived, ending = await go_home()
                if not arrived:
                    return await stopped(ending)
                if ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None):
                    return None if ending == "lost" else await stopped(ending)
                # The sign hangs above the ground, by the door or over it, and only a place at about the height of his feet can be reached.
                arrived, ending = await go((sign[0], sign[1]-1, sign[2]), near=3)
                if ending:
                    return await stopped(ending)
                if not arrived:
                    raise blocked("closet_unreached")
                if not await measured(sign):
                    return await say("closet_open", by=keeper)
                kept = [(tuple(words), None if words == ["unsorted"] else kept_for(words)) for words in rules["order"]]
                wanted = closet.needs(hermione.stock(stored()), kept, lambda name, n: hermione.slots(name, n, knowledge.mechanics))
                given, short = closet.plan(wanted, closet.berths(room["floor"], room["door"]), rules["high"])
                order = [words for words, _ in wanted]
                given.sort(key=lambda entry: (order.index(entry[0]), entry[1]["blocks"], entry[2]))
                sites.keep(config, "closet", [dict(words=list(words), facing=FACING[berth["facing"]], blocks=[[x, room["y"]+up, z] for x, z in berth["blocks"]],
                                                   stands=[[x, room["y"], z] for x, z in berth["stands"]]) for words, berth, up in given])
                counts = Counter(words for words, _, _ in given)
                await say("closet_plan", by=keeper, n=len(given), items=", ".join(f"{n} for {' and '.join(words)}" for words, n in counts.items()))
                if short:
                    await say("closet_short", by=keeper, item=", ".join(" and ".join(words) for words in short))
            plans = sites.kept(config, "closet")

            built = False
            for start in range(0, len(plans), rules["batch"]):
                some = [entry for entry in plans[start:start+rules["batch"]] if missing(entry) or bare(entry)]
                if not some:
                    continue
                if spent > stamina()//3:
                    moving = True
                    return None
                built = True
                await stack_up(some, sign, home)
            if built or not going:
                await say("closet_done", by=keeper, n=len(plans))
            if built and outside():
                moving = True
                return None
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            await say("stuck", why=str(exc))
        finally:
            claims.free("chests")
            if room and in_closet(body["position"]):
                await cross(home)  # Nothing else he does knows its way through a door.
        return await move_in() if closet_spots() else None

    async def move_in():
        """Carry a few loads from the chests outside into the closet, and pick up the empty ones. Return what ended it early."""
        nonlocal moving

        def left():
            return sum(sum(entry["items"].values()) for entry in outside().values()), len(outside())
        if (before := left()) == (0, 0):
            return await say("closet_filled", by=keeper)
        if ending := await sort():
            return ending
        after = left()
        # Opening all the chests may take up a whole stage. Without progress in two of them he leaves it.
        idled[0] = 0 if after < before else idled[0]+1
        rest = moving  # What lies in the closet may not be sorted yet.
        moving = idled[0] < 2 and after != (0, 0)
        if not moving:
            idled[0], moving = 0, rest
            await say("closet_left" if after[0] else "closet_filled", by=keeper, n=after[1])
        return None

    async def name_plans(home):
        """Put signs on the chests we keep for one thing ourselves, so that the owner sees what they are for."""
        known, labelled = stored(), signed("item", "unsorted", "private")
        for blocks in [b for b in known if b.isdisjoint({*labelled, *puzzling})]:
            item = next((entry["item"] for entry in sites.kept(config, "stores") if tuple(entry["position"]) in blocks), None)
            if item and hermione.lettering([item]):
                if not await fetch_sign(home):
                    return
                if await write_on(blocks, [item]):
                    await say("labelled", item=spoken(item))

    async def put_down(item, alone=False, double=False):
        """Place a furnace or a chest where it leaves room to walk. A chest joins a single one, unless it is to stand `alone`.
        With `double` a second one must fit beside it. Those that stand alone keep off the way into the mine. Return where."""
        crowded, spot, front = set(), None, {}

        def good(at, others):
            return not (alone and (shaft() and gap(at, shaft()) < knowledge.policy["chests"]["clear"] or any(gap(at, c) <= knowledge.policy["chests"]["apart"] for c in others)))
        if item == "chest" and not alone and (spot := await put_beside()):
            return spot
        for _ in range(knowledge.policy["methods"]["find_site"]["budget"]+1):
            passed, events = await execute(None, "survey", dict(lots=True) if double else None)
            if not passed:
                break
            others, seen = nearby_memory(config, known_containers) if alone else (), events[-1]["result"]
            ground = seen["survey"]
            if double:
                # He looks over all the ground around him and walks to the nearest place that will do.
                fit = [lot for lot in seen.get("lots", ()) if tuple(lot["stand"]) not in crowded and good(lot["spot"], others)]
                if lot := next((lot for lot in fit if lot["stand"] == ground["center"]), None):
                    spot, front = lot["spot"], dict(facing=lot["facing"])
                    break
                crowded.add(tuple(ground["center"]))
                if not (fit := [lot for lot in fit if tuple(lot["stand"]) not in crowded]):
                    break
                place = tuple(fit[0]["stand"])
            else:
                if (spot := seen.get("site")) and good(spot, others):
                    break
                spot = None
                crowded.add(tuple(ground["center"]))
                if not (path := station_site(ground, crowded)):
                    break
                place = path[-1][0], ground["center"][1], path[-1][1]
            _, ending = await go(place, near=.4 if double else .8)
            if ending:
                raise Interrupted(ending)
            if not double or gap(place, [floor(n) for n in body["position"]]) > 0:
                crowded.add(place)  # Whether or not there is room, he need not come here twice.
        if not spot:
            raise blocked("placeless", item=item)
        before = totals(body["inventory"])
        after = {n: c - (n == item) for n, c in before.items() if c > (n == item)}
        passed, _ = await execute(None, "place", dict(item=item, position=spot, before=before, after=after, minimumHealth=body["health"], **front))
        if not passed:
            raise blocked("unplaced", item=item)
        await execute(None, "survey", None)
        return spot

    async def put_beside(partner=None):
        """Place a chest next to a single one, from its front, so that the two become one. Return where, or None when that is not possible.
        Without a `partner` it is not one that is kept for something."""
        tried, before, own = set(), totals(body["inventory"]), allotted()

        def fits(spot):
            return gap(spot, partner) == 1 if partner else not any(gap(spot, at) == 1 for at in own)

        after = {n: c - (n == "chest") for n, c in before.items() if c > (n == "chest")}
        for _ in range(knowledge.policy["methods"]["find_site"]["budget"]+1):
            passed, events = await execute(None, "survey", None)
            options = [j for j in events[-1]["result"].get("joins", ()) if tuple(j["spot"]) not in tried and fits(tuple(j["spot"]))] if passed else []
            if not options:
                return None
            join = options[0]
            tried.add(tuple(join["spot"]))
            arrived, ending = await go(tuple(join["stand"]), near=.8)
            if ending:
                raise Interrupted(ending)
            if arrived and (await execute(None, "place", dict(item="chest", position=join["spot"], facing=join["facing"], before=before, after=after,
                                                              minimumHealth=body["health"])))[0]:
                await execute(None, "survey", None)
                return join["spot"]
            if totals(body["inventory"]) != before:
                raise blocked("chest_unplaced")  # Something changed, so do not try again blindly.
        return None

    async def add_chest(home, cargo):
        """Make and place one more chest at home from what is there, without using up what he brings. Return whether it stands."""
        def carried():
            return {n: c-cargo.get(n, 0) for n, c in totals(body["inventory"]).items() if c > cargo.get(n, 0)}
        try:
            if not carried().get("chest") and not await gather_for("chest", 1, home, carried):
                return False
            # The last chest may stand beside a field, which lies lower and gives no level place for anything.
            _, ending = await go(home, near=1.5)
            if ending:
                raise Interrupted(ending)
            if not totals(body["inventory"]).get("chest"):
                await part("chest", 1)
            await put_down("chest")
        except (TaskBlocked, KeyError, ValueError):
            return False
        await say("chested")
        return True

    def ovens():
        """The furnaces at home, nearest to its middle first."""
        site = sites.home(config)
        machine = smelter().values()  # What hoppers fill is not filled by hand.
        return [at for at in atlas.find({"furnace"}, tuple(site["position"]), knowledge.policy["home"]["radius"]) if all(gap(at, p) > 3 for p in machine)] if site else []

    def fires():
        """What we have put in the furnaces at home, by place, as far as they still stand."""
        known = set(ovens())
        return {at: entry for entry in sites.kept(config, "furnaces") if (at := tuple(entry["position"])) in known}

    def rekindle(at, item=None, count=0):
        """Write down for all agents what is in this furnace now. Without an `item` it is somebody else's, without a `count` it is empty."""
        place = [int(n) for n in at]
        entry = dict(position=place, item=item, count=count, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        sites.change(config, "furnaces", lambda now: [*(e for e in now if e["position"] != place), *([entry] if count else [])])

    def vacant(stands):
        """The furnaces he can see to now, those with something to take out first, and how many he may fill.
        Where there are several, one stays free for cooking."""
        lit, seconds = fires(), knowledge.policy["smelting"]["seconds"]
        ready = [at for at in lit if burnt_out(lit[at], seconds)]
        free = ready + [at for at in stands if at not in lit]
        busy = sum(1 for at, entry in lit.items() if entry["item"] and at not in ready)
        return free, min(len(free), max(0, max(1, len(stands)-1)-busy))

    def to_smelt(only=None, least=1):
        """The metal the furnaces wait for, or what is done in one of them. None when there is nothing to see to."""
        if sites.home(config) is None:
            return None
        lit, stands = fires(), ovens()
        free, room = vacant(stands)
        if smelter():
            if not diary.rests("smelter") and (load := loads(at_hand(), knowledge, 1, only, least)):
                return load[0][0]
            return next((e["item"] for e in [*(lit[at] for at in free if at in lit), *done_by_itself()] if e["item"]), None)
        # Without a furnace he makes one.
        if (room or not stands and makes("furnace", 1)) and (load := loads(at_hand(), knowledge, 1, only, least)):
            return load[0][0]
        return next((lit[at]["item"] for at in free if at in lit and lit[at]["item"]), None)

    def done_by_itself():
        """What we have put into the furnace that runs by itself and that should be done by now."""
        return [entry for entry in sites.kept(config, "smelter") if burnt_out(entry, knowledge.policy["smelting"]["seconds"])]

    async def tend_smelter(machine, only, least):
        """Bring metal and fuel to the furnace that runs by itself and take out what is done. Return what he got and what he put in."""
        # One walk carries several loads, for it needs nobody to come back in between.
        need, metal = Counter(), Counter()
        for raw, n, fuel in loads(at_hand(), knowledge, max(1, min(knowledge.policy["smelting"]["share"], body.get("room", 0)-4)), only, least):
            need.update({raw: n, fuel: lumps(n, fuel, knowledge)})
            metal[raw] += n
        if short := dict(need-Counter(totals(body["inventory"]))):
            if ending := await withdraw(short):
                raise Interrupted(ending)
        put, got = Counter(), Counter()

        async def at_chest(kind, action, **plan):
            """Do something at one of its chests. Return the result, or None when that failed."""
            arrived, ending = await go_to_chest(machine[kind])
            if ending:
                raise Interrupted(ending)
            passed, events = await execute(None, action, dict(position=list(machine[kind]), **plan)) if arrived else (False, None)
            # From below, another of its chests may hide this one. Then he tries the other sides.
            x, _, z = machine[kind]
            sides = sorted(((x+dx, floor(body["position"][1]), z+dz) for dx, dz in ((2, 0), (-2, 0), (0, 2), (0, -2))), key=lambda p: -gap(p, body["position"]))
            for side in sides:
                if passed or disturbed() or events and events[-1]["result"].get("failure") != "chest-blocked":
                    break
                arrived, ending = await go(side, near=.6)
                if ending:
                    raise Interrupted(ending)
                if arrived:
                    passed, events = await execute(None, action, dict(position=list(machine[kind]), **plan))
            if not passed and (ending := disturbed()):
                raise Interrupted(ending)
            return events[-1]["result"] if passed else None
        # Fuel first. Without it the metal would only lie there.
        fuel = {n: min(c, totals(body["inventory"]).get(n, 0)) for n, c in need.items() if n not in metal}
        if metal and all(fuel.values()) and await at_chest("fuel", "store", items=fuel):
            before = totals(body["inventory"])
            await at_chest("ore", "store", items={n: min(c, before.get(n, 0)) for n, c in metal.items() if before.get(n)})
            put = Counter({n: before.get(n, 0)-totals(body["inventory"]).get(n, 0) for n in metal})
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            sites.change(config, "smelter", lambda old: [*old, *(dict(item=n, count=c, at=now) for n, c in put.items() if c > 0)])
        done = done_by_itself()
        seen = await at_chest("smelted", "look")
        if seen and (there := hermione.cut(seen["contents"]["items"], min(27, body.get("room", 0)-2), knowledge.mechanics)):
            if taken := await at_chest("smelted", "withdraw", items=there):
                got.update(taken["withdrawn"])
        if seen:
            sites.change(config, "smelter", lambda old: [entry for entry in old if entry not in done])
        if metal and not +put:
            diary.rest("smelter", knowledge.policy["initiative"]["full_minutes"])
        return got, +put

    async def add_oven(home):
        """Make and place one more furnace at home, near the others. Return whether it stands."""
        try:
            if not totals(body["inventory"]).get("furnace") and not await gather_for("furnace", 1, home, lambda: totals(body["inventory"])):
                return False
            _, ending = await go(next(iter(ovens()), home), near=2.5)
            if ending:
                raise Interrupted(ending)
            if not totals(body["inventory"]).get("furnace"):
                await part("furnace", 1)
            spot = await put_down("furnace")
        except (TaskBlocked, KeyError, ValueError):
            return False
        atlas.note(spot, "sights", lambda kept: kept.setdefault("furnace", []), list(spot))
        return True

    async def smelt_metal(only=None):
        """Empty our furnaces at home, fill them again and leave them burning. With `only` that metal alone. Return what ended it early."""
        nonlocal kiln
        if sites.home(config) is None:
            return await say("homeless")
        if not own:
            kiln = only or ""
        home, rules = tuple(sites.home(config)["position"]), knowledge.policy["smelting"]
        least, becomes = rules["least"] if own else 1, products(knowledge)
        ours, ending = await chests_free()
        if not ours:
            return await stopped(ending)
        try:
            arrived, ending = await go_home()
            if not arrived:
                return await stopped(ending)
            if ending := await check_chests(knowledge.policy["initiative"]["check_minutes"], None):
                return None if ending == "lost" else await stopped(ending)
            await execute(None, "survey", None)
            machine = smelter()
            diary.rest("smelter", 0)
            got, burning = await tend_smelter(machine, only, least) if machine else (Counter(), Counter())
            # As many as there is metal for, and the one that stays free.
            wanted = 0 if machine else min(rules["furnaces"], len(loads(at_hand(), knowledge, rules["furnaces"], only, least))+1)
            while (short := len(ovens()) < wanted) and not (ovens() and diary.rests("furnaces")) and await add_oven(home):
                pass
            if short:
                if not ovens():
                    kiln = None
                    return await say("ovenless")
                diary.rest("furnaces", knowledge.policy["initiative"]["full_minutes"])  # There is no room for more, or no stone.
            free, room = vacant(ovens())
            batch = [] if machine else loads(at_hand(), knowledge, min(room, max(1, body.get("room", 0)-3)), only, least)
            need = Counter()
            for raw, n, fuel in batch:
                need.update({raw: n, fuel: lumps(n, fuel, knowledge)})
            if need := dict(need-Counter(totals(body["inventory"]))):
                if ending := await withdraw(need):
                    raise Interrupted(ending)
            foreign = False
            for at in free:
                entry, held = fires().get(at), totals(body["inventory"])
                raw, n, fuel = next(((r, k, f) for r, k, f in batch if held.get(r, 0) >= k and held.get(f, 0) >= lumps(k, f, knowledge)), (None, 0, None))
                ours = entry and entry["item"]
                if not n and not ours:
                    continue
                arrived, ending = await go(at)
                if ending:
                    raise Interrupted(ending)
                if not arrived:
                    continue
                passed, events = await execute(None, "stoke", dict(position=list(at), input=raw or ours, fuel=fuel or "coal", quantity=n, ours=becomes.get(ours)))
                if not passed:
                    if ending := disturbed():
                        raise Interrupted(ending)
                    if events[-1]["result"].get("failure") == "chest-changed":
                        atlas.forget(at, {"furnace"})
                        rekindle(at)
                    continue
                stoked = events[-1]["result"]["stoked"]
                got.update(stoked["got"])
                if stoked["taken"]:
                    foreign = True
                    rekindle(at, None, knowledge.policy["outpost"]["stack"])  # He looks again when that should be done.
                elif stoked["loaded"]:
                    batch.remove((raw, n, fuel))
                    burning[raw] += n
                    rekindle(at, raw, n)
                else:
                    rekindle(at, ours, stoked["left"])
            if got:
                await say("smelted", items=listed(got))
            if burning:
                await say("stoked", items=listed(burning))

            def excess_now():
                return surplus(totals(body["inventory"]), knowledge)
            if ending := await stow(home, excess_now):
                raise Interrupted(ending)
            if not burning:
                if machine and not burning and diary.rests("smelter"):
                    raise blocked("hoppers")
                rest = [entry for entry in [*fires().values(), *(sites.kept(config, "smelter") if machine else ())] if entry["item"]]
                metal = any(at_hand().get(raw) for raw in ([only] if only else rules["metals"]))
                if not rest:
                    kiln = None
                if not got:
                    await say("burning" if rest else "occupied" if foreign else "fuelless" if metal else "unsmelted")
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            kiln = None
            await say("stuck", why=str(exc))
        finally:
            claims.free("chests")
        return None

    async def cut_ours(logs):
        """Cut grown trees of the tree farm for so many logs. Return what ended it early. Does nothing when none is known."""
        if not trunks():
            return None
        return await plant_trees(Planting(fell=True, most=ceil(logs/4)))

    def trunks():
        """Where the map shows trunks on the ground of the tree farm, nearest first."""
        rules, site = knowledge.policy["grove"], sites.home(config)
        if site is None or gap(site["position"], body["position"]) > 2*rules["range"]:
            return []
        found = atlas.find(set(knowledge.mechanics["trees"]["saplings"].values()), body["position"], 3*rules["range"])
        return [p for p in found if rules["near"] <= hypot(p[0]-site["position"][0], p[2]-site["position"][2])
                and any(hypot(p[0]-at[0], p[2]-at[2]) <= rules["range"] for at in (site["position"], *(at for at, _ in satellites("trees"))))]

    async def smelt(steps, furnace):
        """Smelt what the plan asks for, in a known furnace or a new one."""
        product, raw = steps[0].product, steps[0].inputs[0][0]
        count = min(8, sum(step.made for step in steps if step.product == steps[0].product))  # The rest in another round.
        fuel = next(name for name, _ in steps[0].inputs if name in knowledge.planks)
        held = totals(body["inventory"])
        if held.get(fuel, 0) < count:
            return await part(fuel, count)
        if not furnace:
            if not held.get("furnace"):
                return await part("furnace", 1)
            if sites.home(config):
                # It belongs at home, not beside the tree he cut last.
                arrived, ending = await go_home()
                if ending:
                    raise Interrupted(ending)
                if not arrived:
                    raise blocked("furnace_home")
            spot = await put_down("furnace")
            return atlas.note(spot, "sights", lambda kept: kept.setdefault("furnace", []), list(spot))
        arrived, ending = await go(furnace)
        if ending:
            raise Interrupted(ending)
        why = "I can't get to the furnace"
        if arrived:
            await say("smelting", item=plural(product, count))
            passed, events = await execute(None, "smelt", dict(position=list(furnace), product=product, input=raw, fuel=fuel, quantity=count))
            if passed:
                return
            if ending := disturbed():
                raise Interrupted(ending)
            failure = events[-1]["result"].get("failure")
            if failure == "furnace-busy":  # It is still there, and may be free the next time.
                raise blocked("furnace_used")
            why = "The furnace is gone" if failure == "chest-changed" else "I can't open the furnace from here"
        atlas.forget(furnace, {"furnace"})
        raise TaskBlocked(why)

    async def campaign(job):
        """The planner works the goal back to what is missing, then hands over one assignment after another."""
        rules, told = knowledge.policy["campaign"], job.told
        try:
            if not job.counted:
                if ending := await check_chests(rules["fresh_minutes"], job.goal, job.quantity):
                    return None if ending == "lost" else await stopped(ending)
                await execute(None, "survey", None)
                job.counted = True
                await arm(job.goal, job.quantity)
            for _ in range(rules["rounds"]):
                carried, site = totals(body["inventory"]), sites.home(config)
                base, radius = site["position"] if site else body["position"], knowledge.policy["home"]["radius"]
                table = {"crafting_table"} if any(gap(t["position"], base) <= radius for t in nearby_memory(config)) else set()
                furnace = next(iter(atlas.find({"furnace"}, base, radius)), None)
                table |= {"furnace"} if furnace else set()
                seen = Counter(a["item"] for a in animals.values())
                try:
                    plan = decide(job.goal, job.quantity, carried, at_hand(), seen, advisor, table)
                except Lacking as exc:
                    # Some of it lies in the mine, and he knows how to dig for that.
                    ore = next((n for n in exc.items if digs_for(n) and n not in job.barren), None)
                    if ore is None:
                        raise
                    await say("needs", by=planner, item=spoken(job.goal), items=listed({ore: exc.items[ore]}))
                    if ending := (await dig_for(job, ore, exc.items[ore]))[0]:
                        return ending
                    job.homed = False
                    continue
                name = spoken(plan.product)
                if carried.get(plan.product, 0) >= job.quantity:
                    job.finished = True
                    return await say("made" if job.told else "have", item=plural(plan.product, job.quantity))
                if told != (plan.product, *plan.missing):
                    told = job.told = plan.product, *plan.missing
                    needs = plan.missing
                    if job.goal.startswith("$") and any(not seen[n] and not carried.get(n) for n in plan.hunt):
                        # Which kind it will be depends on the animals he meets.
                        name, needs = job.goal[1:], {n.split("_")[-1] if n in plan.hunt else n: c for n, c in needs.items()}
                    await (say("needs", by=planner, item=name, items=listed(needs)) if needs
                           else say("supplied", by=planner, item=name))
                if plan.hunt:
                    # Any kind will do for the search. The planner then decides again.
                    kinds = tuple(n for product in knowledge.members(job.goal) for n in knowledge.raw_materials(product)
                                  if knowledge.gather[n]["rule"] == "hunt")
                    wanted, count = next(iter(plan.hunt.items()))
                    target = carried.get(wanted, 0) + count
                    names = (wanted,) if seen[wanted] else tuple(dict.fromkeys(kinds))
                    # Hunting one kind ends when none is left in sight, so the planner may pick another.
                    done = Enough(lambda: totals(body["inventory"]).get(wanted, 0) >= target or names == (wanted,) and not any(
                        a["item"] == wanted for a in animals.values()), replan=True)
                    await arm(job.goal, job.quantity)
                    if ending := await hunt(names, done):
                        return await stopped(ending)
                    continue
                if not job.homed and (site or plan.gather):
                    # A hunt may have led him far away from the trees he knows.
                    if site:
                        arrived, ending = await go_home()
                    else:
                        arrived, ending = await go_back(job.start)
                    if ending or site and not arrived:
                        return await stopped(ending)
                    job.homed = True
                    continue
                if plan.withdraw:
                    if ending := await withdraw(plan.withdraw):
                        return await stopped(ending)
                    continue
                if crop := next((n for n in plan.gather if knowledge.gather[n]["rule"] == "farm"), None):
                    if site is None:
                        raise blocked("farm_needed")
                    round_ = Farming([crop])
                    if ending := await tend(round_, crop, tuple(site["position"]), knowledge.policy["farm"]):
                        return await stopped(ending)
                    if not round_.cut:
                        raise blocked("unripe", item=crop.replace('_', ' '))
                    job.homed = False
                    continue
                if ore := next((n for n in plan.gather if mineable(job, n)), None):
                    ending, _ = await dig_for(job, ore, plan.gather[ore])
                    if ending:
                        return ending
                    job.homed = False
                    continue
                if ore := next((n for n in plan.gather if knowledge.ore(n) or knowledge.gather[n]["rule"] == "raised"), None):
                    if ending := await gather_loose(Errand(ore, plan.gather[ore], body, knowledge)):
                        return await stopped(ending)
                    job.homed = False
                    continue
                if hot := [step for step in plan.steps if step.action == "craft" and knowledge.recipes.get(step.product, {}).get("smelt")]:
                    if (raw := hot[0].inputs[0][0]) in knowledge.wood and (logs := sum(n for name, n in plan.gather.items() if name in knowledge.wood)):
                        # Wood to burn comes first. His own trees before any others.
                        if trunks() and "$log" not in job.barren:
                            if ending := await cut_ours(logs):
                                return ending
                            if sum(totals(body["inventory"]).get(n, 0) for n in knowledge.wood) <= sum(carried.get(n, 0) for n in knowledge.wood):
                                job.barren.add("$log")  # Those are not his, or not grown yet.
                        elif own:
                            raise blocked("trees_young")  # Not worth a walk to a forest.
                        else:
                            await part(raw, min(knowledge.policy["objective_max"], carried.get(raw, 0)+min(8, logs)))
                        job.homed = False
                        continue
                    await smelt(hot, next((at for at in ovens() if at not in fires()), furnace))
                    continue
                try:
                    await part(plan.product, job.quantity)
                except TaskBlocked as exc:
                    if "log" not in str(exc) or job.trees >= 2:
                        raise
                    # No tree in sight here. Look for one like for anything else.
                    job.trees += 1
                    if trunks():
                        if ending := await cut_ours(4):
                            return ending
                        continue
                    logs = knowledge.tree_logs

                    async def showing():
                        await execute(None, "survey", None)
                        return bool(atlas.find(logs, body["position"], 20))
                    if ending := await explore("$log", "trees", showing, logs):
                        return await stopped(ending)
            raise blocked("attempts")
        except Weary as exc:
            job.trouble = because("not_yet", item=exc)
            await say("weary", item=exc)
        except Nowhere as exc:
            job.trouble = because("not_found", item=exc)
            await say("nowhere", item=exc.args[0], size=exc.size)
        except Interrupted as stop:
            return await stopped(stop.following)
        except Lacking as exc:
            job.trouble = str(exc)
            if own or striving or not await long_for(job.goal, job.quantity):
                return await say("stuck", why=str(exc))
            job.kept = True
        except (TaskBlocked, ValueError) as exc:
            job.trouble = str(exc)
            await say("stuck", why=str(exc))

    async def go_home():
        """Return whether he is home and what ended the walk early. Says why when he cannot get there."""
        rules, site = knowledge.policy["home"], sites.home(config)
        if site is None:
            await say("homeless")
            return False, None
        if underground():
            # The map of the land does not show him the way up.
            try:
                if ending := await climb_out():
                    return False, ending
            except TaskBlocked as exc:
                await say("stuck", why=str(exc))
                return False, None
        if chart.away or gap(tuple(site["position"]), body["position"]) > knowledge.policy["travel"]["hop"]:
            # There may be water between him and home.
            try:
                if ending := await sail_back():
                    return False, ending
            except TaskBlocked as exc:
                await say("stuck", why=str(exc))
                return False, None
        arrived, ending = await go_back(tuple(site["position"]))
        if not arrived and not ending:
            await say("tired" if spent >= stamina() else "lost")
        return arrived, ending

    def perched():
        """Whether he stands on a ledge at the water from which he cannot walk on."""
        x, y, z = (floor(n) for n in body["position"])
        found, queue = {(x, z): y}, [(x, z)]
        while queue and len(found) < knowledge.policy["chart"]["ledge"]:
            a, b = queue.pop()
            for side in ((a+1, b), (a-1, b), (a, b+1), (a, b-1)):
                column = atlas.at(side)
                if not column:
                    return False  # Not seen from close by.
                if side not in found and column[1] in WALKABLE and abs(column[0]-found[a, b]) <= 1:
                    found[side] = column[0]
                    queue.append(side)
        wet = any((atlas.at((a+dx, b+dz)) or (0, ""))[1] == "~" for a, b in found for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        return len(found) < knowledge.policy["chart"]["ledge"] and wet and (x, z) not in ledges

    async def look_far():
        """Look as far as the loaded land reaches. Return the land he stands on."""
        _, events = await execute(None, "survey", dict(view=chart.rules["view"]))
        if not events[-1]["result"].get("afloat") and perched():
            # A little way out on the water, then to a bank with a way on.
            x, z = floor(body["position"][0]), floor(body["position"][2])
            ledges.add((x, z))
            for dx, dz in ((6, 0), (-6, 0), (0, 6), (0, -6), (5, 5), (-5, 5), (5, -5), (-5, -5)):
                if (await execute(None, "cross", dict(to=[x+dx, z+dz])))[0]:
                    await execute(None, "swim", dict(ashore=True, daylightOnly=False))
                    break
            _, events = await execute(None, "survey", dict(view=chart.rules["view"]))
        chart.read(atlas)
        return events[-1]["result"], chart.ground(body["position"])

    async def travel(cell, ground, hops=99, tries=None):
        """Walk over known land to one of its cells, a stretch at a time. Return whether he got there and what ended it early."""
        rules, misses = chart.rules, 0
        tries = tries or rules["misses"]
        for _ in range(hops):
            if spent >= stamina():
                raise Weary("land")
            if ending := disturbed() or (typed or link.waiting) and await attend():
                return False, ending
            route = chart.way(ground, cell)
            ahead = min(len(route)-1, rules["hop"]//4*min(misses+1, 3))
            x, z = point_of(route[ahead])
            order, state, ending = await walk((x, None, z), near=rules["near"], within=rules["hop"]*min(misses+1, 3)+48, legs=90)
            if ending := ending or state != State.SUCCEEDED and disturbed():
                return False, ending
            if order.reason in ("dark", "hurt"):
                raise TaskBlocked(reason(order))
            if state == State.SUCCEEDED and ahead == len(route)-1:
                return True, None
            misses = 0 if state == State.SUCCEEDED else misses+1
            if misses:
                chart.close(route[ahead])
            if misses >= tries or misses and ahead == len(route)-1:
                return False, None
            ground = chart.ground(body["position"])
            if cell not in ground:
                return False, None
        return not misses, None

    async def sail(coast, ground, *, target=None, heading=None, follow=None, daylight=None, homeward=False):
        """Swim out from a coast. Return how the voyage went, or None when he could not start, and what ended it early."""
        rules, dusk = chart.rules, knowledge.policy["shelter"]["dusk"]
        # For the way home less will do: out there he would only get hungrier. The adapter has limits of its own.
        fit = dict(health=10, hunger=8) if homeward else rules
        if body["health"] < rules["health"] or body["hunger"] < rules["hunger"]:
            await eat()
            if body["health"] < fit["health"] or body["hunger"] < fit["hunger"]:
                raise blocked("swim_unfit")
        if link.time > dusk-(daylight or rules["daylight"]):
            raise blocked("too_late")
        if spent > stamina()//2:
            raise Weary("land")  # Never run out of actions in the middle of the water.
        arrived, ending = await travel(coast, ground)
        if ending:
            return None, ending
        await execute(None, "survey", None)
        # Any bank will do when he cannot get to that one. He may stand on a ledge in the water.
        here = floor(body["position"][0]), floor(body["position"][2])
        for place in [*(launches(atlas, point_of(coast))[:3] if arrived else ()), *launches(atlas, here)[:3]]:
            arrived, ending = await go(place, near=.7)
            if ending:
                return None, ending
            if arrived:
                break
        else:
            return None, None
        start = tuple(floor(n) for n in body["position"])

        async def command(action, plan):
            return await execute(None, action, plan)

        async def ended():
            return await attend() if typed or link.waiting else None

        async def tell(reply):
            await say("returning" if reply == "turning" and target else reply)

        voyage = Voyage(command, chart, atlas, start, target=target, heading=heading, ending=ended, tell=tell, follow=follow,
                        late=lambda: link.time > dusk-rules["daylight"]//2)
        outcome = await voyage.execute()
        atlas.flush()
        if outcome == "adrift":
            raise blocked("in_water")
        chart.read(atlas)
        landed = chart.land(body["position"]) or tuple(floor(n)//4 for n in (body["position"][0], body["position"][2]))
        return (outcome, (start[0]//4, start[2]//4), landed), voyage.stopped

    async def get_out():
        """Swim to the nearest land anyone knows of. He may have been signed out in the middle of the water."""
        result, _ = await look_far()
        if not result.get("afloat"):
            return
        async def command(action, plan):
            return await execute(None, action, plan)

        if land := chart.land(body["position"], 60):
            x, z = point_of(land)
            await say("ashore")
            await Voyage(command, chart, atlas, (x, 0, z), target=land).execute()
            result, _ = await look_far()
        if result.get("afloat"):
            raise blocked("in_water")

    async def sail_back():
        """Cross the water to the land where home is. Return what ended it early."""
        site = sites.home(config)
        failed, missed = 0, []
        while site or chart.away:
            _, ground = await look_far()
            homeland = chart.ground(site["position"] if site else point_of(chart.away[0][0]))
            if not homeland and not chart.away:
                return None
            if not ground:
                raise blocked("mine_unknown" if shaft() and body["position"][1] < mine.entrance[1]-8 else "water_unknown")
            if not homeland.keys().isdisjoint(ground):
                chart.away.clear()
                chart.save()
                return None
            # The shortest known crossing first, then the way he came.
            route = chart.homeward(ground, homeland, missed)
            if chart.away and (failed % 2 or not route):
                launch, landing = map(tuple, chart.away[-1])
                route = landing if landing in ground else next(iter(ground)), launch
            if not route:
                raise blocked("mine_unknown" if shaft() and body["position"][1] < mine.entrance[1]-8 else "water_unknown")
            await say("returning")
            outcome, ending = await sail(route[0], ground, target=route[1], homeward=True)
            if ending:
                return ending
            if outcome is None or outcome[0] == "back":
                failed += 1
                missed.append(route[1])
                if failed >= 6:
                    raise blocked("water_back")
        return None

    async def explore_land(job):
        """The explorers send him along the edge of the chart, then over the water, until nothing is left within reach."""
        site, rules, side = sites.home(config), chart.rules, job.heading
        origin = tuple(site["position"]) if site else job.start
        misses = Counter()
        chart.shut.clear()  # Where he got no further on an earlier walk, he may have started from somewhere else.
        if site:
            begin_work()

        async def turn_back(reply):
            """Go home from a trip of his own, and stay there for a while. Return what ended it early."""
            diary.rest("outing", knowledge.policy["initiative"]["rest_minutes"])
            await say(reply)
            ending = await attend("own")  # The way home may be long, so it gets actions of its own.
            if not ending:
                _, ending = await go_home()
            return await stopped(ending) if ending else None

        async def announce(reply, direction, **values):
            if job.told != (reply, direction):
                job.told = reply, direction
                await say(reply, by=guides[direction], direction=direction, **values)

        try:
            while True:
                if ending := disturbed() or (typed or link.waiting) and await attend():
                    return await stopped(ending)
                if job.edge and time_up():
                    # There is work at home as well. However far the way was, he has charted something before he turns back.
                    job.finished = True
                    return await turn_back("seen_enough")
                if spent >= stamina():
                    raise Weary("land")
                result, ground = await look_far()
                if result.get("afloat"):
                    await get_out()
                    continue
                if food.hungry(body, diet) and not await eat() and body["hunger"] <= diet["eat_below"]:
                    # Further out he would only get weaker, until he cannot walk back.
                    await say("famished")
                    arrived, ending = await go_home()
                    if ending:
                        return await stopped(ending)
                    raise blocked("explore_hungry")
                if not ground:
                    raise blocked("landless")
                here = body["position"][0], body["position"][2]
                if job.swum:
                    if chart.away and (ending := await sail_back()):
                        return await stopped(ending)
                    await say("swum")
                    job.finished = True
                    return None
                # The walk to the coast counts as well, or he crosses the whole land for one short swim after the other.
                found = chart.soonest(ground, body["position"], origin) if job.sea or side is None else chart.across(ground, origin, side)
                if edge := not job.sea and (chart.frontier(ground, origin, heading=side) or not found and chart.frontier(ground, origin, True, side)):
                    chunk, cell = edge
                    x, z = point_of(cell)
                    if gap((x, body["position"][1], z), body["position"]) <= 16*(rules["view"]-2) or misses[chunk] >= rules["misses"]:
                        chart.skip(chunk)  # It should have come into view by now.
                        continue
                    await announce("charting", bearing((origin[0], origin[2]), (x, z)))
                    arrived, ending = await travel(cell, ground, hops=1)
                    if ending:
                        return await stopped(ending)
                    misses[chunk] += 1 if not arrived else 0
                    job.edge = job.edge or gap((x, body["position"][1], z), body["position"]) <= 16*rules["view"]
                    continue
                if side is None and not job.sea and job.charted != chart.size(ground):
                    job.charted = chart.size(ground)
                    await say("charted", by=planner, **dict(zip("xz", chart.size(ground))))
                if found:
                    coast, target, size = found
                    await announce("sighted_land", bearing(here, point_of(target)), size=size)
                    outcome, ending = await sail(coast, ground, target=target)
                    if outcome is None or outcome[0] == "back":
                        if not ending:
                            chart.reached(target)
                elif chart.away and not job.sea:
                    if ending := await sail_back():
                        return await stopped(ending)
                    continue
                elif option := chart.outward(ground, here, side):
                    heading, coast = option
                    await announce("sailing", heading, size=rules["out"])
                    outcome, ending = await sail(coast, ground, heading=heading)
                    if not ending:
                        chart.headings.add(heading)
                        chart.save()
                elif await roam_further(ground, origin, side, job.sea):
                    continue
                else:
                    await (say("beyond", by=planner) if side is None else say("charted_side", by=guides[side], direction=side))
                    if side is None:
                        diary.missed("explore", knowledge.policy["initiative"]["full_minutes"])  # Caesar need not send him again soon.
                    job.finished = job.nowhere = True
                    return None
                job.swum = job.sea and outcome is not None
                job.edge = True
                if outcome and outcome[0] == "landed":
                    chart.away.append((outcome[1], outcome[2]))
                    chart.reached(outcome[1])  # From over there, the land he left is no discovery.
                    chart.reached(outcome[2])
                    job.told = None
                    await say("landfall")
                if ending:
                    return await stopped(ending)
        except Weary:
            job.trouble = because("unfinished")
            job.patient = True
            if own and site:
                return await turn_back("charting_on")
            await say("charting_on")
        except TaskBlocked as exc:
            job.trouble, job.patient = str(exc), getattr(exc, "reason", None) == "too_late"
            await say("stuck", why=str(exc))

    async def look_in_chests():
        """The owner says something is there. Return what ended it early, and an order that is now ready."""
        await say("checking")
        if ending := await check_chests(0):
            return ending, None
        for entry in assignments.items:
            if entry["kind"] == "make" and entry["state"] == "open":
                with contextlib.suppress(KeyError, ValueError):
                    plan = decide(entry["goal"], entry["quantity"], totals(body["inventory"]), at_hand(), {}, advisor, {"furnace", "crafting_table"})
                    if not plan.missing:
                        return None, entry
        for hope in hopes.items:
            if discovery.missing(hope["goal"], hope["quantity"], totals(body["inventory"]), at_hand(), advisor) == {}:
                return None, assignments.open("make", hope["goal"], hope["quantity"])
        return None, None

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
        rules, item, name = knowledge.policy["loose"], errand.item, spoken(errand.item)
        tried, misses, ore = set(), 0, knowledge.ore(item)
        command = guarded(lambda: None)

        async def visible():
            if ore:
                passed, _ = await command("survey", None)
                return [p for p in atlas.find({ore}, body["position"], 24) if p in atlas.fresh] if passed else []
            passed, events = await command("resources", dict(seek=item))
            if not passed:
                raise blocked("lost_sight", item=name)
            return [tuple(p) for p in events[-1]["result"]["seen"]]

        async def showing():
            return any(p not in tried for p in await visible())

        for _ in range(rules["rounds"]):
            if errand.missing(body) <= 0:
                return None
            if ore and not any(totals(body["inventory"]).get(t) for t in knowledge.tools[knowledge.gather[item]["tool"]]):
                await part(knowledge.policy["tool_preference"][knowledge.gather[item]["tool"]][0], 1)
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
            spot = next((p for p in await visible() if p not in tried), None)
            if spot:
                tried.add(spot)
                # Stand beside the block. Loose blocks are dug from the level of their top.
                _, ending = await go((spot[0], spot[1]+(0 if ore else 1), spot[2]), near=1.3)
                if ending:
                    return ending
                continue
            if ending := await explore(item, name, showing, {ore or item}):
                return ending
        raise blocked("too_long", item=name)

    async def forage(errand, roam=True):
        """Cut wild plants until enough has fallen from them. Return what ended it early. Without `roam` he stays on the map near by."""
        item, label = errand.item, spoken(errand.name)
        rules, base = knowledge.policy["farm"], body["position"]
        tried, refused, fetched, visited = set(), set(), set(), []

        async def look():
            passed, events = await execute(None, "survey", dict(forage=item))
            result = events[-1]["result"] if passed else {}
            return ([p for p in map(tuple, result.get("plants", ())) if p not in tried],
                    [tuple(floor(n) for n in d["position"]) for d in result.get("drops", ())])

        async def showing():
            return bool((await look())[0])

        while errand.missing(body) > 0:
            if ending := disturbed() or (typed or link.waiting) and await attend():
                return ending
            if spent >= stamina():
                raise Weary(label)
            plants, drops = await look()
            if drop := min((d for d in drops if d not in fetched), key=lambda d: gap(d, body["position"]), default=None):
                fetched.add(drop)
                _, ending = await go(drop, near=.9)
                if ending:
                    return ending
                continue
            if spot := stand(plants, atlas, body["position"], refused):
                place, targets = spot
                arrived, ending = await go(place, near=.7)
                if ending:
                    return ending
                if arrived:
                    await execute(None, "forage", dict(item=item, targets=[list(p) for p in targets]))
                    tried.update(targets)
                else:
                    refused.add(place)
                continue
            # The map shows where plants grow, though not which.
            if place := meadow(atlas, body["position"], rules["range"], visited):
                visited.append(place)
                if gap(place, base) <= rules["range"] or roam:
                    _, _, ending = await walk((place[0], None, place[2]), near=4, within=int(rules["range"])*2, legs=90)
                    if ending:
                        return ending
                continue
            if not roam:
                return None
            if ending := await explore(item, label, showing, {item}):
                return ending
        return None

    async def deliver(errand):
        """Take the gathered material home and put it in a chest there."""
        site = sites.home(config)
        if site is None:
            return await say("holding", item=errand.label(errand.gained(body)))
        arrived, ending = await go_home()
        if not arrived:
            return await stopped(ending)
        await execute(None, "survey", None)
        label = errand.label(errand.gained(body))
        if ending := await stow(tuple(site["position"]), lambda: errand.gained(body)):
            return await stopped(ending)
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
                if errand.hunted:
                    await arm()
                    if ending := await hunt(tuple(sorted(errand.members)), Enough(lambda: errand.missing(body) <= 0)):
                        return await stopped(ending)
                elif knowledge.gather.get(errand.item, {}).get("rule") == "forage":
                    if ending := await forage(errand):
                        return await stopped(ending)
                elif knowledge.gather.get(errand.item, {}).get("rule") == "raised" or knowledge.ore(errand.item):
                    if mineable(errand, errand.item):
                        ending, found = await dig_for(errand, errand.item, errand.missing(body))
                        if found:
                            # It is in the chest already. Some of it is a good start, and he goes again later.
                            errand.quantity, errand.before = errand.quantity-found, errand.held(body)
                            errand.finished = errand.missing(body) <= 0
                            errand.patient = not errand.finished
                        if ending or found:
                            return ending
                    if ending := await gather_loose(errand):
                        return await stopped(ending)
                elif errand.item == "$log" and (ending := await cut_ours(errand.missing(body))):
                    return ending
                elif errand.missing(body) > 0:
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
                await (say("weary", item=exc) if isinstance(exc, Weary) else
                       say("nowhere", item=exc.args[0], size=exc.size) if isinstance(exc, Nowhere) else say("stuck", why=exc))
                errand.trouble = str(exc)
                if not errand.gained(body):
                    return None
        errand.finished = errand.missing(body) <= 0
        return await deliver(errand) if errand.gained(body) else None

    async def farm(job):
        """Cut what is ripe, plant again, pick up what fell and put it in a chest at home. Return what ended it early."""
        rules, site = knowledge.policy["farm"], sites.home(config)
        if site is None:
            job.finished = True
            return await say("homeless")
        home, brought = tuple(site["position"]), 0
        if job.every and not job.told:
            await say("farming", item="farm")
            # What had to wait longest comes first. One round may not be enough for all.
            # Before that comes what somebody else has left undone.
            undone = {name for w in sites.kept(config, "work") if w["kind"] == "farm" and half_done("farm") for name in w["left"]}
            job.crops.sort(key=lambda name: (name not in undone, diary.last.get("crop "+name, datetime.min.replace(tzinfo=timezone.utc))))
            note_work("farm", left=job.crops)
        try:
            while job.crops:
                if claims.take("crop-"+job.crops[0]):
                    try:
                        if job.every:
                            diary.did("crop "+job.crops[0])
                        for base, reach in grounds(job.crops[0], home, rules["range"]):
                            brought, job.cut, job.planted = brought+job.cut, 0, 0
                            if ending := await tend(job, job.crops[0], base, dict(rules, range=reach)):
                                return await stopped(ending)
                    finally:
                        claims.free("crop-"+job.crops[0])
                else:
                    job.found = True  # Another agent is at this crop. He looks after the others.
                    if not job.every:
                        await say("claimed", item=spoken(job.crops[0]))
                job.crops.pop(0)
                brought += job.cut
                job.cut = job.planted = 0
                job.told = False
            if job.every and not job.found:
                await say("fieldless", item="crops")
        except Interrupted as stop:
            return await stopped(stop.following)
        except Sated as exc:
            if job.cut or job.planted:
                await say("farmed", item=exc, n=job.cut, size=job.planted)
            await say("enough", item=exc)
        except TaskBlocked as exc:
            job.trouble = str(exc)
            await (say("farmed", item=exc, n=job.cut, size=job.planted) if isinstance(exc, Weary) and job.cut else
                   say("weary", item=exc) if isinstance(exc, Weary) else say("stuck", why=exc))
        # A round that brought something in was a good one. The next begins with what was left out.
        job.finished = not job.crops or job.every and brought+job.cut > 0
        if job.every:
            note_work("farm", 0 if job.crops else knowledge.policy["initiative"]["every_minutes"], job.crops)
        crops = knowledge.mechanics["crops"]
        yields = {*crops, *(crop["seed"] for crop in crops.values() if "seed" in crop)}

        def held():
            return {name: n for name, n in totals(body["inventory"]).items() if name in yields}

        return await put_away(home, held) if held() else None

    async def chests_free():
        """Have the chests to himself. For an order he waits until the other one is done with them. Return whether he has them, and what ended the wait."""
        if claims.take("chests"):
            return True, None
        if not own:
            await say("awaiting")
            until = monotonic()+knowledge.policy["chests"]["patience"]
            while monotonic() < until:
                if ending := disturbed() or await attend():
                    return False, ending
                await asyncio.sleep(knowledge.policy["mine"]["wait"])
                if claims.take("chests"):
                    return True, None
        await say("claimed", item="chests")
        return False, None

    async def put_away(home, held):
        """Go home and store what `held` names. Return what ended it early."""
        cargo = held()
        arrived, ending = await go_home()
        if not arrived:
            return await stopped(ending)
        await execute(None, "survey", None)
        if ending := await stow(home, held):
            return await stopped(ending)
        if stored_now := dict(Counter(cargo)-Counter(held())):
            await say("returned", items=listed(stored_now))
        if left := held():
            await say("chestless", item=listed(left))

    async def make_room(goal):
        """Empty a full bag into the chests at home before a job, if he is near them. Return what ended it early."""
        site, rules = sites.home(config), knowledge.policy["home"]
        if site is None or body.get("room", rules["room"]) >= rules["room"] or gap(site["position"], body["position"]) > rules["near"]:
            return None
        kept = {goal, *(knowledge.members(goal) if goal else ())}

        def held():
            return {n: count for n, count in surplus(totals(body["inventory"]), knowledge).items() if n not in kept}

        if not (cargo := held()):
            return None
        try:
            arrived, ending = await go_home()
            if not arrived:
                return ending  # Without a way home he starts the job as he is.
            await execute(None, "survey", None)
            if ending := await stow(tuple(site["position"]), held):
                return ending
        except Interrupted as stop:
            return stop.following
        except TaskBlocked:
            return None
        if put := dict(Counter(cargo)-Counter(held())):
            await say("returned", items=listed(put))
        return None

    async def tidy():
        """Store what he carries and does not need on him."""
        site = sites.home(config)
        if site is None:
            return await say("homeless")

        def held():
            return surplus(totals(body["inventory"]), knowledge)

        return await put_away(tuple(site["position"]), held) if held() else await say("tidied")

    async def deposit(item):
        """Store one thing he carries, also what he would keep on him."""
        site = sites.home(config)
        if site is None:
            return await say("homeless")

        def held():
            return {name: n for name, n in totals(body["inventory"]).items() if name in knowledge.members(item)}

        return await put_away(tuple(site["position"]), held) if held() else await say("handless", item=spoken(item))

    def note_work(kind, minutes=0, left=()):
        """Write down for all agents that this work was seen to, how long it can wait now, and what is left of it."""
        now = datetime.now(timezone.utc)
        entry = dict(kind=kind, by=requests["name"], at=now.isoformat(timespec="seconds"), until=(now+timedelta(minutes=minutes)).isoformat(timespec="seconds"), left=list(left))
        sites.change(config, "work", lambda known: [*(w for w in known if w["kind"] != kind), entry])

    def seen_to():
        """The kinds of work that somebody is at or has just done, on his own or by order."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {w["kind"] for w in sites.kept(config, "work") if w["until"] > now} | ({"farm"} if claims.others("crop-") else set()) | ({"trees"} if claims.taken("grove") else set())

    def half_done(kind):
        """Whether somebody began this work lately and left some of it."""
        since = (datetime.now(timezone.utc)-timedelta(minutes=knowledge.policy["initiative"]["full_minutes"])).isoformat(timespec="seconds")
        return any(w["kind"] == kind and w["left"] and w["at"] > since for w in sites.kept(config, "work"))

    def weighed(options):
        """The same work in the order he would choose it, by what speaks for and against each piece. Keeps the reasons."""
        scales.clear()
        if not options or knowledge.policy["deciding"]["mode"] == "turns":
            return options
        everything, left = owned(bases(), totals(body["inventory"])), (knowledge.policy["shelter"]["dusk"]-link.time)/1200
        ores = sought() if any(idea.kind == "mine" for idea in options) else ()
        hurry, others = ranked(options, ores, knowledge, diary, wealth(), sum(everything[name] for name in knowledge.policy["food"]["eat"]), fed(everything, knowledge),
                               health=body.get("health"), daylight=max(0, left))
        scales.extend(others)
        return [*hurry, *(w.option for w in others)]

    def decided(idea, number):
        """Write down what he chose, what else there was, and what spoke for each. What came of it follows under the same number."""
        row = next((w for w in scales if w.option == idea), None)
        if row is None:
            return ""  # It could not wait, so there was nothing to choose.
        words = knowledge.policy["deciding"]["words"][row.reason()]
        print(f"  {requests['name']} chose {advice.name(idea)}, because {words}: " + ", ".join(f"{advice.name(w.option)} {w.score:.1f}" for w in scales[:5]), flush=True)
        remember(dict(id=number, chose=advice.name(idea), why=row.reason(), weighed={advice.name(w.option): {k: round(n, 2) for k, n in w.parts.items()} for w in scales}), "decisions.jsonl")
        return words

    def consider():
        """What would be useful now, best first. Only from what is known already."""
        if (site := sites.home(config)) is None:
            return []
        home, carried, stock = tuple(site["position"]), totals(body["inventory"]), at_hand()
        crops = knowledge.mechanics["crops"].values()
        if not underground():
            leave_mine()
            mine.refresh()
        grown = {crop[key] for crop in crops for key in ("block", "soil") if key in crop}

        def craft(name, count):
            """Whether we have it all, except for wood."""
            try:
                plan = decide(name, count, carried, stock, {}, advisor)
            except (KeyError, ValueError):
                return False
            if plan.gather and any(i["item"] == "$log" for i in knowledge.recipes.get(name, {}).get("inputs", ())) and not trunks():
                return False  # Logs only to burn them: from the chest or his own trees, but no search for a forest.
            return not plan.hunt and set(plan.gather) <= set(knowledge.tree_logs)

        # He goes down by himself once he has come back safely from a trip he was sent on.
        ore = shortage(wealth(), knowledge.policy["mine"], sought()) if shaft() and mine.trips and not all(claims.taken(place) for place in crew()) and (
            carried.get(knowledge.policy["mine"]["pickaxe"]) or stock.get(knowledge.policy["mine"]["pickaxe"]) or craft(knowledge.policy["mine"]["pickaxe"], 1)) else None
        done = seen_to()
        farms = any(atlas.find(grown, at, reach) for at, reach in ((home, knowledge.policy["farm"]["range"]), *((at, knowledge.policy["satellites"]["radius"]) for at, _ in satellites("farm"))))
        return weighed([idea for idea in ideas(carried, stock, farms, knowledge, diary, craft, ore, mine.held(),
                                       (to_press() or (None,))[0], (to_sort() or (None,))[0], bool(satellites("trees") and trunks()), to_smelt(least=knowledge.policy["smelting"]["least"])) if idea.kind not in done and (idea.kind == "farm" or not starving()) and not (idea.kind == "explore" and diary.rests("outing"))])

    async def ask_first(names):
        """Tools he could make, but not without using up what there is. He asks once a day, and an order is the answer."""
        carried, stock = totals(body["inventory"]), at_hand()
        for name in names:
            if not carried.get(name) and not stock.get(name) and makes(name, 1) and not makes(name, knowledge.policy["initiative"]["enough"]) and not diary.rests("ask "+name):
                diary.rest("ask "+name, knowledge.policy["initiative"]["ask_minutes"])
                await say("may_make", by=planner, item=spoken(name))

    def makes(item, quantity):
        """Whether so many can be made from what he has and what is at home, without looking for anything."""
        with contextlib.suppress(KeyError, ValueError):
            plan = decide(item, quantity, totals(body["inventory"]), at_hand(), {}, advisor, {"crafting_table"})
            return not plan.missing and not plan.gather and not plan.hunt
        return False

    def idea_label(idea):
        return plural(idea.goal.removeprefix("$"), 2).removeprefix("2 ") if idea.kind == "stock" else spoken(idea.goal)

    def remember(entry, name="advice.jsonl"):
        """What the model would have done, what the rules did and what came of it, to compare them later."""
        path = folder / name
        with contextlib.suppress(OSError):
            if not path.exists():
                path.touch(mode=0o600)
            state.append(path, json.dumps(dict(timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"), world=config["world"], agent=requests["name"], **entry)))

    def seek_advice(options):
        """Ask the model what it would do. He does not wait for it, and it changes nothing. Return the number of the question, if there was one."""
        everything = owned(bases(), totals(body["inventory"]))
        if model is None or pressing_job(options[0], fed(everything, knowledge), knowledge):
            return None
        jobs = advice.choices(options, knowledge)
        if len(jobs) < 2:
            return None
        rules, number = knowledge.policy["advice"], uuid4().hex[:12]
        sky = "a thunderstorm, monsters outside" if link.storm else "night, monsters outside" if dark() else "day"
        text = advice.question(jobs, knowledge, wealth(), {base.name: base.held() for base in bases()[1:]},
                               diary.results, diary.misses, sky, body.get("room", 0))

        async def consult():
            entry = dict(id=number, rules=advice.name(options[0]), jobs=list(jobs), question=text)
            try:
                answer = await inference_core.choose(model, rules["system"].replace("{name}", requests["name"]), text, list(jobs))
            except inference_core.Unavailable as why:
                return remember(entry | dict(failed=str(why)))
            remember(entry | dict(model=answer.model, choice=answer.choice, reason=answer.reason, seconds=answer.seconds))
            print(f"  the model would choose: {answer.choice}. {answer.reason}", flush=True)

        task = asyncio.create_task(consult())
        advising.add(task)
        task.add_done_callback(advising.discard)
        return number

    async def provide():
        """See to it that he always has enough blocks on him to close himself in at night. Return what ended it early."""
        site, stock = sites.home(config), at_hand()
        lack = knowledge.policy["shelter"]["blocks"]-sum(fillers(totals(body["inventory"]), knowledge).values())
        if site is None or lack <= 0 or underground() or gap(site["position"], body["position"]) > knowledge.policy["home"]["near"]:
            return None
        for name in ("dirt", "cobblestone"):
            if stock.get(name, 0) >= lack:
                with contextlib.suppress(TaskBlocked):
                    return await withdraw({name: lack})
        return None

    def look_up():
        """Take up exploring again when Caesar would let him go further now than when he gave up. Once for each step, or he would never rest."""
        if (far := ranges.next("explore", graded())) and far not in looked_up:
            looked_up.add(far)
            diary.forget("explore")
            goals.forget("discover")

    def aims():
        """The kinds of goals he may have, the dearest first. What he was asked for and could not make goes before his own."""
        return [*(["wish"] if hopes.items else []), *knowledge.policy["goals"]["order"]]

    hardened = {}  # Where he has made obsidian since he signed in, and how much. The map of the land learns of it later.

    def banks(x, z, reach=48):
        """Where he can stand beside water, as the map of the land has it."""
        found = []
        for dx in range(-reach, reach+1):
            for dz in range(-reach, reach+1):
                if (atlas.at((x+dx, z+dz)) or (0, ""))[1] == "~":
                    found += [(x+dx+a, ground[0], z+dz+b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))
                              if (ground := atlas.at((x+dx+a, z+dz+b))) and ground[1] == "."]
        return sorted(set(found), key=lambda p: (gap(p, body["position"]), p))

    def sources():
        """Where he knows lava, obsidian and water, each with about how much there is, the nearest first."""
        rules, home = knowledge.policy["means"], tuple(sites.home(config)["position"])
        known = {name: clusters(atlas.amounts(name, home, rules["range"])) for name in ("lava", "obsidian")}
        known["lava"] = [(at, n) for at, n in known["lava"] if n >= rules["least"]]
        known["obsidian"] = [*hardened.items(), *(e for e in known["obsidian"] if all(gap(e[0], at) > 24 for at in hardened))]
        shore = banks(home[0], home[2])
        gates = sites.kept(config, "portals")
        known["obsidian"] = [e for e in known["obsidian"] if all(gap(e[0], p["base"]) > 8 for p in gates)]  # His own frames stay.
        return known | dict(water=[(shore[0], 99)] if shore else [], portal_frame=[(tuple(p["base"]), 1) for p in gates if p["state"] == "built"],
                            nether_portal=[(tuple(p["base"]), 1) for p in gates if p["state"] == "lit"])

    async def recall_land():
        """Read all he knows of the land, in portions, so that the connection does not wait for him too long."""
        began = monotonic()
        for key in atlas.unread():
            atlas.load(key)
            if monotonic()-began > 1:
                await execute(None, "survey", None)
                began = monotonic()

    def chain(goal, quantity):
        """The way he would get to something nobody has a recipe for, or None."""
        if not sites.home(config):
            return None
        places, barred = sources(), {(skill, None) for skill, at in hopes.barred() if at is None}
        barred |= {(skill, at) for skill, where in hopes.barred() if where for known in [*places.values(), [(tuple(sites.home(config)["position"]), 1)]] for at, _ in known if gap(at, where) <= 24}
        everything = Counter(totals(body["inventory"]))+Counter(at_hand())+Counter(body.get("worn") or ())
        # What is in a frame he has begun counts as well. He goes on with that one.
        everything["obsidian"] += sum(10-p["missing"] for p in sites.kept(config, "portals") if p["state"] == "begun")
        return Means(advisor, tuple(sites.home(config)["position"]), barred, digs_for).plan(goal, quantity+everything[goal], everything, body["position"], places)

    def in_words(deed):
        return knowledge.policy["means"]["words"][deed.skill].replace("{item}", plural(deed.what, deed.n) if deed.n > 1 else spoken(deed.what))

    def toward_wishes():
        """What he can do next for the things he was asked for. What comes after something he cannot do yet is left out."""
        able, found = knowledge.policy["means"]["able"], []
        for hope in hopes.items:
            # Without a way to all of it he does what he can, and waits for the rest.
            loose = [Deed("make", item, n) for item, n in discovery.steps(hope, totals(body["inventory"]), at_hand(), advisor)]
            deeds = scheme.deeds if (scheme := chain(hope["goal"], hope["quantity"])) else loose
            for deed, after in zip(deeds, (*deeds[1:], None)):
                # He goes to the other world only for what he knows how to find there. That is one trip, so the finding is no deed of its own.
                if deed.skill not in able or deed.skill == "enter" and not (after and after.skill == "fetch" and after.what in knowledge.policy["means"]["beyond"]["ores"]):
                    break
                if deed.skill == "fetch":
                    continue
                found.append((deed, hope, scheme))
        return found

    def too_late(deed):
        """Whether it would be night before he is there and done."""
        rules = knowledge.policy["means"]
        far = gap(deed.at, body["position"]) if deed.at else 0
        if deed.skill == "enter":
            return link.time + rules["beyond"]["minutes"]*1200 > knowledge.policy["shelter"]["dusk"]
        return deed.skill not in ("make", "dig") and far > 32 and link.time + rules["pace"]*far + rules["work"] > knowledge.policy["shelter"]["dusk"]

    def tomorrow():
        """Minutes until the morning."""
        return ceil((24000-link.time)/1200)+1

    async def journey(place, near):
        """Walk over known land to a place far off, or close to it. Raises when he cannot get there."""
        if hypot(place[0]-body["position"][0], place[2]-body["position"][2]) <= near:
            return
        await attend("own")  # The way is long, so it gets actions of its own.
        _, ground = await look_far()
        options = sorted(((hypot(x-place[0], z-place[2]), cell) for cell in ground for x, z in [point_of(cell)]), key=lambda o: o[0])
        if not options or options[0][0] > near+16:
            raise blocked("unreached")
        arrived, ending = await travel(options[0][1], ground)
        if ending:
            raise Interrupted(ending)
        if not arrived and hypot(place[0]-body["position"][0], place[2]-body["position"][2]) > near+16:
            raise blocked("unreached")

    async def look_at_lava():
        passed, events = await execute(None, "survey", dict(lava=True))
        if not passed:
            raise Interrupted(disturbed() or "stop")
        return events[-1]["result"]["lava"]

    async def work_at(place, wanted):
        """Look at a place from several sides, until what he came for can be done. Return what he sees then."""
        tried = []
        await journey(place, 12)
        while True:
            if ending := disturbed() or (typed or link.waiting) and await attend():
                raise Interrupted(ending)
            view = await look_at_lava()
            if view[wanted]:
                return view
            tried.append(tuple(body["position"]))
            # Flowing lava that comes from nowhere near needs no second look.
            if len(tried) >= knowledge.policy["means"]["tries"] or not (view["still"] or view["obsidian"]):
                raise blocked("useless_place", item="lava" if wanted == "pours" else "obsidian")
            _, ground = await look_far()
            sides = [(gap(at, tried[-1]), at) for cell in ground for x, z in [point_of(cell)] for at in [(x, body["position"][1], z)]
                     if hypot(x-place[0], z-place[2]) <= 24 and all(hypot(x-t[0], z-t[2]) >= 9 for t in tried)]
            if not sides:
                raise blocked("useless_place", item="lava" if wanted == "pours" else "obsidian")
            (x, _, z) = min(sides)[1]
            _, _, ending = await walk((x, None, z), near=4, within=64, legs=40)
            if ending:
                raise Interrupted(ending)

    async def gear_up(scheme):
        """Take out of the chests what the way needs, and something to eat."""
        rules, stock = knowledge.policy["means"], at_hand()
        carried = Counter(totals(body["inventory"]))+Counter(body.get("worn") or ())
        wanted = pack(scheme, rules["able"], stock, carried)
        meal = food.choice(stock, diet)
        if meal and sum(n for name, n in carried.items() if name in knowledge.mechanics["foods"]) < rules["food"]:
            wanted[meal] = min(rules["food"], stock[meal])
        if wanted and (ending := await withdraw(wanted)):
            raise Interrupted(ending)

    def keep_portal(gate, **change):
        sites.change(config, "portals", lambda known: [*(p for p in known if p["base"] != gate["base"]), {**gate, **change}])

    async def stand_before(gate):
        """Go to the place before a portal from which he works on it."""
        arrived, ending = await go(tuple(gate["stand"]), near=.4)
        if ending:
            raise Interrupted(ending)
        if not arrived:
            raise blocked("unreached")

    async def frame_portal(home):
        """Choose a place for a portal near home, by himself, and put up the frame there."""
        rules, farms = knowledge.policy["means"]["portal"], [at for kind in ("farm", "trees", "closet") for at, _ in satellites(kind)]
        gate = next((p for p in sites.kept(config, "portals") if p["state"] == "begun"), None)

        def good(spot):
            """Not in front of the door, in a field or at the mine, and close enough to carry things there."""
            at = spot["base"]
            return (rules["near"] <= gap(at, home) <= rules["far"] and all(gap(at, f) >= knowledge.policy["satellites"]["radius"]+rules["farms"] for f in farms)
                    and not (shaft() and gap(at, shaft()) < rules["near"]) and not any(gap(at, c) < rules["farms"] for c in nearby_memory(config, known_containers)))
        tours = circuit(home, rules["near"]+8, body["position"])
        while gate is None:
            passed, events = await execute(None, "survey", dict(portals=True))
            options = [s for s in events[-1]["result"].get("portals", ()) if good(s)] if passed else []
            if options:
                spot = min(options, key=lambda s: (gap(s["base"], home), s["base"]))
                gate = dict(base=spot["base"], way=spot["way"], stand=spot["stand"], missing=10, state="begun")
            elif not tours:
                raise blocked("portal_placeless")
            else:
                x, z = tours.pop(0)
                _, _, ending = await walk((x, None, z), near=5, within=rules["far"]*2, legs=60)
                if ending:
                    raise Interrupted(ending)
        await say("framing", **dict(zip("xyz", gate["base"])))
        await stand_before(gate)
        passed, events = await execute(None, "frame", dict(base=gate["base"], way=gate["way"]))
        left = events[-1]["result"]["framed"]["missing"] if passed else gate["missing"]
        if left < 10:
            keep_portal(gate, missing=left, state="begun" if left else "built")
        if left:
            raise Interrupted(disturbed()) if disturbed() else blocked("unframed")
        await say("framed")

    async def settle_down():
        """Over there: fight what comes close and can be beaten, and eat. Return whether there is peace."""
        rules = knowledge.policy["means"]["beyond"]
        for _ in range(rules["tries"]):
            near = [t for t in link.threats if t["distance"] <= rules["strike"]]
            foes = sorted({t["name"] for t in near} & set(knowledge.policy["danger"]["fight"]))
            if not foes or body["health"] < rules["bold"]:
                break
            await execute(None, "fight", dict(foes=foes, weapon=weapon(totals(body["inventory"]), knowledge.mechanics["weapons"]), retreat=rules["bold"]-3, patience=40, danger=True))
        if not link.threats and body["hunger"] < food.HEALS:
            await eat()
        return not link.threats

    async def homeward_bound():
        """From the Nether back through the portal, whatever it takes. Return whether he is home."""
        rules, gates = knowledge.policy["means"]["beyond"], sites.kept(config, "portals")
        doors = sorted((tuple(p["beyond"]) for p in gates if p.get("beyond")), key=lambda p: gap(p, body["position"]))
        lame = 0  # Attempts that got him nowhere.
        while abroad() and lame < rules["tries"]:
            await settle_down()
            goal = doors[0] if doors else None
            passed, events = await execute(None, "spy", dict(ore="nether_quartz_ore", back=list(goal or standing())))
            seen = events[-1]["result"].get("spied") or {}
            if goal is None or seen.get("gate") and gap(seen["gate"], body["position"]) < gap(goal, body["position"]):
                if seen.get("gate") and list(goal or ()) != seen["gate"]:
                    doors.insert(0, tuple(seen["gate"]))  # Any portal close by takes him home.
                    lame += 1
                    continue
            if not passed or not (way := seen.get("way") or seen.get("near")):
                lame += 1
                continue
            before = standing()
            if len(way) > 1:
                await execute(None, "bore", dict(path=way, press=True))
            if seen.get("way") and standing() == tuple(way[-1]):
                await execute(None, "through", dict(gate=list(goal)))
            lame = lame+1 if abroad() and standing() == before else 0
        if abroad():
            await say("beyond_lost")
            return False
        await execute(None, "wear", None)  # Gold is for over there.
        return True

    async def get_well(wanted):
        """Eat and wait beside the portal until he is fit for the trip. Return whether he is."""
        if body["health"] < wanted:
            await say("beyond_heal")
        for _ in range(60):
            if body["health"] >= wanted:
                return True
            if ending := disturbed() or (typed or link.waiting) and await attend():
                raise Interrupted(ending)
            if body["hunger"] < food.HEALS and not await eat():
                return False  # Without food he does not get well.
            await execute(None, "listen", dict(seconds=2))
        return body["health"] >= wanted

    async def beyond(gate, item, n):
        """One trip to the Nether and back: for this many of an item, and some more while he is at it."""
        rules = knowledge.policy["means"]["beyond"]
        ore, wanted = rules["ores"][item], max(n, rules["least"])
        count = lambda: totals(body["inventory"]).get(item, 0)
        await stand_before(gate)
        if not await get_well(rules["well"]):
            hopes.bar("enter", None, rules["rest"]/60)
            return
        await execute(None, "wear", dict(gold=True))
        await say("through_going")
        before = count()
        passed, events = await execute(None, "through", dict(gate=gate["base"]))
        if not passed:
            if disturbed():
                raise Interrupted(disturbed())
            if (events[-1]["result"].get("passed") or {}).get("why") == "dark":
                keep_portal(gate, state="built")  # It went out. He lights it again.
                return
            hopes.bar("enter", None)  # Another portal would not help.
            raise blocked("portal_shut")
        if door := events[-1]["result"]["passed"]["gate"]:
            keep_portal(gate, beyond=door)
        await say("beyond_in", item=spoken(item))
        known, been, misses, told, began, why, ending = {}, [], 0, False, monotonic(), None, None
        for _ in range(rules["turns"]):
            if link.threats and not await settle_down():
                why = because("beset")
            elif body["health"] < rules["health"]:
                why = because("wounded")
            elif (typed or link.waiting) and (ending := await attend()):
                why = because("called")  # A monster nudges him as well, and then nobody has said anything.
            elif monotonic()-began > rules["minutes"]*60:
                why = because("overdue")
            elif count()-before >= wanted:
                why = because("enough")
            elif misses >= rules["tries"]:
                why = because("ore_gone")
            if why:
                break
            if body["hunger"] < food.HEALS:
                await eat()
            passed, events = await execute(None, "spy", dict(ore=ore, known=[list(p) for p in known], been=been))
            seen = events[-1]["result"].get("spied") or {}
            known.update({tuple(p): True for p in seen.get("ores", ())})
            if known and not told:
                told = True
                await say("beyond_found", item=spoken(item))
            if not seen.get("way") and count()-before >= n:
                why = because("enough")  # The rest was only while he is at it.
                break
            way = seen.get("way") or seen.get("near")
            if not passed or not way:
                misses += 1
                continue
            if not seen.get("way"):
                been.append(list(standing()))
            if len(way) > 1:
                passed, events = await execute(None, "bore", dict(path=way))
                if standing() != tuple(way[-1]):
                    misses += standing() == tuple(way[0]) and not link.threats
                    continue
            if seen.get("way"):
                had = count()
                await execute(None, "pluck", dict(target=seen["take"]))
                known.pop(tuple(seen["take"]), None)
                misses = 0 if count() > had else misses+1
        why = why or because("overdue")
        await say("beyond_back", why=why)
        if not await homeward_bound():
            raise Interrupted("danger" if link.threats else None)
        ending = await attend("own") or ending  # The way home was long, and may have begun in a new session.
        if why in (because("beset"), because("wounded")):
            hopes.bar("enter", None, rules["rest"]/60)  # Whatever it was may still be there.
            if count()-before < n:
                await say("beyond_later")
        if not (got := count()-before):
            await say("beyond_empty", item=spoken(item))
            if why in (because("ore_gone"), because("overdue")):
                hopes.bar("enter", None)  # Otherwise that says nothing about the place, and he goes again.
                raise blocked("fruitless")
        else:
            await say("beyond_home", items=listed({item: got}))
        if ending:
            raise Interrupted(ending)

    async def do_deed(deed, scheme):
        """One thing on the way to a wish. Raises when it does not work here."""
        count = lambda name: totals(body["inventory"]).get(name, 0)
        home = tuple(sites.home(config)["position"])
        if gap(home, body["position"]) <= knowledge.policy["home"]["range"]:
            await gear_up(scheme)
        if deed.skill == "fill":
            for shore in banks(floor(body["position"][0]), floor(body["position"][2]))[:knowledge.policy["means"]["tries"]]:
                arrived, ending = await go(shore, near=.7)
                if ending:
                    raise Interrupted(ending)
                if arrived and (await execute(None, "lay", dict(step="scoop")))[0] and count("water_bucket"):
                    return
            raise blocked("waterless")
        if deed.skill == "seek":
            async def showing():
                await execute(None, "survey", None)
                return bool(atlas.find({deed.what}, body["position"], 48))
            if ending := await explore(deed.what, spoken(deed.what), showing, {deed.what}):
                raise Interrupted(ending)
            return
        if deed.skill in ("frame", "light", "enter"):
            await take_back()
        if deed.skill == "enter":
            fetch = next(d for d in scheme.deeds if d.skill == "fetch")
            return await beyond(next(p for p in sites.kept(config, "portals") if tuple(p["base"]) == deed.at), fetch.what, fetch.n)
        if deed.skill == "frame":
            return await frame_portal(home)
        if deed.skill == "light":
            gate = next(p for p in sites.kept(config, "portals") if tuple(p["base"]) == deed.at)
            await stand_before(gate)
            if not (await execute(None, "light", dict(base=gate["base"], way=gate["way"])))[0]:
                keep_portal(gate, state="begun")  # Something is wrong with the frame. The next time he looks it over.
                raise blocked("unlit")
            keep_portal(gate, state="lit")
            return await say("portal_lit", **dict(zip("xyz", gate["base"])))
        view = await work_at(deed.at, "pours" if deed.skill == "quench" else "digs")
        if deed.skill == "quench":
            spot = view["pours"][0]
            await say("quenching", **dict(zip("xyz", spot["pour"])))
            if len(spot["path"]) > 1 and not await tread([tuple(p) for p in spot["path"]]):
                raise Interrupted(disturbed()) if disturbed() else blocked("unreached")
            passed, events = await execute(None, "quench", dict(pour=spot["pour"]))
            made = events[-1]["result"]["quenched"]["made"] if passed else 0
            if not made:
                raise Interrupted(disturbed()) if disturbed() else blocked("unquenched")
            hardened[deed.at] = hardened.get(deed.at, 0)+made
            await say("quenched", n=made)
            return
        got, misses, goal = 0, 0, deed.n
        await say("chipping", item=spoken(deed.what))
        while got < goal and misses < knowledge.policy["means"]["tries"]:
            if ending := disturbed() or (typed or link.waiting) and await attend():
                raise Interrupted(ending)
            if not view["digs"]:
                break
            spot, before = view["digs"][min(misses, len(view["digs"])-1)], count(deed.what)
            if len(spot["path"]) < 2 or await tread([tuple(p) for p in spot["path"]]):
                await execute(None, "chip", dict(target=spot["at"]))
            gained = count(deed.what)-before
            got, misses = got+gained, 0 if gained else misses+1
            view = await look_at_lava()
        if deed.at in hardened and got < goal:
            del hardened[deed.at]
        if not got:
            raise blocked("useless_place", item="obsidian")
        await say("chipped", items=listed({deed.what: got}))

    async def take_back():
        """Home again with what he got for a wish."""
        site = sites.home(config)
        if not site or gap(site["position"], body["position"]) <= knowledge.policy["home"]["range"]:
            return
        await attend("own")
        _, ending = await go_home()
        if ending:
            raise Interrupted(ending)

    async def further(left):
        """Do the next thing for a wish. When it does not work, that place is out, and he looks for another way."""
        deed, hope, scheme = left[0]
        if deed.skill in ("make", "dig"):
            await take_back()
            job = Mining(deed.what, deed.n) if deed.skill == "dig" else Campaign(deed.what, deed.n+totals(body["inventory"]).get(deed.what, 0), body["position"])
            await obey(job)
            if deed.what == hope["goal"] and job.finished and hopes.got(hope["goal"]):
                await say("wish_done", item=spoken(hope["goal"]))
            return job.trouble
        try:
            await do_deed(deed, scheme)
        except Weary:
            raise
        except TaskBlocked as exc:
            if dark() or body["health"] < knowledge.policy["mine"]["health"]:
                raise  # That says nothing about the place.
            hopes.bar(deed.skill, deed.at)
            await say("wish_other", why=str(exc))
        if not toward_wishes():
            await take_back()
        return None

    def aspires():
        """Whether there is a goal of his own to work on or to choose."""
        rules = knowledge.policy["goals"]
        return sites.home(config) is not None and any(kind != "discover" or not diary.rests("outing") for kind in ([goals.now["kind"]] if goals.now else goals.open(aims())))

    async def dressed():
        """Put on what armour he carries. Return what he wears."""
        passed, events = await execute(None, "wear", None)
        worn[:] = events[-1]["result"]["worn"] if passed else []
        return list(worn)

    async def lacks(kind):
        """What is left to do for a goal of this kind: a list, empty when there is nothing."""
        if kind == "wish":
            return toward_wishes()
        if kind == "armor":
            on = await dressed()
            missing = [name for name in knowledge.policy["mine"]["armor"] if not any(piece.endswith(name[name.index("_"):]) for piece in on)]
            return missing + ([] if armed(totals(body["inventory"])) else ["iron_sword"])
        if kind == "diamond":
            on, carried = await dressed(), totals(body["inventory"])
            # A pickaxe may wait in a chest for the next trip. The rest he has on him.
            return [name for name in knowledge.policy["goals"]["gear"] if name not in on and not carried.get(name) and not (name.endswith("_pickaxe") and at_hand().get(name))]
        if kind == "chests":
            if closet_spots():
                return []  # The closet took the place of those that are gone.
            site = sites.home(config)
            return ["chest"]*hermione.to_replace(nearby_memory(config, hermione.losses), tuple(site["position"]), knowledge.policy["home"]["radius"], knowledge.policy["goals"]["days"])
        start = goals.now["start"] if goals.now and goals.now["kind"] == kind else None
        return ["land"] if start is None or atlas.extent()[0]-start.get("land", 0) < knowledge.policy["goals"]["land"] else []

    def affords(kind, name):
        """Whether he may make this for himself. Diamonds are rare, so he leaves most of them for others."""
        return makes(name, knowledge.policy["goals"]["plenty"] if kind == "diamond" else 1)

    def on_errand():
        """Whether he is out for something he was asked for, and fit to go on with it."""
        return bool(goals.now and goals.now["kind"] == "wish" and body["health"] >= knowledge.policy["mine"]["health"] and not underground()
                    and (left := toward_wishes()) and left[0][0].skill not in ("make", "dig") and not too_late(left[0][0]))

    def turn(left):
        """What he may make next. Tools go before armor, one after the other, so he saves for the first one that is missing."""
        tools = [name for name in left if name.endswith(("_pickaxe", "_sword"))]
        return tools[:1] or left

    def feasible(kind, left):
        """Whether he can do something about it now."""
        if kind == "wish":
            return not too_late(left[0][0])
        if kind == "armor":
            return any(at_hand().get(name) or makes(name, 1) for name in left) or can_dig()
        if kind == "diamond":
            return any(at_hand().get(name) for name in left) or any(affords(kind, name) for name in turn(left)) or can_dig() and "diamond" in sought()
        return kind != "chests" or makes("chest", 1) or bool(trunks())

    def can_dig():
        """Whether he may go to the mine for iron by himself."""
        return bool("mine" in knowledge.policy["initiative"]["priority"] and not diary.misses.get("mine") and shaft() and mine.trips and not all(claims.taken(place) for place in crew()))

    async def aspire():
        """Choose a goal, the one dearest to him first, and tell why. Return whether there is one."""
        rules = knowledge.policy["goals"]
        for kind in goals.open(aims()):
            if kind == "discover" and diary.rests("outing"):
                continue  # He has just been out.
            # Two of them do not build the same chests.
            if kind == "chests" and not claims.take("goal-chests"):
                continue
            if (left := await lacks(kind)) and feasible(kind, left):
                land, kinds = atlas.extent() if kind == "discover" else (0, ())
                goals.take(kind, dict(land=land, kinds=sorted(kinds)) if kind == "discover" else {})
                await say("aim_"+kind, n=len(left), items=", ".join(in_words(name[0]) if kind == "wish" else spoken(name) for name in left))
                return True
            claims.free("goal-"+kind)
            goals.rest(kind, tomorrow() if kind == "wish" and left else rules["wait_minutes"])
        return False

    async def step(kind, left):
        """One go at the goal. Return what went wrong, if anything. Raises when it cannot be done."""
        async def through(job):
            await obey(job)
            return job.trouble

        if kind == "wish":
            return await further(left)
        if kind == "discover":
            # What can be reached on foot comes first. When all of that is charted, he looks beyond the water.
            job = Mapping(body["position"], sea=bool(diary.misses.get("explore")))
            trouble = await through(job)
            if job.nowhere and job.sea:
                raise blocked("no_land_left", kind=Hopeless)
            return trouble
        if kind == "chests":
            if not makes("chest", 1):
                if not trunks():
                    raise blocked("woodless")
                return await through(Errand("$log", 4, body, knowledge))
            if not await add_chest(tuple(sites.home(config)["position"]), totals(body["inventory"])):
                raise blocked("chest_nowhere")
            await execute(None, "survey", None)
            return None
        ready = next((name for name in left if at_hand().get(name)), None)
        if ready:
            if ending := await withdraw({ready: 1}):
                raise Interrupted(ending)
        elif name := next((name for name in (turn(left) if kind == "diamond" else left) if affords(kind, name)), None):
            return await through(Campaign(name, 1, body["position"]))
        elif can_dig() and (kind == "armor" or "diamond" in sought()):
            return await through(Mining("diamond" if kind == "diamond" else "raw_iron"))
        else:
            raise blocked("diamondless" if kind == "diamond" else "ironless")
        return None

    async def strive():
        """Work on the goal for a while. Return whether he did anything."""
        nonlocal doing, striving
        rules, trouble, progress, hopeless = knowledge.policy["goals"], "", False, False
        if hopes.items:
            await recall_land()
        if goals.now and goals.now["kind"] != "wish" and hopes.items and not goals.rests("wish") and toward_wishes():
            claims.free("goal-"+goals.now["kind"])
            goals.now = None  # What he was asked for goes before what he wants for himself. That he can choose again later.
        if fresh := goals.now is None:
            if not await aspire():
                return False
        kind = goals.now["kind"]
        if kind == "chests" and not claims.take("goal-chests"):
            return False
        striving = True
        doing = rules["names"][kind]
        try:
            left = await lacks(kind)
            if left and kind == "wish" and too_late(left[0][0]):
                goals.drop(tomorrow())
                return False
            if left and not fresh:
                await say("aim_on", item=doing)
            land = atlas.extent()[0] if kind == "discover" else 0
            while left:
                if kind == "wish" and too_late(left[0][0]):
                    await say("wish_tomorrow")
                    goals.drop(tomorrow())
                    return True
                before = len(left)
                try:
                    trouble = await step(kind, left) or ""
                except TaskBlocked as exc:
                    trouble, hopeless = str(exc), isinstance(exc, Hopeless)
                except Interrupted as exc:
                    if await stopped(exc.following) == "come":
                        pressing.append("come")
                    return True
                if goals.now is None or postponed or pressing or not free or link.threats or disturbed():
                    return True  # Cut short, which says nothing about the goal.
                left = await lacks(kind)
                better = atlas.extent()[0] > land if kind == "discover" else not trouble if kind == "wish" else len(left) < before
                progress = progress or better
                if trouble or not better or kind == "discover":
                    break
            if not left:
                start = goals.now["start"]
                if kind == "discover":
                    now, kinds = atlas.extent()
                    new = sorted(spoken(k) for k in kinds - set(start.get("kinds", ())))
                    await say("aimed_discover" if new else "aimed_land", n=now-start.get("land", 0), items=", ".join(new[:5]))
                elif kind != "wish":
                    await say("aimed", item=doing)
                elif hopes.items and ("enter", None) not in hopes.barred():  # Then he has just said that he tries again.
                    await say("wish_closer", items=", ".join(spoken(i["goal"]) for i in hopes.items[-3:]))
                goals.done(rules["again_minutes"] if kind != "wish" else rules["wait_minutes"])
                goals.chores = 0
                goals.save()
                claims.free("goal-"+kind)
            elif goals.worked(progress) >= rules["tries"] or hopeless:
                if trouble == because("unfinished"):
                    await say("aim_enough", item=doing)  # Nothing went wrong. It is only a lot of work.
                else:
                    await say("aim_aside", item=doing, why=trouble or "it isn't getting anywhere")
                goals.drop(rules["aside_minutes"])
                claims.free("goal-"+kind)
            return True
        finally:
            striving, doing = False, None

    retried = {}  # Where he last went on with an errand that something had come in between.
    strayed = {}  # Where he last set out for home from a trip that had ended too early.

    async def puzzle_out():
        """What he does leads nowhere. He tries something else that he can do, and the next time shows whether it helped."""
        nonlocal puzzling_out
        rules, work, been = knowledge.policy["stuck"], wits.open["work"], []

        def column():
            return (atlas.at((floor(body["position"][0]), floor(body["position"][2]))) or (0, ""))[1]

        async def look_again():
            """Ways that were refused may be open again."""
            mine.shut.clear()
            await (look_below() if underground() else look_far())
            return True

        async def other_ground():
            been.append(standing())
            return await reach_open_ground(been)

        site = sites.home(config)
        # Everything here is something he does every day, with its own rules for danger. Nothing is broken or dug for it.
        ways = dict(climb_out=(underground(), climb_out), ashore=(not underground() and column() == "~", get_out),
                    step_off=(not underground() and column() in ("f", "d"), step_off), look_again=(True, look_again),
                    open_ground=(not underground(), other_ground), other_side=(not underground(), other_ground),
                    home=(bool(site) and not underground() and work != "come" and gap(site["position"], body["position"]) > rules["away"], go_home))
        options = [name for name in rules["options"] if name in ways and ways[name][0]]
        puzzling_out = True
        try:
            while True:
                option, teacher = wits.choose(options, rules)
                if option is None:
                    wits.give_up()
                    return await say("at_wits_end")
                await say("taught" if teacher else "other_way", who=teacher, what=rules["names"][option])
                wits.begin(option)
                before, did = standing(), None
                try:
                    did = await ways[option][1]()
                except TaskBlocked:
                    pass
                if disturbed() or typed or link.waiting:
                    wits.open = None
                    return
                if did is True or gap(before, standing()) >= rules["moved"]:
                    wits.open = None
                    if latest:
                        diary.forget(latest)  # He goes on with it soon, which shows whether it helped.
                    return
                wits.settle(False)
        finally:
            puzzling_out = False

    async def unstuck(work, before):
        """After work without trouble he knows whether what he tried last has helped."""
        if tricky == before and (option := wits.went_well(work)):
            await say("lesson", what=knowledge.policy["stuck"]["names"][option])

    def starving():
        """Hungry, and nothing to eat on him."""
        return food.hungry(body, diet) and not food.choice(totals(body["inventory"]), diet)

    async def find_food():
        """Nobody has to tell him to eat: he looks in the chests, and bakes when there is no bread. Return whether he has something now."""
        await obey("food")
        if starving() and not (disturbed() or pressing) and makes("bread", knowledge.policy["food"]["carry"]):
            await obey(Campaign("bread", knowledge.policy["food"]["carry"], body["position"]))
            if food.hungry(body, diet):
                await eat()
        return not starving()

    async def pursue():
        """Look at what there is, choose something useful and do it. Return whether he did anything."""
        nonlocal chore
        chore, before = "own", tricky
        if did := await chase():
            await unstuck("own", before)
        return did

    async def chase():
        """The next piece of his own work."""
        nonlocal own, doing, waiting, latest, motive
        rules, own = knowledge.policy["initiative"], True
        try:
            site = sites.home(config)
            if site and gap(site["position"], body["position"]) > knowledge.policy["home"]["range"] and gap(body["position"], retried.get("at", site["position"])) > 16 and on_errand():
                # Something came in between on the way. The chores at home wait until he is back. Where it happens again he leaves it at that.
                retried["at"] = tuple(body["position"])
                if await strive():
                    return True
            if site and diary.rests("outing") and gap(site["position"], body["position"]) > knowledge.policy["home"]["range"] and gap(body["position"], strayed.get("at", site["position"])) > 16:
                # Something came in between on the way home from a trip. Where he gets no further he leaves it at that.
                strayed["at"] = tuple(body["position"])
                _, ending = await go_home()
                if ending == "come":
                    pressing.append(ending)
                return not ending
            if ending := await check_chests(rules["check_minutes"], None):
                if ending == "come":
                    pressing.append(ending)
                return False
            if ending := await provide():
                if ending == "come":
                    pressing.append(ending)
                return False
            await ask_first([*rules["tools"], *([knowledge.policy["mine"]["better"]] if shaft() and mine.too_hard() else [])])
            options = consider()
            waiting = tuple(idea.kind for idea in options)
            everything = owned(bases(), totals(body["inventory"]))
            urgent = options and pressing_job(options[0], fed(everything, knowledge), knowledge)
            # His own goal takes turns with the daily work.
            if not urgent and not starving() and aspires() and (not options or goals.turn(knowledge.policy["goals"]["chores"])) and await strive():
                return True
            if not options:
                return False
            goals.chore()
            idea, carried = options[0], totals(body["inventory"])
            doing = rules["names"][idea.kind].replace("{item}", idea_label(idea))
            before = wealth()
            await say(lead(idea.goal, before) if idea.kind == "mine" else "idea_farm_on" if idea.kind == "farm" and half_done("farm") else "idea_grove" if idea.kind == "trees" and satellites("trees") and trunks() else "idea_"+idea.kind, by=keeper if idea.kind in ("smelt", "press", "sort") else planner, item=idea_label(idea).removeprefix("raw ") if idea.kind == "mine" else idea_label(idea),
                      items="1 "+plural(idea.goal.removeprefix("$"), 1) if idea.have == 1 else plural(idea.goal.removeprefix("$"), idea.have))
            asked, latest = seek_advice(options), idea.key
            number, began = uuid4().hex[:12], monotonic()
            motive = decided(idea, number)
            diary.did(idea.kind)
            job = (Planting() if idea.kind == "trees" else Mining(idea.goal) if idea.kind == "mine" else Farming(knowledge.mechanics["crops"], every=True) if idea.kind == "farm" else idea.kind if idea.kind in ("tidy", "smelt", "press", "sort") else
                   Mapping(body["position"]) if idea.kind == "explore" else  # Not by name, or it would be kept like an order from the owner, and he would be sent out again until all is charted.
                   Campaign(idea.goal, idea.quantity + carried.get(idea.goal, 0), body["position"]) if idea.kind in ("make", "tool") else Errand(idea.goal, idea.quantity, body, knowledge))
            await obey(job)
            fruitless = idea.kind == "stock" and not job.finished and not job.gained(body)
            if fruitless:
                diary.missed(idea.key, rules["rest_minutes"])  # Also when cut short. He was out for it and saw none.
            if idea.goal and idea.kind != "smelt" and not (postponed or pressing or not free):
                change = sum(wealth()[n]-before[n] for n in knowledge.members(idea.goal))
                diary.result(advice.name(idea), change)
                if asked:
                    remember(dict(id=asked, rules=advice.name(idea), change=change))
                if motive:
                    remember(dict(id=number, chose=advice.name(idea), change=change, minutes=round((monotonic()-began)/60, 1)), "decisions.jsonl")
            if postponed or pressing or not free or fruitless:
                return True  # Cut short, which says nothing about other ideas.
            if idea.kind == "trees" and job.full:
                # What was planted is grown in less than an hour. Where nothing grows and nothing fits in, there is no hurry.
                diary.rest(idea.key, rules["rest_minutes" if job.growing or job.felled else "full_minutes"])
            elif isinstance(job, Campaign) and not job.finished and job.trouble in ("", because("dangerous")):
                diary.missed(idea.key, rules["every_minutes"])  # Something came in between, which says nothing about the work.
            elif job not in ("tidy", "smelt", "press", "sort") and not isinstance(job, Mapping) and (not job.finished or idea.kind == "trees" and not job.planted + job.felled):
                diary.missed(idea.key, rules["rest_minutes"])
            elif idea.kind != "stock":
                if not diary.rests(idea.key):  # Unless the work itself has shown that there is none for a longer time.
                    diary.rest(idea.key, rest_for(idea.kind, rules["every_minutes"], knowledge.policy))
            else:
                diary.misses.pop(idea.key, None)
            return True
        finally:
            own, doing, motive = False, None, ""

    def grounds(item, home, reach):
        """Where to work on this crop, and how far around: at its own farms, else at those for every crop, else near home.
        Near home also when some of it grows there away from them."""
        farms, radius = satellites("farm"), knowledge.policy["satellites"]["radius"]
        own = [at for at, crops in farms if item in crops] or [at for at, crops in farms if not crops]
        grown = atlas.find({knowledge.mechanics["crops"][item]["block"]}, home, reach)
        left = any(all(gap(p, at) > radius for at in own) for p in grown)
        return [(at, radius) for at in own] + ([(home, reach)] if left or not own else [])

    async def go_out(place, label):
        """Walk to a satellite of home. Return what ended it early."""
        if gap(place, body["position"]) <= 8:
            return None
        _, _, ending = await walk((place[0], None, place[2]), near=5, within=knowledge.policy["home"]["range"]*2, legs=knowledge.policy["home"]["legs"])
        if not ending and gap(place, body["position"]) > 24:
            raise blocked("unreached", item=label)
        return ending

    async def tend(job, item, home, rules):
        """Work on one crop until there is nothing left to do. Return what ended it early."""
        crop, seed = knowledge.mechanics["crops"][item], knowledge.mechanics["crops"][item].get("seed")
        label = next((name for name, known in requests["items"]["crops"].items() if known == item), spoken(item))
        tried, refused, fetched, asked, searching, lost = Counter(), set(), set(), None, False, 0
        view = dict(fields={}, drops=[])
        plots = sites.kept(config, "plots")
        own_plot = next((p for p in plots if p["crop"] == item and gap(p["center"], home) <= rules["range"]), None)
        farms = satellites("farm")
        away = any(at == home for at, _ in farms)

        def supply():
            """Seeds he has or could take out of the chest."""
            return seeds() + at_hand().get(seed, 0) if seed else 0

        async def look():
            nonlocal view
            passed, events = await execute(None, "survey", dict(fields=True))
            if passed:
                view = events[-1]["result"]
            for name in view["fields"]:
                known = near(claim(view, name, knowledge.mechanics["crops"], plots, farms, knowledge.policy["satellites"]["own"]), home, rules["range"])
                if grown := known["ripe"] + known["growing"]:
                    block = knowledge.mechanics["crops"][name]["block"]
                    atlas.note(grown[0], "sights", lambda kept: kept.setdefault(block, []), grown[0])
            found = near(claim(view, item, knowledge.mechanics["crops"], plots, farms, knowledge.policy["satellites"]["own"]), home, rules["range"])
            # On a round of the farm, open ground alone is no reason to look after a crop he has no seed for.
            if job.every and not found["ripe"] + found["growing"] and not seeds():
                return None
            job.found = job.found or any(found.values())
            return found if any(found.values()) else None

        def seeds():
            return totals(body["inventory"]).get(seed, 0) if seed else 0

        if not job.told:
            job.told = True
            if not job.every:
                await say("farming", item=label)
        field = await look()
        if field is None and gap(home, body["position"]) > 16:
            if away:
                if ending := await go_out(home, f"{label} farm"):
                    return ending
            else:
                arrived, ending = await go_home()
                if not arrived:
                    return ending or "lost"
            field = await look()
        others = {c["block"] for name, c in knowledge.mechanics["crops"].items() if name != item}
        grown = atlas.find({crop["block"]}, home, rules["range"])
        if "ripe" in crop and not job.every and not own_plot and supply() and not grown and (field is None or not field["ripe"] + field["growing"] and view["fields"]) \
                and (job.new or atlas.find(others, home, rules["range"])):
            # Nothing of it grows here, and what is open elsewhere is meant for other crops. It gets a field of its own.
            own_plot, ending = await lay_out(item, label, home, supply())
            if ending:
                return ending
            plots = sites.kept(config, "plots")
            field = await look()
        elif own_plot:
            if field is None:
                x, _, z = own_plot["center"]
                _, _, ending = await walk((x, None, z), near=4, within=int(rules["range"])*2, legs=90)
                if ending:
                    return ending
                field = await look()
            tilled = [p for p in square(own_plot) if (atlas.at((p[0], p[2])) or (0, ""))[1] == "f"]
            spare = min(supply() - len([p for p in (field or dict(bare=[]))["bare"] if within(p, own_plot)]), rules["plot"]["size"] - len(tilled))
            if spare >= (knowledge.policy["farm"]["grow"] if job.every else 1):
                # The harvest brings more seeds than it took, so the field grows with them.
                with contextlib.suppress(TaskBlocked):
                    _, ending = await lay_out(item, label, home, len(tilled) + spare, own_plot)
                    if ending:
                        return ending
                field = await look()
        for place in grown[:4]:
            if field is not None:
                break
            _, _, ending = await walk((place[0], None, place[2]), near=4, within=int(rules["range"])*2, legs=90)
            if ending:
                return ending
            if (field := await look()) is None:
                atlas.forget(place, {crop["block"]})
        around = [] if job.every and (job.found or job.toured) else circuit(home, rules["search"], body["position"])
        for x, z in around:
            # The map does not show what grows there, so he goes around home and looks.
            if field is not None or job.every and view["fields"]:
                break
            job.toured = True
            if spent >= stamina():
                raise Weary(label)
            _, _, ending = await walk((x, None, z), near=6, within=int(rules["range"])*2, legs=90)
            if ending:
                return ending
            field = await look()
        if field is None:
            return None if job.every else await say("fieldless", item=label)
        most, hoed = stamina(), set()
        mended.clear()

        async def glean():
            """Pick up what is still lying about, the nearest first. Return what ended it early."""
            crops = knowledge.mechanics["crops"]
            yields = {name for known in (crops if job.every else [item]) for name in (known, crops[known].get("seed"))}
            for _ in range(rules["glean"]):
                if ending := disturbed() or (typed or link.waiting) and await attend():
                    return ending
                drops = [tuple(floor(n) for n in d["position"]) for d in view["drops"] if d["name"] in yields]
                drop = min((d for d in drops if d not in fetched and gap(d, home) <= rules["range"]), key=lambda d: gap(d, body["position"]), default=None)
                if drop is None or spent >= most:
                    break
                fetched.add(drop)
                column = atlas.at((drop[0], drop[2]))
                if column and column[1] in WALKABLE and abs(column[0]-drop[1]) <= 1:
                    _, ending = await go((drop[0], column[0], drop[2]), near=.9)
                    if ending:
                        return ending
                    await look()
            return None

        for _ in range(rules["rounds"]):
            if field is None:
                break
            if ending := disturbed() or (typed or link.waiting) and await attend():
                return ending
            begin_work()
            if time_up() and field["ripe"]:
                # He cuts no more, but plants again where he has cut.
                field = dict(field, ripe=[])
                if not places(field, seeds(), {p for p, n in tried.items() if n >= 2}):
                    if ending := await glean():
                        return ending
                    if not places(field, seeds(), {p for p, n in tried.items() if n >= 2}):
                        raise Sated(label)
            if spent >= most-min(rules["spare"], most//2):
                # The last steps are for what lies about, so that nothing is left behind.
                if ending := await glean():
                    return ending
                raise Weary(label)
            # Some of it only shows from inside the field.
            if worn := [p for p in field.get("trampled", ()) if tuple(p) not in hoed]:
                hoed.update(tuple(p) for p in worn)
                with contextlib.suppress(TaskBlocked):  # Without a hoe the rest of the work goes on.
                    if ending := await mend(worn, label):
                        return ending
                field = await look()
                continue
            if seed and field["bare"] and not seeds() and asked != job.planted:
                # Seeds from the chest first, and again only when those are planted. What he cuts later brings its own.
                asked = job.planted
                stock = at_hand()
                fruit = knowledge.recipes[seed]["inputs"][0]["item"] if seed in knowledge.recipes else None
                with contextlib.suppress(TaskBlocked):
                    if stock.get(seed):
                        if ending := await withdraw({seed: min(stock[seed], max(len(field["bare"]), len(hoed)), 64)}):
                            return ending
                    elif fruit and not job.every and (totals(body["inventory"]).get(fruit) or stock.get(fruit)):
                        # Seeds from a pumpkin or a melon we have.
                        if not totals(body["inventory"]).get(fruit) and (ending := await withdraw({fruit: 1})):
                            return ending
                        await part(seed, 1)
            done = {p for p, n in tried.items() if n >= 2}
            todo = places(field, seeds(), done)
            if spot := stand(todo, atlas, body["position"], refused):
                place, targets = spot
                arrived, ending = await go(place, near=.7)
                if ending:
                    return ending
                if not arrived:
                    refused.add(place)
                    lost += 1
                    if lost >= knowledge.policy["farm"]["lost"]:
                        raise blocked("unreached", item=label)
                    continue
                lost = 0
                # What grows in the field of another crop is cut, but not planted again.
                alien = strays(targets, item, plots, grows(view, item, knowledge.mechanics["crops"]))
                targets = alien or targets
                passed, events = await execute(None, "tend", dict(crop=item, targets=[list(p) for p in targets], **(dict(clear=True) if alien else {})))
                if passed:
                    job.cut += events[-1]["result"]["tended"]["cut"]
                    job.planted += events[-1]["result"]["tended"]["planted"]
                elif ending := disturbed():
                    return ending
                # A bare place he had no seed left for has not been tried.
                lacking = passed and seed and not seeds()
                tried.update(t for t in targets if not lacking or list(t) in field["ripe"])
            elif far := [p for p in todo if gap(p, body["position"]) > 8 and p not in refused]:
                # In sight, but too far away to know the ground there.
                goal = min(far, key=lambda p: gap(p, body["position"]))
                refused.add(goal)
                _, _, ending = await walk((goal[0], None, goal[2]), near=4, within=int(rules["range"])*2, legs=90)
                if ending:
                    return ending
            else:
                # Then what is still lying about. It may hold seeds for what is bare.
                known = len(fetched)
                if ending := await glean():
                    return ending
                if len(fetched) == known:
                    if searching or seeds() or not field["bare"] or knowledge.gather.get(seed, {}).get("rule") != "forage" or not meadow(atlas, body["position"], rules["range"]):
                        break
                    # Nothing ripe is left to bring seeds, so he looks in the grass he knows of, once.
                    searching = True
                    short = Errand(seed, min(len(field["bare"]), rules["seeds"]), body, knowledge)
                    await say("getting", item=plural(short.name, short.quantity))
                    left_off = tuple(floor(n) for n in body["position"])
                    if ending := await forage(short, roam=False):
                        return ending
                    if gap(left_off, body["position"]) > 8:
                        _, ending = await go_back(left_off)
                        if ending:
                            return ending
                    field = await look() or field
                    continue
            field = await look()
        else:
            if ending := await glean():
                return ending
        if n := mended.pop(label, 0):
            await say("mended", item=label, n=n)
        if job.cut or job.planted:
            await say("farmed", item=label, n=job.cut, size=job.planted)
        elif field and field["ripe"]:
            raise blocked("unreached", item=label)
        else:
            await say("unripe", item=label, n=len(field["growing"]) if field else 0)
        return None

    async def plant_trees(job):
        """Look after the tree farm. Only one agent at a time does. Return what ended it early."""
        try:
            return await grow_trees(job)
        finally:
            claims.free("grove")

    async def grow_trees(job):
        """Cut the trees that are grown and plant again, then plant the saplings that are left in rows. Return what ended it early."""
        rules, site, kinds = knowledge.policy["grove"], sites.home(config), knowledge.mechanics["trees"]["saplings"]
        sorts = {job.kind} if job.kind else kinds
        if site is None:
            job.finished = True
            return await say("homeless")
        home = tuple(site["position"])

        def saplings():
            return {name: n for name, n in totals(body["inventory"]).items() if name in sorts}

        # Trees are planted at the tree farm, when there is one. Those near home are only cut then when he is sent for the harvest or for wood.
        groves = [at for at, _ in satellites("trees")]
        base = groves[0] if groves else home

        def beyond(place, middle=home):
            return hypot(place[0]-middle[0], place[2]-middle[2])

        def his(place):
            return beyond(place) >= rules["near"] and any(beyond(place, at) <= rules["range"] for at in ((home, *groves) if job.fell or not groves else groves))

        def planned(place):
            return beyond(place) >= rules["near"] and beyond(place, base) <= rules["range"]

        def cleared(place):
            """Trees that grew by themselves make room, but only close to the place he was told is for trees."""
            return beyond(place) >= rules["near"] and any(beyond(place, at) <= rules["clear"] for at in groves)

        if not job.most and not claims.take("grove"):
            job.finished = True
            return await say("claimed", item="trees")
        if not job.told:
            job.told = True
            if not job.most:
                await say("farming", item="tree farm")
        tried, looked, tours = set(), None, None
        try:
            if gap(home, body["position"]) > rules["range"] and (base == home or not saplings()):
                arrived, ending = await go_home()
                if not arrived:
                    return await stopped(ending) if ending else None
            if not saplings() and (stock := {n: min(k, job.most or rules["size"]) for n, k in at_hand().items() if n in sorts}):
                if ending := await withdraw(stock):
                    return await stopped(ending)
            if (job.fell or trunks()) and (ending := await take_axe()):
                return await stopped(ending)
            if base != home and gap(base, body["position"]) > 16 and not job.most:
                if ending := await go_out(base, "tree farm"):
                    return await stopped(ending)
            tours = [(p[0], p[2]) for p in trunks()] if job.most else circuit(base, rules["search"], body["position"])
            if job.fell and not job.most and base != home:
                tours += circuit(home, rules["search"], base)
            # What is grown is cut first, and the saplings go where those trees stood. What is left of them goes on open ground afterwards.
            cutting = not job.most and bool(trunks())
            if cutting and base != home:
                tours.insert(0, (base[0], base[2]))
            while True:
                if job.most and job.felled >= job.most:
                    break
                if ending := disturbed() or (typed or link.waiting) and await attend():
                    return await stopped(ending)
                begin_work()
                if time_up():
                    await say("enough_work")
                    break
                if (job.fell or job.felled) and spent >= stamina()-knowledge.policy["grove"]["homeward"]:
                    break  # The rest is for bringing the wood home.
                if spent >= stamina():
                    raise Weary("saplings")
                passed, events = await execute(None, "survey", dict(trees=True))
                if not passed:
                    raise blocked("unseeing")
                view = events[-1]["result"]["grove"]
                job.growing |= {tuple(p) for p in view["growing"] if planned(tuple(p))}
                full = len(job.growing) >= rules["size"]
                ripe = [(tuple(p), "tree") for p in view["grown"] if his(p)] + [(tuple(p), "tree") for p in view["wild"] if not job.most and cleared(p)]
                if full and not job.fell and not any(t not in tried for t in ripe) and not cutting:
                    break
                # What lies on the ground first: wood, and saplings, which leaves drop long after a tree was cut.
                drops = [(tuple(floor(n) for n in d["position"]), "drop") for d in view["drops"]]
                plots = [(tuple(p), "plot") for p in view["plots"] if planned(p)] if saplings() and not full and not cutting else []
                todo = [t for t in ripe if t not in tried] or [t for t in drops or plots if t not in tried] or [t for t in plots if t not in tried]
                if not todo:
                    if cutting and not tours:
                        cutting, tours = False, circuit(base, rules["search"], body["position"]) if saplings() and not full else []
                        continue
                    if not tours or not (saplings() or job.fell or cutting):
                        break
                    x, z = tours.pop(0)
                    _, _, ending = await walk((x, None, z), near=5, within=int(rules["range"])*2, legs=60)
                    if ending:
                        return await stopped(ending)
                    continue
                target = place, kind = min(todo, key=lambda t: (gap(t[0], body["position"]), t))
                tried.add(target)
                column = atlas.at((place[0], place[2]))
                if kind == "drop":
                    if column and column[1] in WALKABLE and abs(column[0]-place[1]) <= 1:
                        _, ending = await go((place[0], column[0], place[2]), near=.9)
                        if ending:
                            return await stopped(ending)
                    continue
                spot = stand([place], atlas, body["position"], {place})
                if not spot:
                    continue
                arrived, ending = await go(spot[0], near=.7)
                if ending:
                    return await stopped(ending)
                if arrived and kind == "tree":
                    passed, events = await execute(None, "fell", dict(target=list(place)))
                    if not passed or not events[-1]["result"]["felled"]:
                        continue
                    job.felled += 1
                    diary.due.pop("trees", None)
                    # From below he reaches the upper part, and it falls to his feet.
                    under, ending = await go(place, near=.7)
                    if not ending:
                        await execute(None, "fell", dict(target=list(place), above=True))
                        if under:
                            _, ending = await go(spot[0], near=.7)
                    if ending:
                        return await stopped(ending)
                if arrived and saplings():
                    held = saplings()
                    passed, _ = await execute(None, "plant", dict(sapling=max(held, key=lambda n: (held[n], n)), target=list(place), again=kind == "tree"))
                    if passed:
                        job.planted += 1
                        job.growing.add(place)
        except Interrupted as stop:
            return await stopped(stop.following)
        except TaskBlocked as exc:
            job.trouble = str(exc)
            if not job.most:
                await (say("weary", item=exc) if isinstance(exc, Weary) else say("stuck", why=exc))
            return None
        job.finished = True
        job.full = len(job.growing) >= rules["size"] or bool(saplings())
        if job.most:
            return None
        note_work("trees", knowledge.policy["initiative"]["every_minutes" if not job.full else "rest_minutes" if job.growing or job.felled else "full_minutes"])
        if job.fell or job.felled:
            await (say("felled", n=job.felled, m=job.planted) if job.felled else say("ungrown"))

            def logs():
                return {name: n for name, n in totals(body["inventory"]).items() if name in kinds.values()}
            return await put_away(home, logs) if job.felled and logs() else None
        if job.planted:
            await (say("planted", n=job.planted) if job.planted > 1 else say("planted_one"))
            if (left := sum(saplings().values())) and len(job.growing) < rules["size"]:
                await say("trees_left", n=left)
        elif len(job.growing) >= rules["size"]:
            await say("grown", n=len(job.growing))
        else:
            await say("crowded" if saplings() else "saplingless")
        return None

    async def take_axe():
        """See that he has an axe for the trees: from the chest, or made from what is there. Without one it only takes longer. Return what ended it early."""
        if any(name.endswith("_axe") for name in totals(body["inventory"])):
            return None
        wanted = knowledge.policy["grove"]["axe"]
        with contextlib.suppress(TaskBlocked):
            if known := next((n for n in at_hand() if n.endswith("_axe")), None):
                return await withdraw({known: 1})
            if makes(wanted, 1):  # Never cut a tree for the axe that is meant to cut it.
                plan = decide(wanted, 1, totals(body["inventory"]), at_hand(), {}, advisor)
                if plan.withdraw and (ending := await withdraw(plan.withdraw)):
                    return ending
                await part(wanted, 1)
        return None

    async def take_hoe():
        """See that he has a hoe: from the chest, or else he makes one. Return what ended it early."""
        def carried():
            return any(name.endswith("_hoe") for name in totals(body["inventory"]))

        if not carried() and (known := next((n for n in at_hand() if n.endswith("_hoe")), None)) and (ending := await withdraw({known: 1})):
            return ending
        if not carried():
            plan = decide(knowledge.policy["farm"]["hoe"], 1, totals(body["inventory"]), at_hand(), {}, advisor)
            if plan.withdraw and (ending := await withdraw(plan.withdraw)):
                return ending
            await part(knowledge.policy["farm"]["hoe"], 1)
        return None

    async def mend(spots, label):
        """Hoe what was trampled in a field. It is planted with the rest afterwards. Return what ended it early."""
        todo, refused, done = [tuple(p) for p in spots], set(), 0
        if ending := await take_hoe():
            return ending
        for _ in range(2*len(todo)):
            if not (spot := stand(todo, atlas, body["position"], refused)):
                break
            place, targets = spot
            arrived, ending = await go(place, near=.7)
            if ending:
                return ending
            if not arrived:
                refused.add(place)
                continue
            passed, events = await execute(None, "lay", dict(step="till", targets=[list(p) for p in targets]))
            if not passed and (ending := disturbed()):
                return ending
            done += events[-1]["result"]["laid"] if passed else 0
            todo = [p for p in todo if p not in targets]
        mended[label] += done
        return None

    async def lay_out(item, label, home, count, plot=None):
        """Till a square around a water hole for one crop, or more of a square he has begun. Return it and what ended it early."""
        rules, crop, new = knowledge.policy["farm"]["plot"], knowledge.mechanics["crops"][item], plot is None
        thirsty = new or not plot.get("wet")

        def carried(test):
            return next((name for name in totals(body["inventory"]) if test(name)), None)

        def hoe(name):
            return name.endswith("_hoe")

        # Seeds, a tool and a bucket. The tool is made when there is none.
        stock, fetch = at_hand(), {}
        if not carried(lambda n: n == crop["seed"]) and stock.get(crop["seed"]):
            fetch[crop["seed"]] = min(stock[crop["seed"]], rules["size"])
        if not carried(hoe) and (known := next((n for n in stock if hoe(n)), None)):
            fetch[known] = 1
        if thirsty and not carried(lambda n: n in ("bucket", "water_bucket")) and (known := next((n for n in ("water_bucket", "bucket") if stock.get(n)), None)):
            fetch[known] = 1
        if fetch and (ending := await withdraw(fetch)):
            return plot, ending
        if not carried(hoe):
            plan = decide(knowledge.policy["farm"]["hoe"], 1, totals(body["inventory"]), stock, {}, advisor)
            if plan.withdraw and (ending := await withdraw(plan.withdraw)):
                return plot, ending
            await part(knowledge.policy["farm"]["hoe"], 1)

        if new:
            if any(at == home for at, _ in satellites("farm")) and (ending := await go_out(home, f"{label} farm")):
                return plot, ending
            tours, others, spot = circuit(home, 16, body["position"]), sites.kept(config, "plots"), None
            while spot is None:
                passed, events = await execute(None, "survey", dict(beds=True))
                options = [tuple(p) for p in events[-1]["result"].get("beds", ())] if passed else []
                spot = min((p for p in options if rules["near"] <= hypot(p[0]-home[0], p[2]-home[2]) <= rules["range"]
                            and all(max(abs(p[0]-o["center"][0]), abs(p[2]-o["center"][2])) > 7 for o in others)),
                           key=lambda p: (gap(p, home), p), default=None)
                if spot is None:
                    if not tours:
                        raise blocked("fieldless")
                    x, z = tours.pop(0)
                    _, _, ending = await walk((x, None, z), near=5, within=int(rules["range"])*2, legs=60)
                    if ending:
                        return plot, ending
            x, y, z = spot
            await say("laying", item=label, x=x, y=y, z=z)
            plot = dict(crop=item, center=list(spot), recorded=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        x, y, z = plot["center"]
        if thirsty and carried(lambda n: n == "bucket") and not carried(lambda n: n == "water_bucket"):
            # Water from the nearest bank on the map.
            tried = []
            for bank in banks(x, z):
                if len(tried) >= 4 or any(gap(bank, t) < 6 for t in tried):
                    continue
                tried.append(bank)
                arrived, ending = await go(bank, near=.7)
                if ending:
                    return plot, ending
                if arrived and (await execute(None, "lay", dict(step="scoop")))[0] and carried(lambda n: n == "water_bucket"):
                    break
        beside = x+1, y, z
        arrived, ending = await go(beside, near=.7)
        if ending:
            return plot, ending
        if not arrived:
            raise blocked("field_unreached")
        if thirsty and carried(lambda n: n == "water_bucket"):
            passed, events = await execute(None, "lay", dict(step="pour", targets=[[x, y, z]]))
            plot = dict(plot, wet=passed and events[-1]["result"]["laid"] == 1)
        if new and not plot.get("wet"):
            await say("dry", item=label)
        passed, events = await execute(None, "lay", dict(step="till", targets=[list(p) for p in square(plot)[:min(count, rules["size"])]]))
        if not passed or not events[-1]["result"]["laid"]:
            if ending := disturbed():
                return plot, ending
            raise blocked("untilled")
        sites.change(config, "plots", lambda now: [*(p for p in now if p["center"] != plot["center"]), plot])
        await say("laid", item=label, n=events[-1]["result"]["laid"])
        return plot, None

    async def step_off():
        """Leave farmland or a path for a full block. Other moves start from there."""
        if underground():
            return
        here = tuple(floor(n) for n in (body["position"][0], body["position"][1]+.07, body["position"][2]))
        if (atlas.at((here[0], here[2])) or (0, ""))[1] not in ("f", "d"):
            return
        ground = Ground(atlas, experience, knowledge.policy["travel"])
        spots = sorted((hypot(x, z), here[0]+x, here[2]+z) for x in range(-9, 10) for z in range(-9, 10)
                       if (atlas.at((here[0]+x, here[2]+z)) or (0, ""))[1] == ".")
        for _, x, z in spots[:5]:
            path, _ = ground.path(here, (x+.5, None, z+.5), .5, 16)
            move = path and leg(ground, here, path, 10, 0)
            if move and (await execute(None, move[0], dict(move[1], daylightOnly=False, danger=bool(link.threats))))[0]:
                return

    async def escape(way_out=None):
        nonlocal chased
        chased = chased if time.monotonic() - chased[1] < 60 else (0, 0)
        if not link.threats:
            return  # Gone again before he turned around.
        await step_off()
        brave = winnable(link.threats, body["health"], totals(body["inventory"]), knowledge.policy["danger"],
                         knowledge.mechanics["weapons"], knowledge.mechanics["mobs"])
        await say("fighting" if brave else "danger", mob=spoken(link.threats[0]["name"]))

        async def command(action, plan):
            return await execute(order, action, plan)

        order = Escape(command, knowledge, chased[0], way_out)
        await perform(order, "escape")
        chased = order.moves, time.monotonic()
        if order.leave:
            await say("leaving", **dict(zip("xyz", standing())))
            raise Leaving("Signed out to stay alive at {} {} {}.".format(*standing()))
        if order.safe:
            await say("safe")

    async def reach_open_ground(tried):
        """Walk to the nearest level, open ground on the map, away from where he found no shelter. Return whether he got anywhere near it."""
        here, rules = tuple(floor(n) for n in (body["position"][0], body["position"][1]+.07, body["position"][2])), knowledge.policy["shelter"]
        ground, far = Ground(atlas, experience, knowledge.policy["travel"]), rules["seek"]

        def level(x, z):
            middle = atlas.at((x, z))
            return middle and middle[1] == "." and all((side := atlas.at((x+a, z+b))) and side[1] in ".p" and side[0] == middle[0] for a in (-1, 0, 1) for b in (-1, 0, 1))

        places = sorted((hypot(x, z), here[0]+x, here[2]+z) for x in range(-far, far+1) for z in range(-far, far+1)
                        if all(hypot(here[0]+x-t[0], here[2]+z-t[2]) > 5 for t in tried) and level(here[0]+x, here[2]+z))
        for _, x, z in places[:3]:
            for _ in range(8):
                here = tuple(floor(n) for n in (body["position"][0], body["position"][1]+.07, body["position"][2]))
                if hypot(x-here[0], z-here[2]) < 1:
                    return True
                path, _ = ground.path(here, (x+.5, None, z+.5), .5, 2*far)
                move = path and leg(ground, here, path, 10, 0)
                if not move or link.threats:
                    break
                passed, events = await execute(None, move[0], {k: v for k, v in move[1].items() if k != "daylightOnly"} | dict(shelter=True))
                if not passed:
                    if events[-1]["result"].get("failure") not in SOFT:
                        return False
                    cells, done = move[2], min(events[-1]["result"].get("completed") or 0, len(move[2])-2)
                    ground.refused.add((cells[done], cells[done+1]))
            if link.threats:
                return False
        return False

    async def shelter():
        """Dig in for the night. Danger comes first, so an escape may interrupt this."""
        nonlocal exposed, dug_in, stuck, stormy, rested
        if underground():
            return
        stormy = link.storm
        await say("storm" if stormy else "dusk")
        await step_off()
        if not link.threats and any(totals(body["inventory"]).get(bed) for bed in knowledge.members("$bed")) and monotonic() >= rested:
            # When everybody sleeps the night or the storm is over at once. If not, he digs in after all.
            rested = monotonic() + knowledge.policy["shelter"]["bed_seconds"]
            await say("bedtime")
            passed, events = await execute(None, "rest", dict(shelter=True))
            outcome = events[-1]["result"].get("rest") or {}
            if refusal := outcome.get("why") or events[-1]["result"].get("failure"):
                print("  could not sleep:", refusal, flush=True)
            if passed and not outcome["packed"]:
                x, y, z = outcome["at"]
                await say("bedless", x=x, y=y, z=z)
            if outcome.get("slept") and not dark():
                return await say("rested")

        async def command(action, plan):
            if link.threats and not overhead() and action != "survey":
                raise Interrupted("danger")
            return await execute(order, action, plan)

        tried = []
        while True:
            order = Shelter(command, knowledge)
            try:
                state = await perform(order, "shelter")
            finally:
                keep_shell(order.shell)
            tried.append(tuple(body["position"]))
            # In the middle of a field there is no room for it. A few steps further there may be.
            if state == State.SUCCEEDED or link.threats or len(tried) > 3 or not await reach_open_ground(tried):
                break
        if state == State.SUCCEEDED:
            dug_in, stuck = True, 0
            await say("sealed" if stormy else "hidden")
        elif not link.threats or overhead():
            exposed = knowledge.policy["shelter"]["retry"]
            await say("exposed")

    async def nap():
        """Try the bed because the owner asks, also from inside a shelter."""
        nonlocal rested, exposed, dug_in
        if underground():
            return await say("idle")
        if not any(totals(body["inventory"]).get(bed) for bed in knowledge.members("$bed")):
            return await say("no_bed")
        if not dark():
            return await say("wakeful")
        if link.sealed or dug_in:
            if not await come_out():
                return None if besieged else await say("buried")
            dug_in = False
        exposed = rested = 0
        if not link.threats:
            await shelter()

    async def morning(wishes):
        """Climb out and add the postponed order to the wishes. Keeps trying after a failure."""
        nonlocal postponed, exposed, dug_in, stuck, rested
        if not stuck:
            await say("cleared" if stormy else "morning")
        if not await come_out():
            stuck = max(1, stuck) if besieged else stuck+1
            if stuck == 3 and not besieged:
                await say("buried")
            return False
        if stuck >= 3:
            await say("out")
        exposed, dug_in, rested = 0, False, 0
        wanted, postponed = postponed, None
        if wanted:
            wishes.append(wanted)
        return True

    def heading_of(goal):
        """The side named in a charting order, or None for all of them."""
        side = goal.partition(" ")[2] or None if goal != SEA else None
        if side and side not in guides:
            raise ValueError("unknown direction")
        return side

    async def reassign(entry):
        """The planner hands a remembered order out again."""
        kind, goal, quantity = entry["kind"], entry["goal"], entry["quantity"]
        try:
            job = (Campaign(goal, quantity, body["position"]) if kind == "make" else Mapping(body["position"], heading_of(goal), goal == SEA) if kind == "chart"
                   else Mining(goal if goal in (*knowledge.policy["mine"]["depths"], CAVERNS) else None) if kind == "mine"
                   else Farming([goal] if goal in knowledge.mechanics["crops"] else knowledge.mechanics["crops"], goal not in knowledge.mechanics["crops"]) if kind == "farm"
                   else Errand(goal, quantity, body, knowledge))
            if kind == "make":
                decide(goal, quantity, {}, {}, {}, advisor)
        except (KeyError, ValueError):
            return assignments.done(entry)  # Knowledge has changed since.
        job.entry = entry
        await say("reassigned", by=planner, item=plural(goal.removeprefix("$"), quantity))
        await obey(job)

    async def conclude(job, following):
        """Remember how an order ended."""
        entry, rules = job.entry, knowledge.policy["campaign"]
        if entry not in assignments.items:
            return
        if job.finished or getattr(job, "kept", False):
            assignments.done(entry)
            if job.finished:
                hopes.got(entry["goal"])
        elif following == "stop" and pressing:
            pass  # It waits until the new order is done.
        elif following == "stop":
            assignments.change(("open",), "paused")
        elif following is None:
            if isinstance(job, Errand):
                entry["quantity"] = max(1, job.missing(body))
            if getattr(job, "patient", False):
                entry["tries"] = 0  # It went well as far as it went.
            if not assignments.failed(entry, job.trouble, rules["retry_seconds"], rules["tries"]):
                await say("aside", by=planner, item=plural(entry["goal"].removeprefix("$"), entry["quantity"]), tries=entry["tries"])

    async def rejoin():
        """Signed out or stopped while digging, he stands past the end of what his map shows. One look joins it to the mine again."""
        if not body.get("position"):
            await execute(None, "survey", None)
        if not body.get("position") or mine.entrance is None:
            return
        here = standing()
        if here[1] > mine.entrance[1]-3 or underground() or link.threats or not any(gap(here, p) <= knowledge.policy["mine"]["lost"] for p in mine.places):
            return
        passed, events = await execute(None, "survey", dict(mine=True))
        view = events[-1]["result"].get("mine") if passed else None
        if view and mine.places & {tuple(p) for p in view["places"]}:
            mine.take(view, standing())
            mine.save()

    async def obey(wanted, left=None):
        """Carry out one order. When an action fails so badly that he has to sign in again, the new session may go on with it.
        Work that goes on after a pause has the time that was `left` of it."""
        nonlocal allowed, until, chore
        busy, link.working = link.working, True
        outer, chore, before = chore, labour(wanted), tricky
        try:
            await rejoin()
            reckon(wanted)
            if left:
                allowed, until = left
            ending = await carry_out(wanted)
            if not (disturbed() or postponed or pressing):
                await unstuck(chore, before)
            return ending
        finally:
            link.working, chore = busy, outer

    async def suit_up(kind):
        """Make the armour of this kind that he does not wear yet, one piece after the other, and put it on."""
        async def wear():
            passed, events = await execute(None, "wear", None)
            return events[-1]["result"]["worn"] if passed else []

        on = await wear()
        for name in knowledge.policy["mine"]["armor"]:
            part = name[name.index("_"):]
            if any(piece.endswith(part) for piece in on):
                continue
            await carry_out(("make", kind+part, 1))
            if not totals(body["inventory"]).get(kind+part):
                return  # Called away, or something is missing. He has said so, and the order for this piece stays.
        if on := await wear():
            await say("wearing", items=listed(dict.fromkeys(on, 1)))

    async def carry_out(wanted):
        """Do what was asked, and take it up again after danger or the night."""
        nonlocal postponed
        hinted = wanted == "hint" or isinstance(wanted, tuple) and wanted[0] == "hint"
        if hinted:
            wanted = None
        if isinstance(wanted, tuple) and wanted[0] == "suit":
            return await suit_up(wanted[1])
        if wanted == "sea":
            wanted = Mapping(body["position"], sea=True)
            wanted.entry = assignments.open("chart", SEA, 1)
        if wanted == "chart" or isinstance(wanted, tuple) and wanted[0] == "chart":
            side = None if wanted == "chart" else wanted[1]
            wanted = Mapping(body["position"], side)
            wanted.entry = assignments.open("chart", f"charting {side}" if side else "charting", 1)
        if isinstance(wanted, tuple) and wanted[0] == "mining":
            ore = wanted[1]
            if ore in knowledge.gather and not knowledge.ore(ore):
                wanted = "get", ore, 1  # "Mine cobblestone" needs no trip to the mine.
            elif ore not in knowledge.policy["mine"]["depths"]:
                return await say("ungettable", item=spoken(ore.removeprefix("raw_")))
            elif shaft():
                wanted = Mining(ore)
                wanted.entry = assignments.open("mine", ore, 1)
            else:
                wanted = "get", ore, requests["items"]["handful"]
        if wanted == "haul":
            wanted = Mining()
            wanted.haul = True
        if wanted == "deepen":
            if not shaft():
                return await say("mineless", by=keeper)
            wanted = Mining(knowledge.policy["mine"]["precious"][0])
            wanted.entry = assignments.open("mine", wanted.goal, 1)
        if wanted == "spelunk":
            if not shaft():
                return await say("mineless", by=keeper)
            wanted = Mining(CAVERNS)
            wanted.entry = assignments.open("mine", CAVERNS, 1)
        if wanted == "mining" and shaft():
            wanted = Mining()
            wanted.entry = assignments.open("mine", MINE, 1)
        if wanted == "mining":
            # The ore we have least of, among those he can mine.
            stock = Counter(totals(body["inventory"])) + Counter(at_hand())
            wanted = "get", min((n for n in knowledge.gather if knowledge.ore(n)), key=lambda n: (stock[n], n)), requests["items"]["handful"]
        if wanted == "trees":
            wanted = Planting()
        if isinstance(wanted, tuple) and wanted[0] == "trees":
            if wanted[1] not in knowledge.mechanics["trees"]["saplings"]:
                return await say("ungrowable", item=spoken(wanted[1].removesuffix("_sapling")))
            wanted = Planting(kind=wanted[1])
        if wanted == "fell":
            wanted = Planting(fell=True)
        if wanted == "seeds":
            wanted = "get", knowledge.gathered_by("forage")[0], knowledge.policy["farm"]["seeds"]
        if wanted == "cook_food":
            # What he carries goes first. All of one kind, as far as one order goes.
            raw = {rule["inputs"][0]["item"]: name for name, rule in knowledge.recipes.items() if rule.get("smelt") and name in diet["eat"]}
            if not (have := next(({n: k for n, k in stock.items() if n in raw and k} for stock in (totals(body["inventory"]), at_hand()) if any(stock.get(n) for n in raw)), None)):
                return await say("nothing_raw")
            wanted = "cook", raw[max(have, key=lambda n: (have[n], n))], 1
        if isinstance(wanted, tuple) and wanted[0] == "cook":
            verb, item, quantity = wanted
            carried = totals(body["inventory"])
            if item and quantity == 1:
                # "Cook the beef" means all of it, as far as one order goes.
                raw = knowledge.recipes[item]["inputs"][0]["item"]
                quantity = max(1, min(sum(carried.get(n, 0) + at_hand().get(n, 0) for n in ([raw] if raw != "$log" else knowledge.tree_logs)), knowledge.policy["objective_max"]))
            wanted = "make", item, min(quantity + carried.get(item, 0), max(quantity, knowledge.policy["objective_max"]))
        if wanted == "farm" or isinstance(wanted, tuple) and wanted[0] in ("farm", "plot"):
            crop, new = None if wanted == "farm" else wanted[1], wanted != "farm" and wanted[0] == "plot"
            wanted = Farming([crop] if crop else knowledge.mechanics["crops"], crop is None)
            wanted.new = new
            wanted.entry = assignments.open("farm", crop or "farm", 1)
        if isinstance(wanted, tuple) and wanted[0] not in ("sort", "smelt", "deposit"):
            verb, item, quantity = wanted
            if verb == "make":
                if item is None or quantity > knowledge.policy["objective_max"]:
                    return await make(item, quantity)
                wanted = Campaign(item, quantity, body["position"])
            else:
                if item is None:
                    return await say("ungettable", item=object_of(unclear.split(), requests))
                most = knowledge.limit(item) if item in knowledge.gathered_by("forage") else knowledge.policy["objective_max"]
                if quantity > most:
                    return await say("load", limit=most)
                wanted = Errand(item, quantity, body, knowledge)
            wanted.entry = assignments.open(verb, item, quantity)
        shunned.clear()
        unforged.clear()
        if (atlas.at((floor(body["position"][0]), floor(body["position"][2]))) or (0, ""))[1] == "~":
            try:
                await get_out()
            except TaskBlocked as exc:
                await say("stuck", why=str(exc))
        job = wanted if isinstance(wanted, (Campaign, Errand, Mapping, Farming, Planting, Mining)) else None
        if not own and (kind := {Farming: "farm", Planting: "trees", Mining: "mine", Mapping: "explore"}.get(type(job))) and getattr(job, "every", True):
            diary.did(kind)  # An order counts as this work's turn, too.
        if job and food.hungry(body, diet) and not food.choice(totals(body["inventory"]), diet):
            await feed()
        for _ in range(knowledge.policy["expedition" if job else "danger"]["interruptions"]):
            if (underground() or indoors() and not dark()) and not isinstance(wanted, Mining) and not getattr(wanted, "trip", None) and not (wanted == "come" and owner_at and mine.beside(owner_at, 3)):
                try:
                    following = await climb_out()
                except TaskBlocked as exc:
                    await say("stuck", why=str(exc))
                    if job:
                        job.trouble = str(exc)
                        await conclude(job, None)
                    return
                if following == "danger":
                    await escape()
                    continue
                if following == "night":
                    postponed = wanted
                    return
                if following == "come":
                    wanted, job = "come", None
                    continue
                if following:
                    if job:
                        await conclude(job, following)
                    return
            if hinted:
                following, ready = await look_in_chests()
                hinted = following in ("danger", "night")
                if ready and (job is None or ready is not job.entry):
                    # What was missing is there now, so that order goes first. The other one stays open.
                    wanted = job = Campaign(ready["goal"], ready["quantity"], body["position"])
                    job.entry = ready
                    await say("reassigned", by=planner, item=plural(ready["goal"].removeprefix("$"), ready["quantity"]))
                if following == "danger":
                    await escape()
                    continue
                if following == "night":
                    postponed = wanted
                    return
                if following == "stop" and job:
                    return await conclude(job, following)
                if following == "come":
                    wanted, job = "come", None
                if wanted is None:
                    return
            full = await make_room(getattr(job, "goal", None) or getattr(job, "item", None)) if job and not getattr(job, "trip", None) else None
            if full:
                following = await stopped(full)
            elif isinstance(wanted, Errand):
                following = await run_errand(wanted)
            elif isinstance(wanted, Campaign):
                following = await campaign(wanted)
            elif isinstance(wanted, Mapping):
                following = await explore_land(wanted)
            elif isinstance(wanted, Planting):
                following = await plant_trees(wanted)
            elif isinstance(wanted, Farming):
                following = await farm(wanted)
            elif isinstance(wanted, Mining):
                following = await go_mining(wanted)
            elif isinstance(wanted, tuple) and wanted[0] == "sort":
                following = await sort(wanted[1])
            elif isinstance(wanted, tuple) and wanted[0] == "deposit":
                following = await deposit(wanted[1])
            elif isinstance(wanted, tuple) and wanted[0] == "smelt":
                following = await smelt_metal(wanted[1])
            else:
                following = await dict(food=feed, come=come, home=return_home, settle=settle, stock=take_stock, tidy=tidy, smelt=smelt_metal, press=press, sort=sort, unplace=unplace, closet=fit_out)[wanted]()
            if following == "come":
                wanted, job = "come", None  # The order stays open and is handed out again later.
            elif following == "hint":
                hinted = True
            elif following == "danger":
                await escape()
            elif following == "night":
                postponed = wanted
                return
            else:
                if job:
                    await conclude(job, following)
                return
        await say("risky")
        if job:
            job.trouble = because("dangerous")
            await conclude(job, None)

    try:
        # The first reading of the journal takes seconds. Later only what is new is read. Online he must not be silent for so long.
        with contextlib.suppress(OSError, ValueError):
            wood_history(config)
            for read in (known_tables, known_containers, first_seen, hermione.ledger):
                nearby_memory(config, read)
            remembered(state.folder() / "sessions.jsonl", config, "overworld")
        if await player.execute(config, "inspect", "auto", cache, link=link):
            return 1
        await rejoin()
        print(f"{requests['name']} is online and listening to {config.commander}. "
              "Say it in the game chat, or type it here. "
              "Press Enter on an empty line to sign out.", flush=True)
        await study()
        for entry in assignments.items:
            if entry["state"] == "paused" and entry["why"] == NEARLY:
                await say("shaken", item="the caves" if entry["goal"] == CAVERNS else "the mine")
                break
        finished = patience = 0
        mending = None  # Until when he may do nothing but get well, after he had to sign out.
        if getattr(config, "returning", False):
            config.returning, mending = False, monotonic()+knowledge.policy["comeback"]["heal_minutes"]*60
            await say("back_again")
        typed_back = []  # Orders that arrived while an old one was about to be handed out.
        complained, lost, fasting = False, 0, 0
        while not (enter and enter.is_set()):
            wishes = [*typed_back, *await hear(0 if typed_back else 1)]
            typed_back.clear()
            if abroad():
                # He signed out over there, or something kept him. Everything else waits until he is home.
                typed_back.extend(wishes)
                if (lost := lost-1) <= 0:
                    await say("beyond_wait")
                    await settle_down()
                    if not link.threats and body["health"] < knowledge.policy["means"]["beyond"]["well"] and body["hunger"] >= food.HEALS:
                        lost = 5  # He gets well first, as long as he is left alone.
                    elif not await homeward_bound():
                        lost = 30
                continue
            if not wishes:
                await refresh()
            if room and in_closet(body["position"]) and not (link.sealed or dug_in or link.threats):
                await cross((room["sign"][0], room["y"], room["sign"][2]))  # Whatever comes next, he is not behind a door for it.
            patience -= 1
            exposed = max(0, exposed-1)
            if floating and (wishes or link.threats or disturbed() or monotonic()-floating > knowledge.policy["chart"]["float_seconds"]):
                floating = None
                try:
                    await get_out()
                except TaskBlocked as exc:
                    await say("stuck", why=str(exc))
            if link.threats and not (overhead() and dark() and not exposed and not dug_in):
                await escape()
            elif not (link.sealed or dug_in) and (disturbed() == "night" or overhead()):
                await shelter()
            if "sleep" in wishes:
                wishes = [w for w in wishes if w != "sleep"]
                await nap()
                finished += 1
            if not (dug_in or link.sealed or link.threats or dark()):
                rested = 0  # The next night or storm is a new one.
                if postponed:
                    wishes.append(postponed)  # He slept until it was over.
                    postponed = None
            if link.sealed or dug_in:
                if not dark():
                    if patience <= 0 and not link.threats and not await morning(wishes):
                        patience = 5
                if link.sealed or dug_in:
                    for wanted in wishes:
                        if isinstance(wanted, tuple) and wanted[0] in QUESTIONS:
                            await answer(wanted)
                        elif is_job(wanted):
                            postponed = wanted
                            await say("tomorrow")
                        elif wanted == "stop":
                            postponed = None
                            await say("idle")
                        else:
                            await answer(wanted)
                    wishes = []
            if not food.hungry(body, diet):
                complained = False
            elif patience <= 0 and not await eat():
                # Do not try again every second.
                patience = 30
                if not complained and not wishes:
                    complained = True
                    await say("hungry")
            if not wishes and queue and not (link.sealed or dug_in or postponed or link.threats or disturbed()):
                # An order that had to wait gets as many actions as any other.
                if heard_now := await hear(0, resume=True):
                    typed_back.extend(heard_now)
                    continue
                wishes = [queue.popleft()]
            for wanted in wishes:
                resting = shelved = False
                if is_job(wanted) and not (isinstance(wanted, tuple) and wanted[0] in QUESTIONS):
                    await obey(wanted)
                    finished += 0 if postponed or moving else 1
                elif await answer(wanted):
                    finished += 1
                elif wanted == "resume":
                    free = True
                    for entry in assignments.items:
                        entry["why"] = ""
                    assignments.change(("paused", "aside", "open"), "open")
                    if entry := assignments.next():
                        await reassign(entry)
                    else:
                        await say("nothing", by=planner)
                    finished += 1
                elif wanted == "forget":
                    queue.clear()
                    kiln, moving = None, False
                    await say("forgotten" if assignments.drop() + hopes.drop() else "nothing", by=planner)
                elif wanted == "stop" and (assignments.change(("open",), "paused") or free and consider()):
                    free, kiln, moving = False, None, False
                    await say("paused", by=planner)
                else:
                    free, kiln, moving = free and wanted != "stop", None if wanted == "stop" else kiln, moving and wanted != "stop"
                    await (say("idle") if wanted == "stop" else puzzled())
            if wishes:
                idle_since = monotonic()
            elif mending:
                # He came back badly hurt. His own work and the orders that are left wait until he is well.
                if body["health"] >= knowledge.policy["comeback"]["health"] or monotonic() > mending:
                    mending = None
                elif patience <= 0 and body["hunger"] < food.HEALS and not link.threats and not await eat():
                    patience = 30
            elif wits.open and not (link.sealed or dug_in or postponed or resting) and not disturbed():
                if link_wishes := await hear(0, resume="own"):
                    typed_back.extend(link_wishes)
                elif granted:
                    await puzzle_out()
                    typed_back.extend(pressing)
                    pressing.clear()
                else:
                    resting = True
                    await say("resting")
                idle_since = monotonic()
            elif (not (link.sealed or dug_in or postponed or resting or shelved) and not disturbed()
                  and monotonic()-idle_since >= knowledge.policy["campaign"]["idle_seconds"] and (entry := assignments.next())):
                # Nobody needs him, so the planner gives him his order back. The adapter limits how often.
                link_wishes = await hear(0, resume=True)
                if link_wishes:
                    typed_back.extend(link_wishes)
                elif granted:
                    resumed = True
                    try:
                        await reassign(entry)
                    finally:
                        resumed = False
                    typed_back.extend(pressing)
                    pressing.clear()
                    finished += 1
                elif free:
                    shelved = True  # The order waits for the owner. His own work goes on.
                else:
                    resting = True
                    await say("resting")
                idle_since = monotonic()
            elif ((free or moving or kiln is not None) and starving() and monotonic() >= fasting and not (link.sealed or dug_in or postponed or resting) and not disturbed()
                  and monotonic()-idle_since >= knowledge.policy["initiative"]["idle_seconds"]):
                if link_wishes := await hear(0, resume="own"):
                    typed_back.extend(link_wishes)
                elif granted:
                    if await find_food():
                        finished += 1
                    else:
                        fasting = monotonic()+knowledge.policy["initiative"]["check_minutes"]*60  # Until then he works on the farm, which is where food comes from.
                    typed_back.extend(pressing)
                    pressing.clear()
                else:
                    resting = True
                    await say("resting")
                idle_since = monotonic()
            elif (moving and not (link.sealed or dug_in or postponed or resting) and not disturbed() and not food.hungry(body, diet)
                  and monotonic()-idle_since >= knowledge.policy["closet"]["pause"]):
                if link_wishes := await hear(0, resume="own"):
                    typed_back.extend(link_wishes)
                elif granted:
                    await (obey(("sort", None), paused) if moving == "sort" else obey("closet"))
                    finished += not moving
                    typed_back.extend(pressing)
                    pressing.clear()
                idle_since = monotonic()
            elif (kiln is not None and not (link.sealed or dug_in or postponed or resting) and not disturbed() and not food.hungry(body, diet)
                  and monotonic()-idle_since >= knowledge.policy["initiative"]["idle_seconds"] and to_smelt(kiln or None)):
                # He was told to smelt all there is, so he sees to the furnaces until that is done, also when he is to wait for orders otherwise.
                if link_wishes := await hear(0, resume="own"):
                    typed_back.extend(link_wishes)
                elif granted:
                    await obey(("smelt", kiln or None, 1))
                    finished += 1
                    typed_back.extend(pressing)
                    pressing.clear()
                else:
                    resting = True
                    await say("resting")
                idle_since = monotonic()
            elif (free and not (link.sealed or dug_in or postponed or resting) and not disturbed() and (not food.hungry(body, diet) or starving() and monotonic() < fasting)
                  and (eager or monotonic()-idle_since >= knowledge.policy["initiative"]["idle_seconds"])):
                eager = False
                look_up()
                if consider() or aspires():
                    # Nobody needs him, so he makes himself useful. The adapter limits how often.
                    if link_wishes := await hear(0, resume="own"):
                        typed_back.extend(link_wishes)
                    elif granted:
                        finished += await pursue()
                        if starving() and makes("bread", knowledge.policy["food"]["carry"]):
                            fasting = 0  # He has brought in enough wheat.
                        typed_back.extend(pressing)
                        pressing.clear()
                    else:
                        resting = True
                        await say("resting")
                idle_since = monotonic()
            if orders is not None and finished >= orders:
                break
        return 0
    except (RuntimeError, TimeoutError) as exc:
        config.comeback = knowledge.policy["comeback"]  # When to sign in again after staying alive that way.
        config.ended = "left" if isinstance(exc, Leaving) else "kicked" if "(kicked)" in str(exc) else "lost"
        note("ended", text=str(exc) or "The adapter gave no answer in time.")
        print("Live session ended.", exc or "The adapter gave no answer in time.")
        return 1
    except asyncio.CancelledError:
        note("ended", text="Signed out in the terminal." if enter and enter.is_set() else "Cancelled.")
        raise
    except Exception:
        note("ended", text=traceback.format_exc()[-2000:])
        raise
    finally:
        for task in advising:
            task.cancel()
        with contextlib.suppress(OSError):
            atlas.flush()  # What he saw last, also when he is signed out halfway.
        with contextlib.suppress(RuntimeError, ValueError, OSError):
            await link.close()


async def until_enter(config, cache):
    """Run until an empty line is entered. Other lines are orders."""
    typed = Lines()
    enter = asyncio.Event()
    returns = Returns(config)
    loop = asyncio.get_running_loop()

    def pressed():
        line = sys.stdin.readline().strip()
        if line and line.lower() not in ("exit", "quit"):
            typed.add(line[:256])
            return
        enter.set()
        session.cancel()

    async def stay():
        while True:
            config.ended = None
            code = await live_session(config, cache, enter=enter, typed=typed)
            if config.ended != "left" or not await returns.wait():
                return code

    session = asyncio.create_task(stay())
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
