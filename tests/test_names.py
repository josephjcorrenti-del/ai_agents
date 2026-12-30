import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "src"
SCOPES = ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef


def own(scope):
    """Everything that belongs to this function itself, without what is inside the functions in it."""
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, SCOPES):
            todo.extend(ast.iter_child_nodes(node))


def clashes(tree):
    """Functions inside a function whose name is also given to something else there, or hides something imported that is used."""
    imported = {(a.asname or a.name).split(".")[0] for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)) for a in node.names}
    for scope in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        nodes = list(own(scope))
        inner = [n.name for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        stored = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        stored |= {(a.asname or a.name).split(".")[0] for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        stored |= {name for n in ast.walk(scope) if isinstance(n, ast.Nonlocal) for name in n.names}
        for name in sorted(set(inner)):
            if inner.count(name) > 1 or name in stored or name in imported:
                yield f"{scope.name}: {name}"


class NameTests(unittest.TestCase):
    def test_no_function_loses_its_name_to_something_else(self):
        found = [f"{path.name} {clash}" for path in sorted(ROOT.rglob("*.py")) for clash in clashes(ast.parse(path.read_text(encoding="utf-8")))]
        self.assertEqual(found, [])

    def test_notices_every_kind(self):
        self.assertEqual(list(clashes(ast.parse("def a():\n def b(): pass\n b = 1"))), ["a: b"])
        self.assertEqual(list(clashes(ast.parse("from x import b\ndef a():\n def b(): pass"))), ["a: b"])
        self.assertEqual(list(clashes(ast.parse("def a():\n from x import b\n def b(): pass"))), ["a: b"])
