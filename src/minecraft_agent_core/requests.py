"""Match chat lines against the phrases in shared knowledge. Text is compared, never executed."""
import re
from difflib import get_close_matches

from minecraft_knowledge.names import label


def words(text):
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("\u2019", "'")).split()


VERBS = ("get", "make", "find", "need", "cook", "recipe", "held", "origin")
TEMPLATES = ("mine_here", "stored", "toward", "field", "plot", "dig_for", "smelt_all", "suit", "sort_of", "plant_kind", "deposit", "mark", "mark_at", "unmark")  # Openings, and phrases with a gap to fill.


def addressed(text, requests):
    """The words of an order without the agent's name, or None when it is for someone else."""
    said, name = words(text), requests["name"].lower()
    # "Adam's" is talk about him.
    first = said[:1] == [name] or name not in said[-1:] and not (said and said[0].startswith(name)) and bool(get_close_matches(name, said[:1], 1, requests["alike"]["name"]))
    if not first and name not in said[-1:]:
        return None
    return [word for word in (said[1:] if first else said[:-1]) if word != "please"]


def intent(text, requests, recipes=(), materials=(), directions=(), crops=(), found=(), things=()):
    """Return a phrase key, (verb, item or None, quantity), "unknown", or None when not addressed."""
    rest = addressed(text, requests)
    if rest is None:
        # Short words to someone at work need no name.
        phrase = " ".join(word for word in words(text) if word != "please")
        return next((key for key in ("stop", "resume") if phrase in requests["phrases"][key]), None)
    return meaning(rest, requests, recipes, materials, directions, crops, found, things)


def intents(text, requests, *known):
    """The orders in one line, such as "harvest the wheat and then make bread". One entry when it cannot be split into orders."""
    rest, whole = addressed(text, requests), intent(text, requests, *known)
    if rest is None or understood(whole):
        return [whole] if whole else []
    parts = [part.split() for part in re.split("|".join(rf"\b{link}\b" for link in requests["items"]["links"]), " ".join(rest)) if part.strip()]
    found = [meaning(part, requests, *known) for part in parts]
    return found if len(found) > 1 and all(map(understood, found)) else [whole]


def understood(found):
    return found not in (None, "unknown") and not (isinstance(found, tuple) and found[0] in VERBS and found[1] is None)


def meaning(rest, requests, recipes=(), materials=(), directions=(), crops=(), found=(), things=()):
    """What is asked for: as it is said, without polite words, and at last by what comes close to it."""
    rules, known = requests["items"], (requests, recipes, materials, directions, crops, found, things)
    first = exact(rest, *known)
    if understood(first) or refused(rest, rules):
        return first
    if rest and rest[0] == "stop":
        return "stop"
    best = first
    for short in plain(rest, rules):
        found = exact(short, *known)
        if understood(found):
            return found
        best = found if best == "unknown" else best
    phrase = closest(" ".join(short if rest else rest), requests, requests["alike"]["phrase"]) if rest else None
    if phrase:
        return exact(phrase.split(), *known)
    near = exact(short, *known, loose=True) if rest else best
    return near if understood(near) else best


def refused(rest, rules):
    return bool({word for text in rules["refusals"] for word in text.split() if word != "do"} & set(rest))


def plain(rest, rules):
    """The order with polite words taken off, one after the other."""
    short, courtesy = list(rest), sorted((text.split() for text in rules["courtesy"]), key=len, reverse=True)
    yield short
    while True:
        if lead := next((c for c in courtesy if short[:len(c)] == c), None):
            short = short[len(lead):]
        elif end := next((c for c in courtesy if short[-len(c):] == c), None):
            short = short[:-len(end)]
        else:
            return
        yield short


def closest(phrase, requests, cutoff):
    """The known phrase that is nearly the same, whatever its spaces. None for short ones, which are too easily mixed up."""
    options = {text.replace(" ", ""): text for key, texts in requests["phrases"].items() if key not in (*VERBS, *TEMPLATES) for text in texts}
    said = phrase.replace(" ", "")
    match = get_close_matches(said, [o for o in options if len(o) >= 8], 1, cutoff) if len(said) >= 8 else []
    return options[match[0]] if match else None


def object_of(rest, requests):
    """What an order is about, for an answer that names it."""
    *_, short = plain(rest, requests["items"])
    verb = max((v.split() for key in VERBS for v in requests["phrases"][key] if short[:len(v.split())] == v.split()), key=len, default=[])
    return " ".join(short[len(verb):]) or "that"


