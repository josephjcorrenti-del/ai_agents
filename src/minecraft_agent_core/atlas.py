"""What agents have seen of a world, by chunk, kept between sessions. Heights are where the feet would be."""
import json
import os
from datetime import datetime, timezone
from math import dist
from pathlib import Path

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
        self.fresh = set()  # Ores and the like in sight at the last survey.

    def load(self, key):
        """A chunk record, read from disk the first time. None when nobody has been near."""
        if key not in self.chunks:
            record = None
            if self.folder:
                try:
                    record = json.loads((self.folder / f"{key[0]}.{key[1]}.json").read_text(encoding="utf-8"))
                    record = record if valid(record) else None
                except (OSError, ValueError, KeyError, TypeError):
                    record = None
            self.chunks[key] = record
        return self.chunks[key]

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

    def forget(self, at, names):
        """Something remembered is not there any more."""
        if record := self.load(self.key(at)):
            place = [int(n // 1) for n in at]
            for name in names:
                if [int(n // 1) for n in record["blocks"].get(name, {}).get("at", ())] == place:
                    del record["blocks"][name]
                if place in record["sights"].get(name, ()):
                    record["sights"][name].remove(place)
            record["animals"] = [a for a in record["animals"] if a["item"] not in names or dist(a["at"], at) > 8]
            self.changed.add(self.key(at))

    def flush(self):
        if not self.folder:
            return
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for key in self.changed:
            target = self.folder / f"{key[0]}.{key[1]}.json"
            draft = target.with_suffix(".tmp")
            draft.write_text(json.dumps(self.chunks[key], separators=(",", ":")), encoding="utf-8")
            os.replace(draft, target)
        self.changed.clear()
