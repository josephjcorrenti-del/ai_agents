"""Resolve mechanics, then default, world and agent policy. Anything invalid stops before use."""
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from ai_agent_core.records import load, merge
from ai_agent_core.schema import check

ROOT = Path(__file__).resolve().parents[2] / "knowledge"
# Overrides cannot raise these, even if a schema file is edited (decision 154).
LONG_ACTIONS = 400  # The same for mining somebody chose himself. The adapter allows 480 for everything.
MINE_ACTIONS = 240  # The rest of what he may do after an order is for the way back.
CEILINGS = {"objective_max": 16, "leg_steps": 5, "scout_legs": 12, "task_base": 200, "task_per_item": 25, "task_per_gather": 40}
GATHER_CEILINGS = {"farm": 4, "mine": 4, "raised": 4, "adjacent_trunk": 1, "hunt": 4, "forage": 16}
COME_CEILINGS = {"near": 4, "range": 64, "leg_steps": 10, "legs": 100, "refusals": 20}
FOOD_CEILINGS = {"carry": 16, "chests": 5, "range": 64}
HOME_CEILINGS = {"range": 160, "radius": 16, "legs": 100}
EXPEDITION_CEILINGS = {"step": 100, "rings": 4, "hop": 48, "actions": 280, "interruptions": 10}
ENGAGE_CEILINGS = {"patience": 100}
ENGAGE_HEALTH = 10  # No knowledge may start a fight below this.
GROVE_RANGE = 64
FARM_CEILINGS = {"seeds": 16, "range": 96, "rounds": 100, "search": 100}
TRAVEL_CEILINGS = {"first_swim": 16, "swim": 16, "drop": 2}
CHART_CEILINGS = {"reach": 600, "view": 6, "hop": 48, "out": 160, "leg": 28}
RANGE_CEILINGS = {"explore": 1200, "tunnels": 160, "caves": 110}
CHART_HEALTH, CHART_HUNGER = 12, 10  # Nobody swims out in worse shape than this.
DANGER_CEILINGS = {"steps": 10, "legs": 60, "interruptions": 10}
METHOD_CEILINGS = {"budget": 10, "legs": 12, "excavation_legs": 12, "minimum_legs": 12}
# Blocks that knowledge must always treat as hazards, and never as usable material.
FLUIDS = {"water", "lava"}
REQUIRED_HAZARDS = {"lava", "fire", "soul_fire", "magma_block", "powder_snow"}
SAFE_GROUPS = ("open", "gravity", "excavation_stable", "exposed_neighbor", "side_cut_neighbor",
               "loose_neighbor", "stump_soil", "station_floor", "station_wall", "water_plant", "field_soil", "patch_soil")


def require(condition, reason):
    if not condition:
        raise ValueError(f"Invalid knowledge: {reason}")


