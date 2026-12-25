"""Match chat lines against the phrases in shared knowledge. Text is compared, never executed."""
import re


def words(text):
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


VERBS = ("get", "make", "find")


def intent(text, requests, recipes=(), materials=(), directions=(), crops=()):
    """Return a phrase key, (verb, item or None, quantity), "unknown", or None when not addressed."""
    said, name = words(text), requests["name"].lower()
    if name not in (said[:1] + said[-1:]):
        # Short words to someone at work need no name.
        phrase = " ".join(word for word in said if word != "please")
        return next((key for key in ("stop", "resume") if phrase in requests["phrases"][key]), None)
    rest = [word for word in (said[1:] if said[0] == name else said[:-1]) if word != "please"]
    phrase, rules = " ".join(rest), requests["items"]
    for key, phrases in requests["phrases"].items():
        if key not in (*VERBS, "stored", "toward", "field") and phrase in phrases:
            return key
    for direction in directions:
        if phrase in [fill(text, direction=direction) for text in requests["phrases"]["toward"]]:
            return "chart", direction, 1
    for word, crop in rules["crops"].items():
        if crop in crops and phrase in [fill(text, crop=word) for text in requests["phrases"]["field"]]:
            return "farm", crop, 1
    # "There is raw iron in the chest" is worth a look, whatever comes in between.
    if {"chest", "chests"} & set(rest) and key_of(phrase, requests["phrases"]["stored"]):
        lead = key_of(phrase, requests["phrases"]["stored"])
        middle = rest[len(lead.split()):]
        middle = middle[:middle.index("in")] if "in" in middle else []
        return "hint", item(middle, rules, [*materials, *recipes], rules["materials"] | rules["aliases"])[0], 1
    # The longest verb wins, so "make me" is not read as making a "me".
    verbs = [(verb.split(), key) for key in VERBS for verb in requests["phrases"][key]]
    verb, key = max(((v, k) for v, k in verbs if rest[:len(v)] == v), key=lambda pair: len(pair[0]), default=((), None))
    if key is None:
        return "unknown"
    known, aliases = (recipes, rules["aliases"]) if key == "make" else (materials, rules["materials"])
    return (key, *item(rest[len(verb):], rules, known, aliases))


def key_of(phrase, openings):
    """The longest of these openings the phrase starts with."""
    return max((o for o in openings if (phrase + " ").startswith(o + " ")), key=len, default=None)


def item(rest, rules, known, aliases):
    rest = [word for word in rest if word not in rules["ignore"]]
    count = 1
    if rest and (rest[0] in rules["numbers"] or re.fullmatch("[0-9]{1,3}", rest[0])):
        count = rules["numbers"].get(rest[0]) or int(rest[0])
        rest = rest[1:]
    names = {name.replace("_", " "): name for name in known} | aliases
    wanted = " ".join(rest)
    return names.get(wanted) or names.get(wanted.removesuffix("s")), count


def fill(reply, **values):
    """Complete a reply and keep it to one plain line that fits the chat."""
    for key, value in values.items():
        reply = reply.replace("{" + key + "}", str(value))
    return re.sub(r"[^ -~]", "", reply)[:100]
