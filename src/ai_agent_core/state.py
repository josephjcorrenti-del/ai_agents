"""Where private state lives on this machine, for every agent and game. Never in Git. Several agents may use it at the same time."""
import fcntl
import os
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path


def folder():
    return Path.home() / ".local/state/ai_agents"


def key(scope):
    """A short name for the files of one world."""
    return sha256(scope.encode()).hexdigest()[:16]


def write(path, text):
    """Replace a private file as a whole. Whoever reads it sees the old one or the new one, never half of it."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    draft.unlink(missing_ok=True)
    draft.touch(mode=0o600)
    draft.write_text(text, encoding="utf-8")
    os.replace(draft, path)


def append(path, line):
    """Add a line to a log that several agents write."""
    with path.open("a", encoding="utf-8") as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        log.write(line + "\n")
        log.flush()


@contextmanager
def locked(path):
    """One agent at a time, for as long as it takes to read a shared file, change it and write it."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def merged(base, ours, theirs):
    """Two agents went on from the same set or dictionary, the `base`. What either added, changed or removed since holds. Ours counts where both changed it."""
    if isinstance(ours, set):
        return (theirs | (ours-base)) - (base-ours)
    result = {key: value for key, value in theirs.items() if key in ours or key not in base}
    return result | {key: value for key, value in ours.items() if key not in base or base[key] != value}


class Claims:
    """Work that only one agent does at a time. The system frees a claim when the session ends, however that happens."""
    def __init__(self, folder):
        self.folder, self.held = folder, {}

    def take(self, what):
        """Return whether this agent has the work now. Asking again for what it has is fine."""
        if what in self.held:
            return True
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = (self.folder / f"{what}.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return False
        self.held[what] = lock
        return True

    def free(self, what):
        if lock := self.held.pop(what, None):
            lock.close()

    def others(self, prefix):
        """What other agents hold of the claims that begin like this, without the prefix."""
        names = sorted(path.stem for path in self.folder.glob(prefix+"*.lock"))
        return {name.removeprefix(prefix) for name in names if self.taken(name)}

    def taken(self, what):
        """Whether another agent is at it."""
        if what in self.held:
            return False
        mine = self.take(what)
        self.free(what)
        return not mine