def check_mechanics(value):
    """References and contradictions that a schema cannot express."""
    recipes, gather, tools, blocks = (value[k] for k in ("recipes", "gather", "tools", "blocks"))
    planks = {rule["product"] for rule in value["wood"].values()}
    require(not set(value["found"]) & (set(recipes) | set(gather)), "a found item can be made or gathered")
    known = set(value["found"]) | set(recipes) | set(gather) | planks | set(value["wood"])
    require("$planks" in value["fuels"] and set(value["fuels"]) - {"$planks"} <= known, "a fuel is unknown")
    require(all(name in known and recipes.get(block, {}).get("inputs") == [{"item": name, "count": 9}] for name, block in value["packs"].items()), "a pack is not made of nine")
    require(value["wood"], "no wood")
    require(not planks & set(recipes), "a plank recipe is defined twice")
    for name, rule in recipes.items():
        for item in rule["inputs"]:
            require(item["item"] in ("$planks", "$log") or item["item"] in known, f"{name} needs unknown {item['item']}")
        require({x for pair in rule.get("or", {}).items() for x in pair} <= known, f"{name} takes an unknown item instead")
        require(rule.get("station") is None or rule["station"] in recipes, f"{name} has an unknown station")
    require(set(value["trees"]["saplings"].values()) <= set(value["wood"]), "a sapling grows into an unknown tree")
    for item, rule in gather.items():
        mine = rule["rule"] == "mine"
        require(mine == ("source" in rule) == ("tool" in rule), f"{item} gather rule is incomplete")
        require(not mine or rule["tool"] in tools, f"{item} needs an unknown tool class")
        require((rule["rule"] == "hunt") == ("animal" in rule), f"{item} hunting rule is incomplete")
        require((rule["rule"] == "forage") == ("plants" in rule), f"{item} foraging rule is incomplete")
        require(not set(rule.get("plants", ())) & (set(blocks["hazard"]) | FLUIDS), f"{item} comes from a hazard")
        require(rule["rule"] != "farm" or item in value["crops"], f"{item} is not a known crop")
        require(rule["rule"] != "adjacent_trunk" or item in value["wood"], f"{item} is not a known wood")
        require(rule.get("source", item) not in blocks["hazard"], f"{item} comes from a hazard")
    for name, members in value["families"].items():
        require(set(members) <= set(recipes) or set(members) <= set(gather), f"family {name} mixes or names unknown items")
    for name, crop in value["crops"].items():
        require((("ripe" in crop) != ("stem" in crop)) == ("seed" in crop) == ("soil" in crop) != ("keep" in crop) and ("stem" in crop) == ("attached" in crop), f"crop {name} is incomplete")
        require(gather.get(name, {}).get("rule") == "farm", f"crop {name} is not gathered by farming")
        require(not {crop["block"], crop.get("soil")} & (set(blocks["hazard"]) | FLUIDS), f"crop {name} grows on or as a hazard")
    for names in tools.values():
        require(set(names) <= set(recipes), "a tool has no recipe")
    require(REQUIRED_HAZARDS <= set(blocks["hazard"]), "a required hazard is missing")
    require(set(blocks["water_plant"]) <= set(blocks["impassable"]), "water_plant contains something one can walk on")
    for group in SAFE_GROUPS:
        require(not set(blocks[group]) & (set(blocks["hazard"]) | FLUIDS), f"{group} contains a hazard or fluid")


def families(mechanics, source):
    """Names such as "$bed" for any member of a family."""
    return {f"${name}" for name, members in mechanics["families"].items() if set(members) <= set(mechanics[source])}


