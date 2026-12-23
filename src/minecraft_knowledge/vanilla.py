"""Resolve the supported vanilla knowledge scope; unsupported scopes fail closed."""
import json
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
    if type(value.get('schema_version')) is not int or value['schema_version'] != 1:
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
POLICY = load('production-policy.json')
