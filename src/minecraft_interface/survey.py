"""Display the adapter's north-up, eleven-block terrain sample."""
from math import floor


def valid_survey(sample, position):
    if not isinstance(sample, dict) or sample.get("center") != [floor(n+up) for n, up in zip(position, (0, .07, 0))]:  # Farmland is a little lower.
        return False
    rows = sample.get("rows")
    return (isinstance(rows, list) and len(rows) == 11
            and all(isinstance(row, str) and len(row) == 11
                    and set(row) <= set(".p+-v#~!?") for row in rows))


def display(sample):
    x, y, z = sample["center"]
    print(f"North up, east right. Center block {x}, {y}, {z}")
    for index, row in enumerate(sample["rows"]):
        cells = list(row)
        if index == 5:
            cells[5] = "@"
        print(f"Z {z + index - 5:5}  " + " ".join(cells))
    print("@ center   . level   p plant   + rise   - lower   v gap")
    print("# blocked   ~ water   ! hazard   ? unknown")
