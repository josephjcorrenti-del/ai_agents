"""Validate the JSON Schema subset used by knowledge/schemas. Unsupported keywords are errors."""
import math
import re

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}
NOTES = {"$schema", "$defs", "title", "description"}


def same(a, b):
    return type(a) is type(b) and a == b


def is_type(value, kind):
    if kind == "integer":
        return type(value) is int
    if kind == "number":
        return type(value) in (int, float) and math.isfinite(value)
    return type(value) is TYPES[kind]


def check(value, schema, root=None, at="$"):
    root = schema if root is None else root

    def fail(reason):
        raise ValueError(f"Invalid knowledge at {at}: {reason}")

    # Test the type first so later keywords can rely on it.
    for key, rule in sorted(schema.items(), key=lambda pair: pair[0] != "type"):
        if key in NOTES:
            continue
        if key == "$ref":
            check(value, root["$defs"][rule.removeprefix("#/$defs/")], root, at)
        elif key == "type":
            if not is_type(value, rule):
                fail(f"expected {rule}")
        elif key == "const":
            if not same(value, rule):
                fail(f"expected {rule!r}")
        elif key == "enum":
            if not any(same(value, option) for option in rule):
                fail(f"unsupported value {value!r}")
        elif key == "required":
            for name in rule:
                if name not in value:
                    fail(f"missing {name}")
        elif key == "properties":
            for name, child in rule.items():
                if name in value:
                    check(value[name], child, root, f"{at}.{name}")
        elif key == "additionalProperties":
            for name in value.keys() - schema.get("properties", {}).keys():
                if rule is False:
                    fail(f"unknown key {name}")
                check(value[name], rule, root, f"{at}.{name}")
        elif key == "propertyNames":
            for name in value:
                check(name, rule, root, f"{at}.{name}")
        elif key == "items":
            for index, item in enumerate(value):
                check(item, rule, root, f"{at}[{index}]")
        elif key == "minItems":
            if len(value) < rule:
                fail("too few items")
        elif key == "uniqueItems":
            if rule and any(same(a, b) for i, a in enumerate(value) for b in value[:i]):
                fail("duplicate items")
        elif key == "minimum":
            if value < rule:
                fail(f"below {rule}")
        elif key == "exclusiveMinimum":
            if value <= rule:
                fail(f"must exceed {rule}")
        elif key == "maximum":
            if value > rule:
                fail(f"above {rule}")
        elif key == "pattern":
            if "\n" in value or not re.search(rule, value):
                fail("malformed text")
        else:
            raise ValueError(f"Unsupported schema keyword {key}")
