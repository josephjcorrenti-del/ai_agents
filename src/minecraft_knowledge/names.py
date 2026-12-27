"""Names of items and blocks as the game gives them. A mod puts its own name in front: `create:brass_ingot`."""
import re

NAME = re.compile(r"([a-z0-9_.-]+:)?[a-zA-Z0-9_]+")


def valid(name):
    return isinstance(name, str) and NAME.fullmatch(name) is not None


def label(name):
    """The name as people say it: "$log" and "create:brass_ingot" become "log" and "brass ingot"."""
    return name.removeprefix("$").rpartition(":")[2].replace("_", " ")