def check_policy(value, mechanics):
    methods = value["methods"]
    for name, ceiling in CEILINGS.items():
        require(value[name] <= ceiling, f"{name} exceeds supported capability")
    for rule, limit in value["gather_limits"].items():
        require(limit <= GATHER_CEILINGS[rule], f"{rule} limit exceeds supported capability")
    for name, method in methods.items():
        for key, ceiling in METHOD_CEILINGS.items():
            require(method.get(key, 0) <= ceiling, f"{name} {key} exceeds supported capability")
        require(method.get("needs_budget_of", name) in methods, f"{name} depends on an unknown method")
        searching = method["use"] in ("search_exposed", "find_wood")
        require(searching == ("legs" in method), f"{name} has the wrong travel settings")
        require(method.get("minimum_legs", 0) <= min(method.get("legs", 12), method.get("excavation_legs", 12)),
                f"{name} minimum exceeds its travel limit")
    for situation, names in value["responses"].items():
        require(set(names) <= set(methods), f"{situation} names an unknown method")
        uses = {methods[name]["use"] for name in names}
        wood = situation in ("need.adjacent_trunk", "wood.unsuitable")
        require(uses <= ({"find_wood", "recover"} if wood else
                         {"cut_exposed", "search_exposed", "excavate", "recover", "pack_station", "find_site", "fetch_drop", "reclaim_station"}), f"{situation} uses an unsuitable method")
    for key in ("mixed_wood_products", "refuse_mixed_planks"):
        require(set(value[key]) <= set(mechanics["recipes"]), f"{key} names an unknown recipe")
    for kind, names in value["tool_preference"].items():
        require(set(names) == set(mechanics["tools"].get(kind, ())), f"{kind} preference must rank every known tool")
    for key, ceiling in COME_CEILINGS.items():
        require(value["requests"]["come"][key] <= ceiling, f"come {key} exceeds supported capability")
    for key, ceiling in HOME_CEILINGS.items():
        require(value["home"][key] <= ceiling, f"home {key} exceeds supported capability")
    require(set(value["requests"]["items"]["materials"].values()) <= {"$log", *mechanics["gather"], *families(mechanics, "gather")},
            "a material name means something that cannot be gathered")
    for key, ceiling in EXPEDITION_CEILINGS.items():
        require(value["expedition"][key] <= ceiling, f"expedition {key} exceeds supported capability")
    require(value["campaign"]["return_for"] in {*mechanics["recipes"], *families(mechanics, "recipes")},
            "materials are returned for an unknown recipe")
    for key, ceiling in TRAVEL_CEILINGS.items():
        require(value["travel"][key] <= ceiling, f"travel {key} exceeds supported capability")
    for key, ceiling in FARM_CEILINGS.items():
        require(value["farm"][key] <= ceiling, f"farm {key} exceeds supported capability")
    require(set(value["requests"]["items"]["crops"].values()) <= set(mechanics["crops"]), "a crop name means something that is not grown")
    initiative = value["initiative"]
    require(set(initiative["products"]) <= set(mechanics["recipes"]), "a product to have on hand has no recipe")
    require(set(initiative["tools"]) <= set(mechanics["recipes"]), "a tool to have on hand has no recipe")
    require(set(initiative["stocks"]) <= {"$log", *mechanics["gather"], *families(mechanics, "gather")}, "a stock to keep cannot be gathered")
    require(value["grove"]["near"] < value["grove"]["range"] and value["grove"]["range"] <= GROVE_RANGE, "the tree farm has no room")
    digging = value["mine"]
    places = value["discovery"]["places"]
    require(set(mechanics["origins"].values()) <= set(places), "something comes from a place without words")
    require({n for place in places.values() for n in place.get("needs", ())} <= {*mechanics["recipes"], *mechanics["gather"], *mechanics["found"]}, "a place needs something unknown")
    means, skills = value["means"], {*mechanics["skills"], "make", "dig", "fetch", "seek"}
    require(set(means["effort"]) == set(means["words"]) == skills and {*means["able"], *means["risk"]} <= skills, "a skill is unknown, or has no effort or words")
    require(set(digging["wants"]) == set(digging["depths"]) and set(digging["wants"]) <= {*mechanics["gather"], *mechanics["found"]}, "something to mine for is unknown")
    require({digging["pickaxe"], digging["shovel"], value["farm"]["hoe"]} <= set(mechanics["recipes"]), "a tool for the mine or the farm has no recipe")
    require(digging["pickaxe"] in mechanics["tools"]["hard_pickaxe"], "the pickaxe for the mine cannot break iron ore")
    require(digging["care"]["spare_above"] < digging["care"]["mend_above"] > digging["care"]["mend_at"], "tools would be put aside too early")
    require(digging["better"] in mechanics["recipes"] and digging["better"].endswith("_pickaxe"), "the better pickaxe for the mine has no recipe")
    require(all(n in mechanics["recipes"] and n.endswith("_pickaxe") for n in digging["swift"]), "a fast pickaxe for the mine has no recipe")
    require(digging["actions"] <= MINE_ACTIONS and digging["health"] > value["danger"]["leave_below"], "a trip to the mine would go too far")
    if "timing" in value:
        require(all(set(w["ask"]) <= set(value["timing"]["questions"]) for w in value["timing"]["work"].values()), "a kind of work asks a question that nobody knows")
        require(digging["actions"] <= value["timing"]["work"]["mine"].get("actions", 0) <= LONG_ACTIONS, "mining for a long time would leave too little for the way back")
    raws = {i["item"] for rule in mechanics["recipes"].values() if rule.get("smelt") for i in rule["inputs"]}
    require(set(value["smelting"]["metals"]) <= raws, "a metal to smelt has no recipe")
    require(set(value["chests"]["loose"]) <= set(mechanics["packs"]), "something to keep loose is never pressed")
    chart = value["chart"]
    for key, ceiling in CHART_CEILINGS.items():
        require(chart[key] <= ceiling, f"chart {key} exceeds supported capability")
    for kind, ceiling in RANGE_CEILINGS.items():
        require(all(step["far"] <= ceiling for step in value["ranges"]["steps"][kind]), f"range {kind} exceeds supported capability")
    require(chart["health"] >= CHART_HEALTH and chart["hunger"] >= CHART_HUNGER, "a voyage would start too weak")
    # He swims about two blocks a second, there and back.
    require(chart["daylight"] >= 25*chart["out"], "a voyage would not be over by nightfall")
    require(set(value["requests"]["located"]) <= set(value["requests"]["replies"]), "a located reply is unknown")
    danger, mobs = value["danger"], mechanics["mobs"]
    for key, ceiling in DANGER_CEILINGS.items():
        require(danger[key] <= ceiling, f"danger {key} exceeds supported capability")
    require(set(danger["keep"]) == set(mobs), "every known mob needs a distance to keep")
    require(all(name in mobs and "explodes" not in mobs[name] for name in danger["fight"]),
            "a mob to fight is unknown or explodes")
    charge = danger["charge"]
    require(set(charge["foes"]) <= set(danger["fight"]), "a mob to charge is not one to fight")
    require(charge["health"] > charge["stop"] > danger["leave_below"], "a charge would go on too badly hurt")
    engage = danger["engage"]
    require(set(engage["foes"]) <= set(danger["fight"]), "a mob to take on is not one to fight")
    require(engage["health"] >= ENGAGE_HEALTH and engage["health"] > danger["leave_below"], "a fight would start too badly hurt")
    for key, ceiling in ENGAGE_CEILINGS.items():
        require(engage[key] <= ceiling, f"engage {key} exceeds supported capability")
    local, explorers = value["expedition"]["local"], list(value["council"]["explorers"].values())
    require(local == sorted(local) and all(size < value["expedition"]["step"] for size in local), "local rings do not widen towards the first long one")
    require(len(set(explorers)) == len(explorers), "one explorer has two directions")
    food = value["food"]
    for key, ceiling in FOOD_CEILINGS.items():
        require(food[key] <= ceiling, f"food {key} exceeds supported capability")
    require(sorted(food["eat"]+food["avoid"]) == sorted(mechanics["foods"]), "every known food is either eaten or avoided")
    phrases = [text for texts in value["requests"]["phrases"].values() for text in texts]
    require(len(phrases) == len(set(phrases)), "a phrase means two things")
    require(set(value["requests"]["items"]["aliases"].values()) <= {*mechanics["recipes"], *families(mechanics, "recipes")}, "an alias names an unknown recipe")
    exploration = value["exploration"]
    require(exploration["clue_min_y"] <= exploration["clue_max_y"], "clue height range is reversed")


