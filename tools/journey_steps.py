"""Strict event and log matching shared by installed and development evidence readers."""
import json
import re

from record_modules import decode, require


def exact(actual, expected, label):
    # In JSON true, 1 and 1.0 are distinct even though they compare equal in Python.
    require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True), label)


def check_log(raw, events):
    text = raw.decode("utf-8")
    require(not any(error in text for error in ("Traceback", "AssertionError", "CRITICAL", "ERROR")),
            "errors in GTK log")
    actual = [decode(line) for line in text.splitlines() if line.lstrip().startswith("{")]
    exact(actual, events, "run log disagrees with saved events")


def ordered(events, order, captures):
    require(type(events) is list and len(events) == len(order)
            and all(type(e) is dict and e.get("event") == name for e, name in zip(events, order, strict=True)),
            "missing, repeated or reordered step")
    rows = dict(zip(order, events, strict=True))
    exact(rows["finished"], dict(event="finished", status=0), "incomplete window close")
    pins = set()
    for name in captures:
        pin = rows[name].get("screenshot")
        require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin) and pin not in pins, "missing or reused screen")
        exact(rows[name], dict(event=name, screenshot=pin), "unexpected screenshot data")
        pins.add(pin)
    return rows
