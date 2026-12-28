"""Compare what the model would have done with what the rules did. Reads the local log only."""
import argparse
import json

from ai_agent_core.state import folder


def read(lines, world=None):
    """Every question with its outcome, oldest first."""
    found = {}
    for line in lines:
        try:
            row = json.loads(line)
            if world in (None, row["world"]):
                found.setdefault(row["id"], {}).update(row)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return [row for row in found.values() if "question" in row]


def summary(rows):
    answered = [r for r in rows if "choice" in r]
    same = sum(r["choice"] == r["rules"] for r in answered)
    yield f"{len(rows)} questions, {len(answered)} answered. The model agreed with the rules {same} times."
    if answered:
        yield f"It took {sorted(r['seconds'] for r in answered)[len(answered)//2]} s, at most {max(r['seconds'] for r in answered)} s."
    for r in answered:
        if r["choice"] != r["rules"]:
            came = f" (our store changed by {r['change']:+d})" if "change" in r else ""
            yield f"{r['timestamp'][:16]} rules: {r['rules']}{came} | model: {r['choice']}. {r['reason']}"
    for why in sorted({r["failed"] for r in rows if "failed" in r}):
        yield f"No answer {sum(r.get('failed') == why for r in rows)} times: {why}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", help="only this world")
    args = parser.parse_args()
    path = folder() / "advice.jsonl"
    if not path.exists():
        print("The model has not been asked yet.")
        return
    with path.open(encoding="utf-8") as lines:
        print("\n".join(summary(read(lines, args.world))))


if __name__ == "__main__":
    main()
