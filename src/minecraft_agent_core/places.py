"""Places the owner names: what was said about them, and which one is meant. Where they are kept is not decided here."""
import re
from difflib import get_close_matches
from math import dist

from .requests import addressed, plain, words

NUMBERS = re.compile(r"(-?\d{1,8})[ ,]+(-?\d{1,4})[ ,]+(-?\d{1,8})")
LONG = 40  # Letters in a name.
MINE = "mine"  # The place with this name is where he goes mining.


def fits(short, templates):
    """The words that stand for the place in one of these phrases, or None."""
    phrase = " ".join(short)
    for text in sorted(templates, key=len, reverse=True):
        before, after = (part.strip() for part in text.split("{place}"))
        if phrase.startswith(before + " ") and (not after or phrase.endswith(" " + after)):
            if inner := phrase[len(before):len(phrase)-len(after)].strip():
                return inner
    return None


def bare(name, rules):
    """A name without articles in front."""
    rest = name.split()
    while rest and rest[0] in (*rules["ignore"], "my", "our", "this", "that"):
        rest = rest[1:]
    return " ".join(rest)


def purpose(name, rules, crops):
    """What a satellite of home is for, by its name: ("trees", ()), ("entrance", ()), ("farm", its crops), where no crops means all of them.
    None for any other place. `crops` are the names people use for them."""
    said = bare(" ".join(words(name)), dict(ignore=["the", "a", "an"])).split()
    for kind in ("trees", "entrance", "closet"):
        if " ".join(said) in rules[kind]:
            return kind, ()
    if not said or said[-1] not in rules["farm"]:
        return None
    rest, found = [word for word in said if word not in (*rules["farm"], "and")], []
    while rest:
        # The longest name first: sugar cane, beet root.
        n = next((n for n in range(len(rest), 0, -1) if " ".join(rest[:n]) in crops), 0)
        if not n:
            return None
        found.append(crops[" ".join(rest[:n])])
        rest = rest[n:]
    return "farm", tuple(sorted(set(found)))


def like_a_place(text, rules):
    """Whether a sign speaks of a farm, trees or an entrance, so that it should mean something."""
    return not set(rules["hints"]).isdisjoint(words(text))


def nameplates(marks, boards, here, reach, same, means):
    """The named places after a look at the signs that stand by themselves. Return them all, and the new ones.
    A place named by a sign lasts as long as the sign does. `means` tells what a name is for."""
    seen = {tuple(board["position"]): bare(" ".join(words(board["text"])), dict(ignore=["the", "a", "an"])) for board in boards}
    kept = [m for m in marks if not m.get("sign") or seen.get(tuple(m["position"])) == m["name"] or tuple(m["position"]) not in seen and dist(m["position"], here) > reach]
    new = []
    for position, name in sorted(seen.items()):
        if not means(name) or len(name) > LONG:
            continue
        close = [m for m in kept if m["name"] == name and dist(m["position"], position) <= same]
        if any(m.get("sign") for m in close):
            continue  # One sign is enough, and a second one at the same field changes nothing.
        new.append(dict(name=name, position=list(position), sign=True))
        kept = [m for m in kept if m not in close] + [new[-1]]
    return kept, new


def remark(text, requests, known=()):
    """Return ("mark", name, position or None), ("unmark", name), or None when the line is about something else."""
    numbers = NUMBERS.search(text)
    rest = addressed(NUMBERS.sub(" ", text), requests)
    if not rest:
        return None
    phrases = requests["phrases"]
    for short in plain(rest, requests["items"]):
        if numbers and short and short[-1] == "at":
            short = short[:-1]
        name = fits(short, phrases["mark"] + (phrases["mark_at"] if numbers else []))
        if name and (name := bare(name, requests["items"])) and "chest" not in name.split() and "chests" not in name.split():
            return "mark", name[:LONG], [int(n) for n in numbers.groups()] if numbers else None
        if " ".join(short) in phrases["mine_here"]:
            return "mark", MINE, [int(n) for n in numbers.groups()] if numbers else None
        if "satellites" in requests and (name := fits(short, phrases["mark_kind"])) and purpose(name := bare(name, requests["items"]), requests["satellites"], requests["items"]["crops"]):
            return "mark", name[:LONG], [int(n) for n in numbers.groups()] if numbers else None
        name = fits(short, phrases["unmark"])
        if name and recall(known, name, (0, 0, 0), requests["items"]):
            return "unmark", bare(name, requests["items"])
    return None


def recall(known, said, here, rules):
    """The nearest known place that this could mean, or None."""
    said = bare(" ".join(words(said)), rules)
    if not said:
        return None
    single = lambda name: " ".join(word.removesuffix("s") for word in name.split())
    names = {single(place["name"]) for place in known}
    asked = set(single(said).split())
    match = {n for n in names if n == single(said)} or {n for n in names if asked <= set(n.split()) or set(n.split()) <= asked} \
        or set(get_close_matches(single(said), names, 1, .8))
    return min((p for p in known if single(p["name"]) in match), key=lambda p: dist(p["position"], here), default=None)
