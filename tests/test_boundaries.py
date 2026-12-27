"""What each package may know. This is what lets another game, or a modded one, reuse the rest."""
import ast
import json
import re
import unittest
from pathlib import Path

from minecraft_agent_core.inventory import totals
from minecraft_knowledge.names import label, valid

ROOT = Path(__file__).resolve().parents[1]
GAMES = ("minecraft", "factorio")


def imports(package, inside_main=False):
    """The packages of ours that a package imports. What a command imports when it is run does not count."""
    for path in sorted((ROOT / "src" / package).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        late = {id(n) for part in tree.body if isinstance(part, ast.FunctionDef) and part.name == "main" or isinstance(part, ast.If)
                for n in ast.walk(part)}
        for node in ast.walk(tree):
            if id(node) in late:
                continue
            names = [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else (
                [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for name in names:
                yield path.name, name.split(".")[0]


class BoundaryTests(unittest.TestCase):
    def test_the_core_knows_no_game(self):
        for name, package in imports("ai_agent_core"):
            self.assertFalse(package.startswith(GAMES), f"{name} imports {package}")
        for path in (ROOT / "src/ai_agent_core").glob("*.py"):
            for word in ("minecraft", "factorio", "ore", "furnace", "chest", "creeper"):
                self.assertNotRegex(path.read_text(encoding="utf-8").lower(), rf"\b{word}s?\b", path.name)

    def test_decisions_do_not_depend_on_the_connection(self):
        for package in ("minecraft_agent_core", "minecraft_knowledge"):
            for name, used in imports(package):
                self.assertNotEqual(used, "minecraft_interface", f"{package}/{name}")

    def test_items_of_a_mod_have_names_too(self):
        self.assertEqual(totals([dict(name="create:brass_ingot", count=2), dict(name="dirt", count=1)]), {"create:brass_ingot": 2, "dirt": 1})
        for name in ("Bad name", "a:b:c", "", ":x", "x;y", None):
            self.assertFalse(valid(name), name)
        self.assertEqual((label("create:brass_ingot"), label("$log"), label("raw_iron")), ("brass ingot", "log", "raw iron"))
        for file in ("mechanics", "policy"):
            schema = json.loads((ROOT / f"knowledge/schemas/{file}.schema.json").read_text(encoding="utf-8"))
            text = json.dumps(schema)
            self.assertNotIn('"^[a-z0-9_]+$"', text)
            self.assertTrue(re.search(r"\[a-z0-9_\.-\]", text))


if __name__ == "__main__":
    unittest.main()
