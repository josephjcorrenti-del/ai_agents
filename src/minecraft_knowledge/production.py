"""Expand version-specific recipes for one kind of wood."""
from dataclasses import dataclass
from .vanilla import DEFAULT


@dataclass(frozen=True)
class Recipe:
    product: str
    made: int
    inputs: tuple
    station: str | None = None


def wood_recipes(raw, knowledge=None):
    knowledge = knowledge or DEFAULT
    if raw not in knowledge.expanded:
        knowledge.expanded[raw] = expand_wood(raw, knowledge)
    return dict(knowledge.expanded[raw])


def expand_wood(raw, knowledge):
    wood = knowledge.wood[raw]
    planks = wood["product"]
    recipes = {planks: Recipe(planks, wood["made"], ((raw, 1),))}
    for product, rule in knowledge.recipes.items():
        inputs = tuple(({"$planks": planks, "$log": raw}.get(i["item"], i["item"]), i["count"]) for i in rule["inputs"])
        recipes[product] = Recipe(product, rule["made"], inputs, rule.get("station"))
    return recipes
