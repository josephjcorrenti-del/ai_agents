"""Where private state lives on this machine, for every agent and game. Never in Git."""
from hashlib import sha256
from pathlib import Path


def folder():
    return Path.home() / ".local/state/ai_agents"


def key(scope):
    """A short name for the files of one world."""
    return sha256(scope.encode()).hexdigest()[:16]
