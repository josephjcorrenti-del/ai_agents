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
