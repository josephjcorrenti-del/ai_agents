"""Plan batches against a disposable inventory. Only the next action is authorized."""
from collections import Counter
from ai_agent_core.choice import rank
from dataclasses import dataclass
from minecraft_knowledge.production import wood_recipes
from minecraft_knowledge.vanilla import PLANK_RECIPES, TREE_LOGS, POLICY, GATHER_RULES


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


def expand(stock, product, target, recipes, available=()):
    if type(target) is not int or not 1 <= target <= POLICY["objective_max"] or product not in recipes:
        raise ValueError("Unsupported production order")
    pool, stations, steps = Counter(stock), set(available), []

    def supply(name, needed, ancestors):
        if name in ancestors:
            raise ValueError("Recipe cycle")
        while pool[name] < needed:
            rule = recipes.get(name)
            if not rule:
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


def production(stock, product, target, table=False):
    options = []
    for raw in PLANK_RECIPES:
        # Sticks may come from a different species than the pickaxe head.
        for stick_raw in (PLANK_RECIPES if product in POLICY["mixed_stick_products"] else (raw,)):
            rules = wood_recipes(raw)
            extra = wood_recipes(stick_raw)
            planks = PLANK_RECIPES[stick_raw][0]
            rules.update({planks: extra[planks], "stick": extra["stick"]})
            steps = expand(stock, product, target, rules, {"crafting_table"} if table else ())
            gather = [s.product for s in steps if s.action == "gather"]
            if all(name in GATHER_RULES and (name in TREE_LOGS or GATHER_RULES[name][0] == "mine") for name in gather):
                metrics = {"gather_count": len(gather), "step_count": len(steps)}
                options.append((rank(metrics, POLICY["production_priority"]), steps))
    return min(options, key=lambda opt: opt[0])[1]
