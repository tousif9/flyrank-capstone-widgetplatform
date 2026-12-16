"""Checks a submission's fields against the widget's own field definitions.

The envelope (shape, types) is checked by pydantic; this is the second gate: only the fields this
widget declares, required ones present, emails that look like emails, nothing over its length.
"""
import re

from app.errors import AppError

EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,}$")
TEL = re.compile(r"^[0-9+()\-.\s]{5,32}$")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_fields(specs: list[dict], submitted: dict[str, str]) -> dict[str, str]:
    by_name = {s["name"]: s for s in specs}
    errors: list[dict] = []
    for name in submitted:
        if name not in by_name:
            errors.append({"field": name, "message": "This widget has no such field."})
    clean: dict[str, str] = {}
    for name, spec in by_name.items():
        raw = submitted.get(name, "")
        value = CONTROL.sub("", raw).strip()
        if spec["type"] != "textarea":
            value = " ".join(value.split())  # single-line fields: collapse newlines and runs of spaces
        if not value:
            if spec.get("required"):
                errors.append({"field": name, "message": f"{spec['label']} is required."})
            continue
        if len(value) > spec["max_length"]:
            errors.append({"field": name, "message": f"{spec['label']} is longer than {spec['max_length']} characters."})
        elif spec["type"] == "email" and not EMAIL.match(value):
            errors.append({"field": name, "message": f"{spec['label']} is not a valid email address."})
        elif spec["type"] == "tel" and not TEL.match(value):
            errors.append({"field": name, "message": f"{spec['label']} is not a valid phone number."})
        clean[name] = value
    if errors:
        raise AppError(422, "validation_error", "Some fields are invalid.", details=errors)
    return clean
