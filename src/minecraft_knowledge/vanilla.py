"""Default vanilla knowledge for callers without a configured world or agent."""
from .resolver import resolve

DEFAULT = resolve()
POLICY = DEFAULT.policy


def knowledge_for(config):
    """Deployment configurations carry their resolved knowledge. Plain records use the default."""
    return getattr(config, "knowledge", None) or DEFAULT
