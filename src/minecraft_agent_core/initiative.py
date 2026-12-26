"""What an agent can usefully do when nobody needs it. Proposes only. Nothing here acts."""
import json
import os
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


@dataclass(frozen=True)
class Idea:
    kind: str           # trees, farm, tidy, make, tool or stock
    goal: str = ""      # The item it is about.
    quantity: int = 1
    have: int = 0       # What there is of it now.

    @property
    def key(self):
        return f"{self.kind} {self.goal}".strip()


class Diary:
    """When each idea was last carried out or failed, kept between sessions."""
    def __init__(self, path=None):
        self.path, self.due, self.misses = path and Path(path), {}, {}
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.due = {str(key): datetime.fromisoformat(when).astimezone(timezone.utc) for key, when in value["due"].items()}
                self.misses = {str(key): int(n) for key, n in value.get("misses", {}).items()}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self.due, self.misses = {}, {}

    def rests(self, key, now=None):
        return key in self.due and (now or datetime.now(timezone.utc)) < self.due[key]

    def missed(self, key, minutes, now=None):
        """Nothing came of it. Leave it alone, each time twice as long, up to a day."""
        misses = self.misses.get(key, 0)
        self.misses[key] = misses+1
        self.rest(key, min(minutes * 2**min(misses, 10), 1440), now, True)

    def rest(self, key, minutes, now=None, missed=False):
        """Leave an idea alone for a while."""
        if not missed:
            self.misses.pop(key, None)
        self.due[key] = (now or datetime.now(timezone.utc)) + timedelta(minutes=minutes)
        if self.path:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(dict(version=1, due={k: v.isoformat(timespec="seconds") for k, v in self.due.items()}, misses=self.misses), indent=1) + "\n",
                             encoding="utf-8")
            os.replace(draft, self.path)


def surplus(carried, knowledge):
    """What he carries and does not need on him. Tools, weapons, food and the listed supplies stay."""
    rules, mechanics = knowledge.policy["initiative"], knowledge.mechanics
    tools = {name for names in mechanics["tools"].values() for name in names} | set(mechanics["weapons"])
    keep = dict.fromkeys(tools, 1) | dict.fromkeys(knowledge.policy["food"]["eat"], knowledge.policy["food"]["carry"])
    keep |= dict.fromkeys(knowledge.members("$bed"), 1) if "bed" in mechanics["families"] else {}
    keep |= rules["keep"]
    return {name: n-keep.get(name, 0) for name, n in carried.items() if n > keep.get(name, 0)}


def ideas(carried, stored, farms, knowledge, diary, craft):
    """Everything worth doing now, best first. `stored` is what the chests at home hold, `farms` whether crops are known near home,
    `craft` tells whether so many of an item can be made from what there is."""
    rules, found = knowledge.policy["initiative"], []
    if any(owned_sapling in knowledge.mechanics["trees"]["saplings"] for owned_sapling in (*carried, *stored)):
        found.append(Idea("trees"))
    if farms:
        found.append(Idea("farm"))
    if sum(surplus(carried, knowledge).values()) >= rules["clutter"]:
        found.append(Idea("tidy"))
    found += [Idea("tool", name) for name in rules["tools"] if not carried.get(name) and craft(name, 1)]
    owned = Counter(stored)
    for goal, least in rules["products"].items():
        have = owned[goal] + carried.get(goal, 0)
        # As many as there is material for. Nothing is gathered for it.
        count = next((n for n in range(min(knowledge.policy["objective_max"], least-have), 0, -1) if craft(goal, n)), 0)
        if count:
            found.append(Idea("make", goal, count, have))
    seeds = {crop.get("seed") for crop in knowledge.mechanics["crops"].values()}
    for goal, least in rules["stocks"].items():
        have = sum(owned[name] for name in knowledge.members(goal))
        if have < least and (farms or goal not in seeds):
            found.append(Idea("stock", goal, min(knowledge.policy["objective_max"], least-have), have))
    found = [idea for idea in found if not diary.rests(idea.key)]
    order = rules["priority"]
    # Of several stocks, the one that is lowest for what is wanted comes first.
    return sorted(found, key=lambda i: (order.index(i.kind), i.have/rules["stocks"][i.goal] if i.kind == "stock" else 0))
