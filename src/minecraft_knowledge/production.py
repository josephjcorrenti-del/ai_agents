"""Inventory transformations for supported Java 1.21.1 recipes."""
from dataclasses import dataclass
from .vanilla_1_21_1 import PLANK_RECIPES, TABLE_PLANKS


@dataclass(frozen=True)
class Recipe:
    product: str
    made: int
    inputs: tuple
    station: str | None = None


def wood_recipes(raw):
    planks, batch = PLANK_RECIPES[raw]
    return {r.product: r for r in (
        Recipe(planks, batch, ((raw, 1),)),
        Recipe("stick", 4, ((planks, 2),)),
        Recipe("crafting_table", 1, ((planks, TABLE_PLANKS),)),
        Recipe("wooden_pickaxe", 1, ((planks, 3), ("stick", 2)), "crafting_table"),
        Recipe("stone_pickaxe", 1, (("cobblestone", 3), ("stick", 2)), "crafting_table"),
    )}
