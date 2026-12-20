"""Match real KMS session actions to Gallery's request, load and paint events."""
from peer_replay import RENDER, check_frame, integers, matches, ordered
from record_modules import require


def confirmation(events, again, effect, *, require_sent=False):
    # The keyboard worker replies after key-up. Gallery can legally act before
    # that reply. Older trials only recorded the end of Tab and its 350 ms pause.
    action, prompt, outcome = (("restore-session", "04-consent", "05-resumed") if again else
                               ("save-session", "16-consent", "opted-in"))
    labels = [(e["event"], e.get("action")) for e in events]
    steps = [("key", action), (prompt, None), ("key", "tab"), ("key", "accept"), (outcome, None)]
    require(all(labels.count(name) == 1 for name in steps), "missing or duplicate consent")
    start = labels.index(steps[0])
    require(labels[start:start+5] == steps, "prompt, focus and consent order")
    tab, accept, result = events[start+2:start+5]
    earliest = tab["ns"] + 350_000_000
    sent = accept.get("sent", None if require_sent else earliest)
    require(type(sent) is int and earliest <= sent < accept["ns"] < result["ns"]
            and sent < effect < result["ns"], "effect outside confirmation interval")


def request(row, number, index):
    require(row["event"] == "request" and integers(row, "number", "index", "count")
            and (row["number"], row["index"], row["count"]) == (number, index, 2), "wrong KMS request")


def loaded(row, number, valid):
    require(row["event"] == "loaded" and integers(row, "number") and row["number"] == number
            and type(row["hit"]) is bool and row["valid"] is valid, "wrong KMS load")


def frames(trace, intervals):
    """After each single action, match a complete frame or an offline refusal."""
    records = [r for r in trace if r["event"] in RENDER]
    require(ordered(records), "KMS render clock")
    at = 0
    for start, end, number, index, valid in intervals:
        size = 3 if valid else 2
        batch = records[at:at+size]
        require(len(batch) == size and start < batch[0]["ns"] and batch[-1]["ns"] < end,
                "missing or mistimed KMS frame")
        request(batch[0], number, index)
        loaded(batch[1], number, valid)
        if valid:
            require(batch[2]["event"] == "paint", "missing KMS paint")
            check_frame(batch[2], batch[1], index, 2)
        at += size
    require(at == len(records), "unexpected KMS rendering")


def navigation(keys, start, end, action, number, index, valid=True):
    # The previous screenshot is too early to establish causality. Use the
    # dispatch time when available, including for a refused offline request.
    if keys is not None:
        moves = [e for e in keys if e["action"] == action and start < e["ns"] < end]
        require(len(moves) == 1 and start < moves[0]["sent"] < moves[0]["ns"],
                "missing or misplaced KMS navigation key")
        start = moves[0]["sent"]
    return start, end, number, index, valid


def restored(trace, scenes, usb, *, keys=None):
    # Each restored window starts with request number 1. Match the two visible
    # indices, without imposing an order on the independent decoder completions.
    records = [r for r in trace if r["event"] in RENDER or r["event"] == "session_restored"]
    require(ordered(records) and len(records) >= 7 and records[2]["event"] == "session_restored"
            and sum(r["event"] == "session_restored" for r in records) == 1
            and records[6]["ns"] < scenes["05-resumed"], "incomplete two-window restore")
    request(records[0], 1, 0)
    request(records[1], 1, 1)
    pending = {}
    remaining = {0, 1}
    for row in records[3:7]:
        if row["event"] == "loaded":
            loaded(row, 1, True)
            pending.setdefault(row["hit"], []).append(row)
        else:
            require(row["event"] == "paint" and row["index"] in remaining and type(row["hit"]) is bool
                    and pending.get(row["hit"]), "missing or repeated restored picture")
            check_frame(row, pending[row["hit"]].pop(), row["index"], 2)
            remaining.remove(row["index"])
    require(not remaining, "missing restored window")
    switched = scenes["06-offline" if usb else "06-tab"]
    frames(records[7:], [navigation(keys, scenes["05-resumed"], switched, "next-tab", 2, 0, not usb),
                         navigation(keys, switched, scenes["07-next"], "next", 3, 1),
                         navigation(keys, scenes["07-next"], scenes["08-retained"], "next-tab", 4, 0)])


