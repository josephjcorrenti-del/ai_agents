"""Chunk-addressed view of observed terrain; the session log remains authoritative."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkPolicy:
    active_radius: int = 2
    detailed_radius: int = 0
    local_radius: int = 1

    def __post_init__(self):
        values = (self.detailed_radius, self.local_radius, self.active_radius)
        if any(type(v) is not int for v in values) or not 0 <= values[0] <= values[1] <= values[2] <= 8:
            raise ValueError('Expected 0 <= detailed_radius <= local_radius <= active_radius <= 8')


def chunk(x, z):
    return x // 16, z // 16


def window(center, policy):
    cx, cz = chunk(*center)
    r = policy.active_radius
    return {(x,z): max(abs(x-cx), abs(z-cz))
            for x in range(cx-r,cx+r+1) for z in range(cz-r,cz+r+1)}


def active_cells(terrain, center, policy):
    active = window(center, policy)
    return {p: value for p, value in terrain.items() if chunk(*p) in active and value != '?'}


def chunk_records(terrain, center, policy):
    """JSON-compatible sparse records; absence is unknown, not empty terrain."""
    records = {key: {'chunk': list(key), 'ring': ring, 'tier': ('detailed' if ring <= policy.detailed_radius else 'local' if ring <= policy.local_radius else 'extended'), 'cells': {}}
               for key, ring in window(center, policy).items()}
    for (x,z), value in active_cells(terrain, center, policy).items():
        records[chunk(x,z)]['cells'][f'{x%16},{z%16}'] = value
    return list(records.values())
