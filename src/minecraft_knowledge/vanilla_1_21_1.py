"""Selected recipes checked against minecraft-data for Java 1.21.1."""
TABLE_PLANKS = 4

# Input item -> (output item, batch size). Only basic unstripped inputs for now.
PLANK_RECIPES = {
    "oak_log": ("oak_planks", 4),
    "spruce_log": ("spruce_planks", 4),
    "birch_log": ("birch_planks", 4),
    "jungle_log": ("jungle_planks", 4),
    "acacia_log": ("acacia_planks", 4),
    "cherry_log": ("cherry_planks", 4),
    "dark_oak_log": ("dark_oak_planks", 4),
    "mangrove_log": ("mangrove_planks", 4),
    "crimson_stem": ("crimson_planks", 4),
    "warped_stem": ("warped_planks", 4),
    "bamboo_block": ("bamboo_planks", 2),
}

# Resource -> (target selection rule, maximum additional items per order).
GATHER_RULES = {
    "cobblestone": ("mine", 4),
    "sand": ("raised", 4),
    "red_sand": ("raised", 4),
    "oak_log": ("adjacent_trunk", 1),
}

TREE_LOGS = frozenset(name for name in PLANK_RECIPES if name.endswith("_log"))
GATHER_RULES.update({name: ("adjacent_trunk", 1) for name in TREE_LOGS})
