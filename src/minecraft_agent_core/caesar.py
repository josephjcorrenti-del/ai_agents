"""The planner without a body. Works a goal back to what is missing and hands out one assignment at a time."""
from collections import Counter
from dataclasses import dataclass, field

from ai_agent_core.choice import rank
from .danger import weapon
from .production import production


@dataclass
class Orders:
    product: str
    steps: list
    hunt: dict = field(default_factory=dict)      # Item to units still to be won from animals.
    withdraw: dict = field(default_factory=dict)  # Item to units to take out of the chests at home.
    gather: dict = field(default_factory=dict)    # Item to units of everything else.

    @property
    def missing(self):
        return self.hunt | self.gather


def returnable(goal, quantity, carried, knowledge):
    """Carried materials for a goal, to be put with the rest before the count. Logs only when planks are short."""
    names = set()
    for product in knowledge.members(goal):
        for part in knowledge.recipes.get(product, {}).get("inputs", ()):
            if part["item"] != "$planks":
                names.add(part["item"])
                continue
            names.update(knowledge.planks)
            # One recipe takes one kind of planks.
            if max(carried.get(p, 0) for p in knowledge.planks) < part["count"]*quantity:
                names.update(knowledge.wood)
    return {name: count for name, count in carried.items() if name in names and count > 0}


def shortfall(steps, product, quantity):
    """Units each item must already be in stock for the steps to work out."""
    pool, needed = Counter(), Counter()
    for step in steps:
        for name, count in step.inputs:
            pool[name] -= count
            needed[name] = max(needed[name], -pool[name])
        pool[step.product] += step.made
    needed[product] = max(needed[product], quantity-pool[product])
    return needed


def orders(product, quantity, carried, stored, knowledge, table=False):
    """Plan one product from everything we own. Raises ValueError when it cannot be made."""
    steps = production(dict(Counter(carried)+Counter(stored)), product, quantity, table, knowledge,
                       sources=("mine", "adjacent_trunk", "hunt", "farm", "raised"))
    result = Orders(product, steps)
    for name, count in Counter(s.product for s in steps if s.action == "gather").items():
        rule = knowledge.gather[name]
        (result.hunt if rule["rule"] == "hunt" else result.gather)[name] = count
        tools = knowledge.tools.get(rule.get("tool"), ())
        # A tool in the chest is no use to the one who has to dig.
        if tools and not any(carried.get(t) for t in tools) and (kept := next((t for t in tools if stored.get(t)), None)):
            result.withdraw[kept] = 1
    for name, count in shortfall(steps, product, quantity).items():
        if (short := min(count-carried.get(name, 0), stored.get(name, 0))) > 0:
            result.withdraw[name] = max(short, result.withdraw.get(name, 0))
    return result


def better_weapon(carried, spare, knowledge, table=False):
    """A stronger weapon he can make at once from what he carries. `spare` tells whether the goal can do without the rest."""
    weapons = knowledge.mechanics["weapons"]

    def worth(name):
        return weapons[name]["damage"] / max(10, weapons[name]["cooldown"]) if name else 0

    held = weapon(carried, weapons)
    for name in sorted((n for n in weapons if n in knowledge.recipes and worth(n) > worth(held)), key=worth, reverse=True):
        try:
            steps = production(dict(carried), name, 1, table, knowledge, sources=())
        except ValueError:
            continue
        if any(s.action == "gather" or knowledge.recipes.get(s.product, {}).get("smelt") for s in steps):
            continue
        left = Counter(carried)
        for step in steps:
            left.subtract(dict(step.inputs))
            left[step.product] += step.made
        if min(left.values()) >= 0 and spare({n: c for n, c in left.items() if c}):
            return name
    return None


def decide(goal, quantity, carried, stored, seen, knowledge, table=False):
    """Choose among the kinds of a product, such as beds in every colour. `seen` counts items on known animals."""
    options = []
    kinds = knowledge.members(goal)
    for order, product in enumerate(kinds):
        plan = orders(product, quantity, carried, stored, knowledge, table)
        metrics = dict(unseen=sum(max(0, n-seen.get(name, 0)) for name, n in plan.hunt.items()),
                       hunt_count=sum(plan.hunt.values()), gather_count=sum(plan.gather.values()),
                       step_count=len(plan.steps), preference=order)
        options.append((rank(metrics, knowledge.policy["campaign_priority"]), order, plan))
    return min(options, key=lambda option: option[:2])[2]
