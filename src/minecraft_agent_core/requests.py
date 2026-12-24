"""Match chat lines against the phrases in shared knowledge. Text is compared, never executed."""
import re


def words(text):
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


def intent(text, requests, recipes=()):
    """Return "come", "stop", ("make", recipe or None, quantity), "unknown", or None when not addressed."""
    said, name = words(text), requests["name"].lower()
    if name not in (said[:1] + said[-1:]):
        return None
    rest = [word for word in (said[1:] if said[0] == name else said[:-1]) if word != "please"]
    phrase = " ".join(rest)
    for key, phrases in requests["phrases"].items():
        if key != "make" and phrase in phrases:
            return key
    # The longest verb wins, so "make me" is not read as making a "me".
    verbs = [verb.split() for verb in requests["phrases"]["make"]]
    verb = max((v for v in verbs if rest[:len(v)] == v), key=len, default=None)
    return "unknown" if verb is None else ("make", *item(rest[len(verb):], requests["items"], recipes))


def item(rest, rules, recipes):
    rest = [word for word in rest if word not in rules["ignore"]]
    count = 1
    if rest and (rest[0] in rules["numbers"] or re.fullmatch("[0-9]{1,3}", rest[0])):
        count = rules["numbers"].get(rest[0]) or int(rest[0])
        rest = rest[1:]
    names = {name.replace("_", " "): name for name in recipes} | rules["aliases"]
    wanted = " ".join(rest)
    return names.get(wanted) or names.get(wanted.removesuffix("s")), count


def fill(reply, **values):
    """Complete a reply and keep it to one plain line that fits the chat."""
    for key, value in values.items():
        reply = reply.replace("{" + key + "}", str(value))
    return re.sub(r"[^ -~]", "", reply)[:100]