def exact(rest, requests, recipes=(), materials=(), directions=(), crops=(), found=(), things=(), loose=False):
    phrase, rules = " ".join(rest), requests["items"]
    for key, phrases in requests["phrases"].items():
        if key not in (*VERBS, *TEMPLATES) and phrase in phrases:
            return key
    for direction in directions:
        if phrase in [fill(text, direction=direction) for text in requests["phrases"]["toward"]]:
            return "chart", direction, 1
    for word, crop in rules["crops"].items():
        if crop in crops and phrase in [fill(text, crop=word) for text in requests["phrases"]["field"]]:
            return "farm", crop, 1
        if crop in crops and phrase in [fill(text, crop=word) for text in requests["phrases"]["plot"]]:
            return "plot", crop, 1
    # "Make armor" alone means the first kind.
    for word, kind in {"": next(iter(rules["suits"].values())), **rules["suits"]}.items():
        if kind+"_chestplate" in recipes and phrase in [" ".join(fill(text, suit=word).split()) for text in requests["phrases"]["suit"]]:
            return "suit", kind, 1
    for name in (*materials, *found):
        plain_name = label(name.removeprefix("raw_"))
        if any(phrase == fill(text, ore=word) for text in requests["phrases"]["dig_for"] for word in (plain_name, plain_name+" ore", plain_name+"s")):
            return "mining", name, 1
    # Without a number it is all we have of that metal.
    for name in {i["item"] for rule in recipes.values() if rule.get("smelt") for i in rule["inputs"][:1] if i["item"].startswith("raw_")} if isinstance(recipes, dict) else ():
        plain_name = label(name.removeprefix("raw_"))
        if any(phrase == fill(text, ore=word) for text in requests["phrases"]["smelt_all"] for word in (plain_name, plain_name+" ore", "raw "+plain_name)):
            return "smelt", name, 1
    for lead in sorted((text.split("{item}")[0] for text in requests["phrases"]["sort_of"]), key=len, reverse=True):
        end = next(text.split("{item}")[1] for text in requests["phrases"]["sort_of"] if text.startswith(lead+"{item}"))
        if phrase.startswith(lead) and phrase.endswith(end):
            named = phrase[len(lead):len(phrase)-len(end)].split()
            kind = item(named, rules, [*things, *materials], rules["aliases"] | rules["crops"] | rules["materials"], loose)[0]
            if kind and kind != "chest":  # "Sort the chest" is about all that is in there.
                return "sort", kind, 1
    for text in requests["phrases"]["plant_kind"]:
        lead, end = text.split("{item}")
        if phrase.startswith(lead) and phrase.endswith(end) and len(phrase) > len(text)-len("{item}"):
            if kind := item([*phrase[len(lead):len(phrase)-len(end)].split(), "sapling"], rules, [n for n in things if n.endswith("_sapling")], {}, loose)[0]:
                return "trees", kind, 1
    for text in requests["phrases"]["deposit"]:
        lead, end = text.split("{item}")
        if phrase.startswith(lead) and phrase.endswith(end) and len(phrase) > len(text)-len("{item}"):
            named = phrase[len(lead):len(phrase)-len(end)].split()
            if kind := item(named, rules, [*things, *materials, *recipes], rules["aliases"], loose)[0]:
                return "deposit", kind, 1
    # "There is raw iron in the chest" is worth a look, whatever comes in between.
    if {"chest", "chests"} & set(rest) and key_of(phrase, requests["phrases"]["stored"]) and not key_of(phrase, requests["phrases"]["recipe"]):
        lead = key_of(phrase, requests["phrases"]["stored"])
        middle = rest[len(lead.split()):]
        middle = middle[:middle.index("in")] if "in" in middle else []
        return "hint", item(middle, rules, [*materials, *recipes], rules["materials"] | rules["aliases"])[0], 1
    # The longest verb wins, so "make me" is not read as making a "me".
    verbs = [(verb.split(), key) for key in VERBS for verb in requests["phrases"][key]]
    verb, key = max(((v, k) for v, k in verbs if rest[:len(v)] == v), key=lambda pair: len(pair[0]), default=((), None))
    if key is None:
        return "unknown"
    rest = rest[len(verb):]
    if verb == ["mine"] and not rest:
        return "mining"
    if rest[:1] == ["and"]:
        rest = rest[1:]  # "Make and iron sword" is a slip for "an".

    def look(names, aliases):
        return item(rest, rules, names, aliases, loose)

    wanted, count = look(materials, rules["materials"])
    if key == "find":
        return key, wanted, count
    if key == "held":
        # "How much wheat is there in the chest" is about the wheat.
        ends = [i for i, word in enumerate(rest) if word in ("in", "do", "did", "left", "at", "there")]
        rest = rest[:ends[0]] if ends else rest
        seeds = {f"{word} {end}": crops[crop]["seed"] for word, crop in rules["crops"].items() for end in ("seed", "seeds")
                 if not word.endswith(("seed", "seeds")) and isinstance(crops, dict) and crops.get(crop, {}).get("seed")}
        return key, look([*materials, *recipes, *found], rules["aliases"] | rules["crops"] | rules["materials"] | seeds)[0], 1
    if key == "origin":
        rest = rest[:-2] if rest[-2:] == ["come", "from"] else rest[:-1] if rest[-1:] == ["from"] else rest
        return key, look([*materials, *recipes, *found, *things], rules["aliases"] | rules["crops"] | rules["materials"])[0], 1
    if key == "recipe":
        made = look([*recipes, *materials], rules["aliases"])[0]
        return key, made if made and (made.startswith("$") or made in recipes or made in materials) else None, 1
    if key == "cook":
        if verb == ["smelt"] and not rest:
            return "smelt"
        # Named by what goes in or by what comes out.
        raw = {rule["inputs"][0]["item"]: name for name, rule in recipes.items() if rule.get("smelt")} if isinstance(recipes, dict) else {}
        out = look(raw.values(), rules["aliases"])[0]
        return key, out if out in raw.values() else raw.get(look(raw, rules["crops"] | {"iron": "raw_iron"})[0]), count
    made, grown = look(recipes, rules["aliases"])[0], look(crops, rules["crops"])[0]
    made = made if made and (made.startswith("$") or made in recipes) else None
    wanted = wanted if wanted and (wanted.startswith("$") or wanted in materials) else None
    grown = grown if grown in crops else None
    # The verb says where to look first. "Get bread" still means that it has to be made.
    kinds = dict(make=("make", "get", "farm"), get=("farm", "get", "make"), need=("get", "farm", "make"))[key]
    options = dict(make=made, get=wanted, farm=grown)
    for kind in kinds:
        if options[kind]:
            some = kind == "get" and "some" in rest and not number(rest, rules)
            return kind, options[kind], 1 if kind == "farm" else rules["handful"] if some else count
    return "make" if key in ("make", "need") else "get", None, count


