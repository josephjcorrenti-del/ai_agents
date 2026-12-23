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
