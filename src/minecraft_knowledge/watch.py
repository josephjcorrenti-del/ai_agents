"""Notice when the knowledge files change, so that a running session can take the new ones over without a restart."""
from pathlib import Path
from time import monotonic

from .resolver import ROOT


def stamp(root):
    """When and how each file was last changed. A file that is just being replaced is left out."""
    found = {}
    for path in Path(root).rglob("*.json"):
        try:
            info = path.stat()
        except OSError:
            continue
        found[path] = info.st_mtime_ns, info.st_size
    return found


class Watch:
    """`resolve` reads the knowledge anew. A change counts once the files have been quiet for `settle` seconds, for an editor may still be writing."""
    def __init__(self, resolve, root=ROOT, every=5, settle=2, clock=monotonic):
        self.resolve, self.root, self.every, self.settle, self.clock = resolve, root, every, settle, clock
        self.known = self.seen = stamp(root)
        self.since = self.due = clock()

    def poll(self):
        """The new knowledge, or None when nothing has changed. Raises ValueError once for a change that does not hold up."""
        now = self.clock()
        if now < self.due:
            return None
        self.due = now+self.every
        if (files := stamp(self.root)) != self.seen:
            self.seen, self.since, self.due = files, now, now+self.settle
            return None
        if self.seen == self.known or now-self.since < self.settle:
            return None
        self.known = self.seen
        try:
            return self.resolve()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(str(exc) or type(exc).__name__) from exc
