"""Inventory transformations for supported Java 1.21.1 recipes."""
from dataclasses import dataclass
from .vanilla import PLANK_RECIPES, RECIPES


@dataclass(frozen=True)
class Recipe:
    product: str
    made: int
    inputs: tuple
    station: str | None = None


def wood_recipes(raw):
    planks, batch = PLANK_RECIPES[raw]
    recipes = {planks: Recipe(planks, batch, ((raw, 1),))}
    for product, rule in RECIPES.items():
        inputs = tuple((planks if item == "$planks" else item, count)
                       for item, count in rule["inputs"])
        recipes[product] = Recipe(product, rule["made"], inputs, rule.get("station"))
    return recipes
