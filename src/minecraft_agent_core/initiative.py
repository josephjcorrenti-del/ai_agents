"""What an agent can usefully do when nobody needs it. Proposes only. Nothing here acts."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone



@dataclass(frozen=True)
class Idea:
    kind: str           # trees, farm, tidy, smelt, press, sort, make, tool, mine or stock
    goal: str = ""      # The item it is about.
    quantity: int = 1
    have: int = 0       # What there is of it now.

    @property
    def key(self):
        return self.kind if self.kind == "mine" else f"{self.kind} {self.goal}".strip()


def surplus(carried, knowledge):
    """What he carries and does not need on him. Tools, weapons, food and the listed supplies stay."""
    rules, mechanics = knowledge.policy["initiative"], knowledge.mechanics
    tools = {name for names in mechanics["tools"].values() for name in names} | set(mechanics["weapons"])
    keep = dict.fromkeys(tools, 1) | dict.fromkeys(knowledge.policy["food"]["eat"], knowledge.policy["food"]["carry"])
    keep |= dict.fromkeys(knowledge.members("$bed"), 1) if "bed" in mechanics["families"] else {}
    keep |= rules["keep"]
    # Whatever is missing in dirt to close himself in at night he keeps in cobblestone.
    keep["cobblestone"] = max(keep.get("cobblestone", 0), knowledge.policy["shelter"]["blocks"]-carried.get("dirt", 0))
    return {name: n-keep.get(name, 0) for name, n in carried.items() if n > keep.get(name, 0)}


def fed(stock, knowledge):
    return any(stock.get(name) for name in knowledge.policy["food"]["eat"])


def pressing(idea, fed, knowledge):
    """Short jobs, and food when there is none, do not wait for anything else. No model is asked about them either."""
    return idea.kind in knowledge.policy["initiative"]["first"] or not fed and (idea.kind == "farm" or idea.goal in knowledge.policy["food"]["eat"])


def ideas(carried, stored, farms, knowledge, diary, craft, ore=None, elsewhere=None, press=None, sort=None, trees=False, smelt=None):
    """Everything worth doing now, best first. `stored` is what the chests at home hold, `farms` whether crops are known near home,
    `craft` tells whether so many of an item can be made from what there is, `ore` what to go mining for, if there is a mine he knows,
    `trees` whether some stand at the tree farm, `smelt` which metal the furnaces wait for, `elsewhere` what lies in the outposts. That need not be gathered again, but it is not at hand either."""
    rules, found = knowledge.policy["initiative"], []
    if trees or any(owned_sapling in knowledge.mechanics["trees"]["saplings"] for owned_sapling in (*carried, *stored)):
        found.append(Idea("trees"))
    if farms:
        found.append(Idea("farm"))
    if sum(surplus(carried, knowledge).values()) >= rules["clutter"]:
        found.append(Idea("tidy"))
    if smelt:
        found.append(Idea("smelt", smelt))
    if press:
        found.append(Idea("press", press))
    if sort:
        found.append(Idea("sort", sort))
    found += [Idea("tool", name) for name in rules["tools"] if not carried.get(name) and craft(name, 1 if stored.get(name) else rules["enough"])]
    owned, all_there = Counter(stored), Counter(stored) + Counter(elsewhere or {})
    for goal, least in rules["products"].items():
        same = rules["same"].get(goal)
        have = owned[goal] + carried.get(goal, 0) + (owned[same] + carried.get(same, 0) if same else 0)
        # As many as there is material for. Nothing is gathered for it.
        count = next((n for n in range(min(knowledge.policy["objective_max"], least-have), 0, -1) if craft(goal, n)), 0)
        if count:
            found.append(Idea("make", goal, count, have))
    seeds = {crop.get("seed") for crop in knowledge.mechanics["crops"].values()}
    for goal, least in rules["stocks"].items():
        have = sum(all_there[name] for name in (*knowledge.members(goal), *filter(None, [rules["same"].get(goal)])))
        if have < least and (farms or goal not in seeds):
            found.append(Idea("stock", goal, min(knowledge.policy["objective_max"], least-have), have))
    found.append(Idea("explore"))
    found = [idea for idea in found if not diary.rests(idea.key)]
    if ore and not diary.rests("mine"):
        found.append(Idea("mine", ore, 1, all_there[ore] + carried.get(ore, 0)))
    found = [idea for idea in found if idea.kind in rules["priority"]]  # Not every agent does every kind of work.
    order, never = rules["priority"], datetime.min.replace(tzinfo=timezone.utc)
    eats = fed(owned + Counter(carried), knowledge)

    def turn(idea):
        """What presses comes first. Everything else takes turns: what was done longest ago comes first."""
        hurry = pressing(idea, eats, knowledge)
        return not hurry, diary.last.get(idea.kind, never) if not hurry else never

    # Of several stocks, the one that is lowest for what is wanted comes first.
    return sorted(found, key=lambda i: (*turn(i), order.index(i.kind), i.have/rules["stocks"][i.goal] if i.kind == "stock" else 0))
