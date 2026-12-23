import unittest
from unittest.mock import patch
from minecraft_knowledge.vanilla import resolve, POLICY
from minecraft_knowledge.production import wood_recipes
from minecraft_agent_core.production import production


class SharedKnowledgeTests(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(resolve()['scope']['version'], '1.21.1')
        with self.assertRaises(ValueError):
            resolve('1.20.1')

    def test_recipe_materialization(self):
        recipes = wood_recipes('bamboo_block')
        self.assertEqual(recipes['bamboo_planks'].made, 2)
        self.assertEqual(recipes['wooden_pickaxe'].inputs[0], ('bamboo_planks', 3))
        self.assertEqual(recipes['stone_pickaxe'].station, 'crafting_table')

    def test_policy_controls_target_limit(self):
        with patch.dict(POLICY, objective_max=1):
            with self.assertRaises(ValueError):
                production({}, 'stick', 2)

    def test_ranking_policy_changes_preference(self):
        from ai_agent_core.choice import rank
        candidates = [dict(coverage=-10, steps=5), dict(coverage=-2, steps=1)]
        self.assertEqual(min(candidates, key=lambda c: rank(c, ['coverage', 'steps'])), candidates[0])
        self.assertEqual(min(candidates, key=lambda c: rank(c, ['steps', 'coverage'])), candidates[1])

    def test_invalid_policy_rejected(self):
        from copy import deepcopy
        from minecraft_knowledge.vanilla import validate_policy
        for section, key, bad in [('wood', 'overhead_pickup', 2), ('wood', 'cluster_size', 0),
                                  ('route_priorities', 'explore', ['unknown'])]:
            policy = deepcopy(POLICY)
            policy[section][key] = bad
            with self.assertRaises(ValueError):
                validate_policy(policy)