@dataclass(frozen=True)
class Knowledge:
    """One resolved view for one agent in one world. Treat it as read-only."""
    mechanics: dict
    policy: dict

    @property
    def version(self):
        return self.mechanics["scope"]["version"]

    @property
    def protocol(self):
        return self.mechanics["protocol"]

    @property
    def wood(self):
        return self.mechanics["wood"]

    @property
    def recipes(self):
        return self.mechanics["recipes"]

    @property
    def gather(self):
        return self.mechanics["gather"]

    @property
    def tools(self):
        return self.mechanics["tools"]

    @cached_property
    def blocks(self):
        return {name: frozenset(names) for name, names in self.mechanics["blocks"].items()}

    @cached_property
    def expanded(self):
        """Recipes worked out for each kind of wood, filled in on first use."""
        return {}

    @cached_property
    def planks(self):
        return tuple(rule["product"] for rule in self.wood.values())

    def gathered_by(self, rule):
        return tuple(item for item, entry in self.gather.items() if entry["rule"] == rule)

    @cached_property
    def blocks_gathered(self):
        """Items dug out of the ground or cut from trees, unlike those from animals."""
        return tuple(item for item, entry in self.gather.items() if entry["rule"] not in ("hunt", "farm", "forage"))

    @cached_property
    def tree_logs(self):
        return frozenset(self.gathered_by("adjacent_trunk"))

    def ore(self, item):
        """The block an item is mined from when that has to be searched for, else None."""
        source = self.gather.get(item, {}).get("source")
        return source if source in self.mechanics["sights"] else None

    def members(self, name):
        """The items a name like "$bed" stands for, preferred first."""
        if name == "$log":
            return tuple(self.gathered_by("adjacent_trunk"))
        return tuple(self.mechanics["families"][name[1:]]) if name.startswith("$") else (name,)

    def limit(self, item):
        return self.policy["gather_limits"][self.gather[item]["rule"]]

    def raw_materials(self, product):
        """Every gathered item reachable through the recipe tree."""
        found, queue = set(), [product]
        while queue:
            name = queue.pop()
            if name in found:
                continue
            found.add(name)
            rule = self.recipes.get(name)
            if rule:
                queue += [i["item"] for i in rule["inputs"]] + ([rule["station"]] if "station" in rule else [])
        return found & set(self.gather)


