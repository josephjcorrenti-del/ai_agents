"""Plan batches against a disposable inventory. Only the next action is authorized."""
from collections import Counter
from itertools import product as product_of
from ai_agent_core.choice import rank
from dataclasses import dataclass, replace
from minecraft_knowledge.production import wood_recipes
from minecraft_knowledge.vanilla import DEFAULT


@dataclass(frozen=True)
class Step:
    action: str
    product: str
    inputs: tuple
    made: int
    station: str | None = None

    def apply(self, stock):
        after = Counter(stock)
        for name, amount in self.inputs:
            after[name] -= amount
            if after[name] < 0:
                raise ValueError("Insufficient ingredients")
        after[self.product] += self.made
        return dict(+after)


class Lacking(ValueError):
    """Nothing the agents do brings these things."""
    def __init__(self, items):
        super().__init__("No way to get " + ", ".join(f"{n} {name.replace('_', ' ')}" for name, n in items.items()))
        self.items = dict(items)


class RecipeCycle(ValueError):
    """A product would be needed to make itself."""


def expand(stock, product, target, recipes, available=(), knowledge=None, *, tools=None, worn=()):
    """Generate steps in dependency order. Required tools are prerequisites like any other."""
    knowledge = knowledge or DEFAULT
    limit = knowledge.policy["objective_max"]
    if type(target) is not int or not 1 <= target <= limit or product not in recipes and product not in knowledge.gather and product not in knowledge.planks:
        raise ValueError("Unsupported production order")
    pool, stations, steps = Counter(stock), set(available), []
    usable = {name for name in pool if pool[name] > 0} - set(worn)

    def equip(kind, ancestors):
        """Make one tool of this kind, skipping any that would need itself first."""
        if usable & set(knowledge.tools[kind]):
            return
        for tool in (tools or knowledge.policy["tool_preference"])[kind]:
            saved = pool.copy(), stations.copy(), steps.copy()
            try:
                supply(tool, pool[tool] + 1, ancestors)
            except RecipeCycle:
                pool.clear(), pool.update(saved[0])
                stations.clear(), stations.update(saved[1])
                steps[:] = saved[2]
                continue
            usable.add(tool)
            return
        raise RecipeCycle(f"No {kind} can be made without already having one")

    def supply(name, needed, ancestors):
        if name in ancestors:
            raise RecipeCycle("Recipe cycle")
        while pool[name] < needed:
            rule = recipes.get(name)
            if not rule:
                if kind := knowledge.gather.get(name, {}).get("tool"):
                    equip(kind, ancestors | {name})
                steps.append(Step("gather", name, (), 1))
                pool[name] += 1
                continue
            if rule.made < 1 or rule.product != name:
                raise ValueError("Invalid recipe")
            chain = ancestors | {name}
            # Reserve ingredients as they are produced so sibling needs cannot reuse them.
            for item, count in rule.inputs:
                supply(item, count, chain)
                pool[item] -= count
            if rule.station and rule.station not in stations:
                supply(rule.station, 1, chain)
                pool[rule.station] -= 1
                stations.add(rule.station)
                steps.append(Step("place", rule.station, ((rule.station, 1),), 0))
            pool[name] += rule.made
            steps.append(Step("craft", name, rule.inputs, rule.made, rule.station))

    supply(product, target, set())
    return steps


def tool_orders(preference):
    """Try each tool first in turn. The preferred order breaks ties between equal plans."""
    kinds = list(preference)
    for firsts in product_of(*(preference[kind] for kind in kinds)):
        yield {kind: [first] + [t for t in preference[kind] if t != first] for kind, first in zip(kinds, firsts)}


def production(stock, product, target, table=False, knowledge=None, *, worn=(),
               sources=("mine", "adjacent_trunk")):
    """Compare wood sources and tools. A table in the world counts as an available station."""
    knowledge = knowledge or DEFAULT
    policy, gather = knowledge.policy, knowledge.gather
    stations = set(table) if isinstance(table, (set, frozenset)) else {"crafting_table"} if table else ()
    options, lacking = [], []
    for raw in knowledge.wood:
        if product in knowledge.planks and product != knowledge.wood[raw]["product"]:
            continue
        # Intermediate wood parts may come from a different species than the product.
        for part_raw in (knowledge.wood if product in policy["mixed_wood_products"] else (raw,)):
            rules, parts = wood_recipes(raw, knowledge), wood_recipes(part_raw, knowledge)
            planks = knowledge.wood[part_raw]["product"]
            rules.setdefault(planks, parts[planks])
            for item, _ in rules[product].inputs if product in rules else ():
                if item in knowledge.recipes:
                    rules[item] = parts[item]
            # Some recipes take one thing or another, such as charcoal for coal.
            other = knowledge.recipes.get(product, {}).get("or")
            swapped = other and rules | {product: replace(rules[product], inputs=tuple((other.get(n, n), c) for n, c in rules[product].inputs))}
            for tools, rules in ((t, r) for r in (rules, swapped) if r for t in tool_orders(policy["tool_preference"])):
                steps = expand(stock, product, target, rules, stations, knowledge, tools=tools, worn=worn)
                wanted = [s.product for s in steps if s.action == "gather"]
                # Loose blocks and animals are gathered on request only, never as an unplanned prerequisite.
                if all(name in gather and gather[name]["rule"] in {*sources, gather.get(product, {}).get("rule")} for name in wanted):
                    metrics = {"gather_count": len(wanted), "step_count": len(steps)}
                    options.append((rank(metrics, policy["production_priority"]), steps))
                else:
                    lacking.append(Counter(name for name in wanted if name not in gather or gather[name]["rule"] not in sources))
    if not options and (least := min(lacking, key=lambda short: (len(short), sum(short.values())), default=None)):
        raise Lacking(least)
    if not options:
        raise ValueError("No supported source for this order")
    return min(options, key=lambda opt: opt[0])[1]