def check_login(events, trace, after, screens, rows, *, usb, require_sent):
    again = after is None
    markers = [e for e in events if e["event"] not in ("key", "visible", "launched")]
    by_name = {e["event"]: e for e in markers}
    require(len(by_name) == len(markers), "duplicate KMS checkpoint")
    ns = {k: v["ns"] for k, v in by_name.items()}
    keys = [e for e in events if e["event"] == "key"]
    require_sent = require_sent or any("sent" in e for e in keys)
    if not require_sent:
        keys = None  # Legacy recordings have only the key-up acknowledgement.
    for previous, row in zip(events, events[1:]):
        if row["event"] == "key" and require_sent:
            require(type(row.get("sent")) is int and previous["ns"] < row["sent"] < row["ns"],
                    "invalid key dispatch time")
    active = trace if again else after
    require(trace and active and ordered(trace) and ordered(active) and ns["02-harbor"] < trace[0]["ns"]
            and active[-1]["ns"] < ns["logout"], "viewer outside KMS login")
    actions = [e for e in active if e["event"] in ("session_saved", "session_restored")]
    require(len(actions) == 1 and actions[0]["event"] == ("session_restored" if again else "session_saved"),
            "wrong KMS session action")
    if again:
        restored(trace, ns, usb, keys=keys)
        first = next(r["ns"] for r in trace if r["event"] in RENDER or r["event"] == "prefetch")
        confirmation(events, True, first, require_sent=require_sent)
        hidden = [screens[name][slot] for name in ("03-empty", "04-consent") for slot in (1, 2)]
        if usb:
            hidden.append(screens["06-offline"][1])
        require(not any(matches(pixel, r["rgb"]) for pixel in hidden for r in rows),
                "private pixels before consent or on an offline tab")
        continued, placement = by_name["continued"], by_name["manual-placement"]
        require((continued["windows"], continued["tabs"], continued["active"]) == (2, 3, [6, 11])
                and (placement["visible"], placement["other"]) == (6, 11)
                and ns["05-resumed"] < ns["continued"] < ns["07-next"] < ns["08-retained"]
                < ns["09-user-stack"] < ns["10-user-visible"] < ns["manual-placement"],
                "restored or manually stacked window position")
        return

    require(not any(e["event"] in ("session_saved", "session_restored") for e in trace),
            "unexpected session action before reopening")
    launches = [e for e in events if e["event"] == "launched"]
    require([(e["generation"], e["index"]) for e in launches] == [(1, 0), (2, 6)]
            and trace[-1]["ns"] < after[0]["ns"] and ns["06-located"] < after[0]["ns"],
            "wrong launch or overlapping viewers")
    frames(trace, [(ns["02-harbor"], launches[0]["ns"], 1, 0, True),
                   navigation(keys, ns["03-visible"], ns["04-next"], "next", 2, 1),
                   navigation(keys, ns["04-next"], ns["05-previous"], "previous", 3, 0)])
    frames(after, [(ns["06-located"], launches[1]["ns"], 1, 0, True),
                   navigation(keys, ns["07-reopened"], ns["08-reopened-next"], "next", 2, 1),
                   (ns["rebound"], ns["08-tab"], 3, 0, True),
                   navigation(keys, ns["08-tab"], ns["08-back"], "next-tab", 4, 1),
                   (ns["08-back"], ns["09-added"], 1, 0, True),
                   navigation(keys, ns["11-exposed"], ns["12-received"], "previous", 5, 0),
                   navigation(keys, ns["13-returned"], ns["14-front"], "next", 2, 1)])
    cards = by_name["cards"]
    require((cards["first"], cards["other"], cards["selected"]) == (6, 11, 6)
            and ns["10-stack"] < ns["11-exposed"] < ns["12-received"] < ns["13-returned"]
            < ns["14-front"] < ns["15-retained"] < ns["cards"], "wrong stack or selected card")
    confirmation(events, False, actions[0]["ns"], require_sent=require_sent)