def compose(mechanics, policy, overrides, root=ROOT):
    schemas = {name: load(root, f"schemas/{name}.schema.json") for name in ("mechanics", "policy", "override")}
    check(mechanics, schemas["mechanics"])
    check_mechanics(mechanics)
    check(policy, schemas["policy"])
    check_policy(policy, mechanics)
    order = []
    for override in overrides:
        check(override, schemas["override"])
        order.append(override["scope"]["layer"])
        require(not {"schema_version", "kind", "scope"} & set(override["policy"]), "an override cannot change identity")
        policy = merge(policy, override["policy"])
    require(order == [layer for layer in ("world", "agent") if layer in order], "overrides are out of order")
    check(policy, schemas["policy"])
    check_policy(policy, mechanics)
    return Knowledge(mechanics, policy)


def extend(knowledge, recipes, found, root=ROOT):
    """The same knowledge with more recipes. They have to pass the same checks."""
    mechanics = dict(knowledge.mechanics, recipes=knowledge.recipes | recipes, found=sorted(found))
    check(mechanics, load(root, "schemas/mechanics.schema.json"))
    check_mechanics(mechanics)
    return Knowledge(mechanics, knowledge.policy)


def supported(root=ROOT):
    index = load(root, "index.json")
    check(index, load(root, "schemas/index.schema.json"))
    return index


def override(root, layer, name):
    if not name.replace("_", "").isalnum() or not name.isascii():
        raise ValueError("Invalid knowledge identifier")
    value = load(root, f"{layer}s/{name}.json")
    require(value.get("scope", {}).get("id") == name and value["scope"].get("layer") == layer, "override scope mismatch")
    return value


def resolve(version=None, *, edition=None, rules=None, world=None, agent=None, root=ROOT):
    """World overrides are optional. A named agent must have its file."""
    index = supported(root)
    scope = dict(index["default"])
    scope.update({k: v for k, v in dict(version=version, edition=edition, rules=rules).items() if v is not None})
    entry = next((e for e in index["mechanics"] if e["scope"] == scope), None)
    if entry is None:
        raise ValueError(f"Unsupported knowledge scope: {scope}")
    mechanics = load(root, entry["file"])
    require(mechanics.get("scope") == scope, "mechanics scope mismatch")
    layers = []
    if world is not None and (Path(root) / "worlds" / f"{world}.json").is_file():
        layers.append(override(root, "world", world))
    if agent is not None:
        layers.append(override(root, "agent", agent))
    policy = load(root, index["policy"]) | ({"timing": load(root, index["timing"])} if "timing" in index else {})
    return compose(mechanics, policy, layers, root)
