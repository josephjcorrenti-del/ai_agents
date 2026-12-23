"""Resolve the supported vanilla knowledge scope; unsupported scopes fail closed."""
import json
import math
from pathlib import Path

DATA = Path(__file__).with_name('data')


def load(name):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'Duplicate knowledge key: {key}')
            result[key] = value
        return result
    with (DATA / name).open(encoding='utf-8') as stream:
        value = json.load(stream, object_pairs_hook=unique)
    if not isinstance(value, dict) or type(value.get('schema_version')) is not int or value['schema_version'] != 1:
        raise ValueError('Unsupported knowledge schema')
    return value


def resolve(version='1.21.1', edition='java', rules='vanilla'):
    if (version, edition, rules) != ('1.21.1', 'java', 'vanilla'):
        raise ValueError('Unsupported knowledge scope')
    value = load('java-1.21.1.json')
    if value['scope'] != dict(domain='minecraft', edition=edition, version=version, rules=rules):
        raise ValueError('Knowledge scope mismatch')
    return value


KNOWLEDGE = resolve()
PLANK_RECIPES = {k: tuple(v) for k, v in KNOWLEDGE['plank_recipes'].items()}
GATHER_RULES = {k: tuple(v) for k, v in KNOWLEDGE['gather_rules'].items()}
TREE_LOGS = frozenset(k for k in PLANK_RECIPES if k.endswith('_log'))
RECIPES = KNOWLEDGE['recipes']
TABLE_PLANKS = RECIPES['crafting_table']['inputs'][0][1]
def validate_policy(value):
    if value.get("scope") != {"domain": "minecraft", "policy": "production"}:
        raise ValueError("Policy scope mismatch")
    def positive(number):
        return type(number) in (int, float) and math.isfinite(number) and number > 0
    for key in ("objective_max", "task_base", "task_per_item", "wood_legs", "wood_extra_searches",
                "table_searches", "stone_legs", "excavation_search_legs", "excavation_attempts",
                "stone_search_attempts", "recovery_attempts", "wood_alternatives", "scout_legs", "leg_steps"):
        if type(value.get(key)) is not int or value[key] < 1:
            raise ValueError(f"Invalid policy budget: {key}")
    if value["objective_max"] > 4 or value["leg_steps"] > 5:
        raise ValueError("Policy exceeds supported capability")
    def priorities(actual, expected):
        if not isinstance(actual, list) or sorted(actual) != sorted(expected):
            raise ValueError("Invalid ranking priorities")
    priorities(value["production_priority"], ["gather_count", "step_count"])
    for name, keys in {"explore": ["clue", "coverage", "steps"], "chunk": ["coverage", "steps"],
                       "relocation": ["distance", "steps"]}.items():
        priorities(value["route_priorities"][name], keys)
    for section in ("wood", "exploration", "landscape"):
        for key, number in value[section].items():
            if key in ("biome_potential", "clue_min_y"):
                continue
            if not positive(number):
                raise ValueError(f"Invalid policy weight: {key}")
    for key in ("cluster_size", "climb_limit", "foliage_min_columns"):
        if type(value["wood"][key]) is not int:
            raise ValueError(f"Invalid integer policy: {key}")
    for key in ("wood_confidence", "foliage_confidence", "sparse_confidence", "overhead_pickup", "normal_pickup"):
        if value["wood"][key] > 1:
            raise ValueError(f"Invalid probability: {key}")
    if type(value["exploration"]["clue_min_y"]) is not int or value["exploration"]["clue_min_y"] > value["exploration"]["clue_max_y"]:
        raise ValueError("Invalid clue height range")
    if any(type(v) is not int for v in value["landscape"]["biome_potential"].values()):
        raise ValueError("Invalid biome preference")
    return value


POLICY = validate_policy(load('production-policy.json'))
