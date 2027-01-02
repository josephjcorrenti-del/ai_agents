"""What agents have seen of a world, by chunk, kept between sessions. Heights are where the feet would be."""
import contextlib
import json
from datetime import datetime, timezone
from math import dist
from pathlib import Path

from ai_agent_core import state

WALKABLE = ".plcifd"
STEERED = "ifd"  # Ice, farmland and paths are crossed with the action glide.
LOW = "lc"  # Room to stand, but none for a step to higher ground. Natural leaves (l) can be cut.
KEPT = 40  # Animals remembered per chunk.


def valid(part):
    if not isinstance(part, dict) or part.get("step") not in (1, 4):
        return False
    size = (16 // part["step"]) ** 2
    return (len(part["chunk"]) == 2 and all(type(n) is int for n in part["chunk"]) and len(part["heights"]) == len(part["kinds"]) == size
            and all(type(n) is int for n in part["heights"]) and set(part["kinds"]) <= set(".pLlcifd~#!?v") and isinstance(part["blocks"], dict))


class Atlas:
    def __init__(self, folder=None):
        self.folder = folder and Path(folder)
        self.chunks, self.changed = {}, set()
        self.stamps, self.gone = {}, {}  # When each file was written that we read, and places of things found gone since.
        self.fresh = set()  # Ores and the like in sight at the last survey.

    def load(self, key):
        """A chunk record, read from disk the first time. None when nobody has been near."""
        if key not in self.chunks:
            self.chunks[key], self.stamps[key] = self.disk(key)
        return self.chunks[key]

    def file(self, key):
        return self.folder / f"{key[0]}.{key[1]}.json"

    def stamp(self, key):
        try:
            return self.file(key).stat().st_mtime_ns if self.folder else None
        except OSError:
            return None

    def disk(self, key):
        stamp = self.stamp(key)
        if stamp is not None:
            try:
                record = json.loads(self.file(key).read_text(encoding="utf-8"))
                return (record if valid(record) else None), stamp
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return None, stamp

    def join(self, key, other):
        """Add what another agent wrote about a chunk to our own record. The latest view of the land counts, and things seen by either."""
        own, gone = self.chunks.get(key), self.gone.get(key, set())
        if not other:
            return own
        if not own:
            return other
        # A detailed view beats a coarse one, then the later one counts.
        first, second = (own, other) if (own["step"] == 1, own.get("seen", "")) >= (other["step"] == 1, other.get("seen", "")) else (other, own)
        sights = {name: list(places) for name, places in own["sights"].items()}
        for name, places in other["sights"].items():
            sights.setdefault(name, []).extend(p for p in places if p not in sights.get(name, ()) and (name, tuple(p)) not in gone)
        animals = list(own["animals"])
        for animal in other["animals"]:
            if ("", tuple(int(n // 1) for n in animal["at"])) not in gone and not any(a["item"] == animal["item"] and dist(a["at"], animal["at"]) <= 6 for a in animals):
                animals.append(animal)
        return dict(second, **first) | dict(sights=sights, animals=sorted(animals, key=lambda a: a.get("seen", ""))[-KEPT:])

    def take(self, report, animals=(), now=None):
        """Merge what the adapter reports. A coarse view never replaces a detailed one."""
        stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        for part in report.get("chunks", ()):
            if not valid(part):
                continue
            key = tuple(part["chunk"])
            old = self.load(key) or {}
            if old.get("step") == 1 and part["step"] > 1:
                continue
            if old.get("step") == part["step"] and set("?v") & set(part["kinds"]):
                # Columns out of range now may have been seen from another height.
                pairs = [(a, b) if b not in "?v" or b == "v" and d == "?" else (c, d) for a, b, c, d in
                         zip(part["heights"], part["kinds"], old["heights"], old["kinds"])]
                part = dict(part, heights=[h for h, _ in pairs], kinds="".join(k for _, k in pairs))
            self.chunks[key] = dict(part, seen=stamp, sights=old.get("sights", {}), animals=old.get("animals", []))
            self.changed.add(key)
        self.fresh = {tuple(sight["at"]) for sight in report.get("sights", ())}
        for sight in report.get("sights", ()):
            self.note(sight["at"], "sights", lambda kept: kept.setdefault(sight["name"], []), sight["at"])
        for animal in animals:
            key = self.key(animal["position"])
            if record := self.load(key):
                near = [a for a in record["animals"] if a["item"] != animal["item"] or dist(a["at"], animal["position"]) > 6]
                record["animals"] = (near + [dict(item=animal["item"], at=animal["position"], seen=stamp)])[-KEPT:]
                self.changed.add(key)

    def note(self, at, field, pick, value):
        key = self.key(at)
        if record := self.load(key):
            places = pick(record[field])
            if value not in places:
                places.append(value)
                self.changed.add(key)

    @staticmethod
    def key(position):
        return int(position[0] // 16), int(position[2] // 16)

    def at(self, cell):
        """Height and kind of a column seen in detail, else None."""
        record = self.load((cell[0] // 16, cell[1] // 16))
        if not record or record["step"] != 1:
            return None
        i = cell[1] % 16 * 16 + cell[0] % 16
        kind = record["kinds"][i]
        return None if kind == "?" else (record["heights"][i], kind)

    def cleared(self, cell):
        """Leaves in this column have been cut."""
        record, i = self.load((cell[0] // 16, cell[1] // 16)), cell[1] % 16 * 16 + cell[0] % 16
        if record and record["step"] == 1 and record["kinds"][i] in "Ll":
            record["kinds"] = record["kinds"][:i] + "." + record["kinds"][i+1:]
            self.changed.add((cell[0] // 16, cell[1] // 16))

    def explored(self, cell, minutes=None, close=False, now=None):
        """Whether a column has been seen in detail, lately if `minutes` is given, and from its own chunk if `close`."""
        if self.at(cell) is None:
            return False
        record = self.load((cell[0] // 16, cell[1] // 16))
        try:
            age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(record["seen"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            return False
        return (minutes is None or age < 60*minutes) and (not close or record.get("ring") == 0)

    def guess(self, cell):
        """Height and kind of the nearest coarse sample, else None."""
        record = self.load((cell[0] // 16, cell[1] // 16))
        if not record or record["step"] != 4:
            return None
        i = cell[1] % 16 // 4 * 4 + cell[0] % 16 // 4
        return None if record["kinds"][i] == "?" else (record["heights"][i], record["kinds"][i])

    def unread(self):
        """The chunks on file that were not read yet."""
        found = []
        for path in self.folder.glob("*.json") if self.folder and self.folder.is_dir() else ():
            with contextlib.suppress(ValueError):
                x, z = path.stem.split(".")
                if (key := (int(x), int(z))) not in self.chunks:
                    found.append(key)
        return found

    def every(self):
        if self.folder and self.folder.is_dir():
            for path in self.folder.glob("*.json"):
                try:
                    x, z = path.stem.split(".")
                    self.load((int(x), int(z)))
                except ValueError:
                    continue
        return [record for record in self.chunks.values() if record]

    def find(self, names, here, reach):
        """Remembered places of blocks, ores or the animals that give an item, nearest first."""
        places = []
        for record in self.every():
            places += [entry["at"] for name, entry in record["blocks"].items() if name in names]
            places += [at for name in names for at in record["sights"].get(name, ())]
            places += [animal["at"] for animal in record["animals"] if animal["item"] in names]
        return sorted({tuple(int(n // 1) for n in p) for p in places if dist(p, here) <= reach}, key=lambda p: (dist(p, here), p))

    def amounts(self, name, here, reach):
        """Where a kind of block lies on the land and about how many columns of it, the nearest first."""
        found = [(tuple(r["blocks"][name]["at"]), r["blocks"][name]["count"]*r["step"]**2) for r in self.every() if name in r["blocks"]]
        return sorted((e for e in found if dist(e[0], here) <= reach), key=lambda e: (dist(e[0], here), e[0]))

    def extent(self):
        """How many pieces of land are known, and the kinds of things and animals seen on them."""
        records = self.every()
        kinds = {name for r in records for name, places in r["sights"].items() if places} | {name for r in records for name in r["blocks"]} | {a["item"] for r in records for a in r["animals"]}
        return len(records), kinds

    def forget(self, at, names):
        """Something remembered is not there any more."""
        if record := self.load(self.key(at)):
            place = [int(n // 1) for n in at]
            for name in names:
                self.gone.setdefault(self.key(at), set()).add((name, tuple(place)))
                if [int(n // 1) for n in record["blocks"].get(name, {}).get("at", ())] == place:
                    del record["blocks"][name]
                if place in record["sights"].get(name, ()):
                    record["sights"][name].remove(place)
            self.gone.setdefault(self.key(at), set()).update(("", tuple(int(n // 1) for n in a["at"])) for a in record["animals"] if a["item"] in names and dist(a["at"], at) <= 8)
            record["animals"] = [a for a in record["animals"] if a["item"] not in names or dist(a["at"], at) > 8]
            self.changed.add(self.key(at))

    def flush(self):
        if not self.folder:
            return
        with state.locked(self.folder / "atlas"):
            for key in self.changed:
                if self.stamp(key) != self.stamps.get(key):
                    self.chunks[key] = self.join(key, self.disk(key)[0])
                state.write(self.file(key), json.dumps(self.chunks[key], separators=(",", ":")))
                self.stamps[key] = self.stamp(key)
        self.changed.clear()
        self.gone.clear()
        # What others have seen meanwhile.
        for key in [key for key in self.chunks if self.stamp(key) != self.stamps.get(key)]:
            self.chunks[key], self.stamps[key] = self.disk(key)
