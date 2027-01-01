"""How long to keep at a piece of work. The questions, and what each answer means, come from the knowledge files."""


def walk_through(kind, facts, rules, interests):
    """Answer the questions that matter for this kind of work, in their order. Return the minutes, or None for as long as it takes, and the answers."""
    work, answers = rules["work"][kind], []
    minutes, most = work["minutes"], float("inf")
    facts = dict(facts, interest=interests[work["interest"]], whole=work.get("whole", False))
    for name in work["ask"]:
        question, value = rules["questions"][name], facts.get(name)
        if value is None:
            continue  # He cannot tell.
        if "below" in question:
            value = value < question["below"]
        answers.append((question["ask"], value))
        if "middle" in question:
            if value >= question["to_the_end_from"]:
                return None, answers
            minutes *= value/question["middle"]
        elif question.get("limit"):
            most = min(most, value)
        else:
            effect = question.get("yes" if value else "no", {})
            if effect.get("to_the_end"):
                return None, answers
            minutes *= effect.get("times", 1)
    return max(rules["least"], min(minutes, most)), answers