def key_of(phrase, openings):
    """The longest of these openings the phrase starts with."""
    return max((o for o in openings if (phrase + " ").startswith(o + " ")), key=len, default=None)


def number(rest, rules):
    """How many are asked for, or None when no number is given."""
    rest = [word for word in rest if word not in rules["ignore"]]
    if rest and (rest[0] in rules["numbers"] or re.fullmatch("[0-9]{1,3}", rest[0])):
        return rules["numbers"].get(rest[0]) or int(rest[0])
    return None


def item(rest, rules, known, aliases, loose=False):
    rest, count = [word for word in rest if word not in rules["ignore"]], number(rest, rules)
    if count is not None:
        rest = rest[1:]
    names = {label(name): name for name in known} | aliases
    wanted = " ".join(rest)
    found = names.get(wanted) or names.get(wanted.removesuffix("s"))
    if not found and loose and len(wanted) >= 5:
        near = get_close_matches(wanted.removesuffix("s"), names, 1, rules["alike"])
        found = names[near[0]] if near else None
    return found, 1 if count is None else count


def fill(reply, **values):
    """Complete a reply, in plain characters."""
    for key, value in values.items():
        reply = reply.replace("{" + key + "}", str(value))
    return re.sub(r"[^ -~]", "", reply)


def chat_lines(text, by="", most=100):
    """Split a reply into lines that fit the chat, between words. The chat takes no line that begins with a sign."""
    start, lines = f"{by}: " if by else "", []
    room = most-len(start)
    while len(text) > room:
        cut = max((m.start() for m in re.finditer(r" (?=[A-Za-z0-9])", text[:room+2]) if 0 < m.start() <= room), default=room)
        lines.append(start+text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*lines, start+text] if text else lines
