"""The keeper's recipe book, which the planner uses: what the server says can be made. It adds to shared knowledge and never replaces the rules of play."""
import json
import os
from collections import Counter
from pathlib import Path

from minecraft_knowledge.resolver import extend

GRID = ("shaped", "loose")  # Made by hand or at a crafting table. The rest can only be looked up.


class Cookbook:
    def __init__(self, path=None):
        self.path, self.recipes, self.strange = path and Path(path), [], 0
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.recipes, self.strange = list(value["recipes"]), int(value["strange"])
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def take(self, pages):
        """Keep what the server reported, page by page. Return whether it differs from the last time."""
        recipes = [dict(entry, cells=[page["sets"][i] for i in entry["cells"]]) for page in pages for entry in page["recipes"]]
        strange = pages[0]["strange"]
        if (recipes, strange) == (self.recipes, self.strange):
            return False
        self.recipes, self.strange = recipes, strange
        if self.path:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(dict(version=1, recipes=recipes, strange=strange), separators=(",", ":")), encoding="utf-8")
            os.replace(draft, self.path)
        return True

    @property
    def added(self):
        """How many recipes a data pack or mod brings."""
        return sum(not entry["own"] for entry in self.recipes)

    def teach(self, knowledge):
        """The same knowledge with the recipes of this server. Rules that would not pass the usual checks are left out as a whole."""
        recipes, found = learned(self.recipes, knowledge)
        return extend(knowledge, recipes, found) if recipes else knowledge

    def lookup(self, item, knowledge):
        """How many one round makes, what goes in, and where: hand, table, furnace or smithing. None when nobody knows."""
        if rule := knowledge.recipes.get(item):
            hot = rule.get("smelt")
            inputs = {i["item"].removeprefix("$"): i["count"] for i in rule["inputs"][:1 if hot else None]}
            return rule["made"], inputs, "furnace" if hot else "table" if rule.get("station") else "hand"
        for entry in self.recipes:
            if entry["makes"] == item:
                inputs = dict(Counter(options[0] for options in entry["cells"] if options))
                place = dict(smelted="furnace", smithed="smithing").get(entry["kind"], "table" if table(entry) else "hand")
                return entry["made"], inputs, place
        return None


def table(entry):
    """Whether it takes the larger grid of a crafting table."""
    width, cells = entry["width"], entry["cells"]
    return width > 2 or len(cells) > 2*width if width else len(cells) > 4


def fits(cells, items, planks):
    """Whether exactly these items fill the cells of a recipe."""
    cells = [set(options) for options in cells if options]
    if len(cells) != sum(items.values()):
        return False

    def place(i, left):
        if i == len(cells):
            return True
        return any(n and (planks <= cells[i] if name == "$planks" else name in cells[i]) and place(i+1, left | {name: n-1})
                   for name, n in left.items())
    return place(0, dict(items))


def convert(entry, known, knowledge):
    """One recipe as a rule, made from things already known. None when something else is needed."""
    planks, inputs, leaves = set(knowledge.planks), Counter(), set(knowledge.mechanics["leftovers"])
    for options in entry["cells"]:
        if not options:
            continue
        if planks <= set(options):
            inputs["$planks"] += 1
            continue
        usable = [name for name in options if name in known and name not in leaves]
        if not usable:
            return None
        # One kind for the whole recipe if possible, and rather something he can get himself.
        inputs[min(usable, key=lambda n: (n not in inputs, n not in knowledge.gather, n not in knowledge.recipes))] += 1
    if not inputs or not 1 <= entry["made"] <= 64:
        return None
    return dict(made=entry["made"], inputs=[dict(item=name, count=n) for name, n in inputs.items()]) | (dict(station="crafting_table") if table(entry) else {})


def needs(rule, recipes):
    """Everything that goes into a rule, down to the raw things."""
    seen, queue = set(), [rule]
    while queue:
        rule = queue.pop()
        for name in [i["item"] for i in rule["inputs"]] + ([rule["station"]] if "station" in rule else []):
            if name not in seen:
                seen.add(name)
                queue += [recipes[name]] if name in recipes else []
    return seen


def learned(entries, knowledge):
    """Rules for what shared knowledge lacks or has differently, and things now known that can only be found."""
    base, planks = knowledge.recipes, set(knowledge.planks)
    raw, found = set(knowledge.gather) | set(knowledge.wood) | planks, set(knowledge.mechanics["found"])
    known, options = raw | found | set(base), {}
    for entry in entries:
        # The game can turn a block of leather back into leather. That is no way to come by leather, unless a mod adds one.
        if entry["kind"] in GRID and entry["makes"] not in raw and not (entry["own"] and entry["makes"] in found):
            options.setdefault(entry["makes"], []).append(entry)
    new = {}
    for product in sorted(set(options) & set(base)):
        rule, ways = base[product], options.pop(product)
        inputs = {i["item"]: i["count"] for i in rule["inputs"]}
        if rule.get("smelt") or any(e["made"] == rule["made"] and fits(e["cells"], inputs, planks) for e in ways):
            continue
        changed = (convert(e, known-{product}, knowledge) for e in ways)
        if better := next((r for r in changed if r and product not in needs(r, base | new)), None):
            new[product] = better
    lacking, leaves = set(), set(knowledge.mechanics["leftovers"])
    # Only from what is known already, so that nothing is ever needed to make itself.
    while options:
        known = (raw | found | set(base) | lacking | set(new)) - set(options)
        ready = {product: rule for product, ways in options.items() if (rule := next(filter(None, (convert(e, known, knowledge) for e in ways)), None))}
        if ready:
            new |= ready
            options = {product: ways for product, ways in options.items() if product not in ready}
            continue
        missing = Counter(choice[0] for ways in options.values() for e in ways for choice in e["cells"] if choice and not known & set(choice) and not set(choice) & leaves)
        if not missing:
            break
        name = min(missing, key=lambda n: (n in options, -missing[n], n))
        lacking.add(name)
        options.pop(name, None)
    return new, (found | lacking) - set(new)
