"""Match chat lines against the phrases in shared knowledge. Text is compared, never executed."""
import re


def words(text):
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


def intent(text, requests):
    """Return an intent, "unknown" for other lines addressed to this agent, or None."""
    said, name = words(text), requests["name"].lower()
    if name not in (said[:1] + said[-1:]):
        return None
    rest = said[1:] if said[0] == name else said[:-1]
    phrase = " ".join(word for word in rest if word != "please")
    return next((key for key, phrases in requests["phrases"].items() if phrase in phrases), "unknown")
