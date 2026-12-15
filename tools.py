from rules import SEV_RANK

RULE_PRIORITY = {"R2": 0, "R1": 1, "R3": 2, "R4": 3, "R5": 4}
NOUN = {"vehicle": ("vehicle", "vehicles"), "person": ("person", "people"),
        "hazard": ("hazard", "hazards")}


def _labels(idx):
    rows = idx._rows("SELECT DISTINCT track_id, label FROM detections")
    return {r["track_id"]: r["label"] for r in rows}


def day_overview(r):
    idx = r["index"]
    start, end, n = idx.db.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM frames").fetchone()
    by_type = {}
    for e in idx.entities():
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    return {"start": start, "end": end, "frames": n, "by_type": by_type,
            "entities": sum(by_type.values()), "alerts": len(idx.alerts())}


def list_objects(r):
    labels = _labels(r["index"])
    return [{"label": labels.get(e["entity_id"], e["entity_id"]), "type": e["type"],
             "visits": e["visit_count"], "first": e["first_seen"][11:16],
             "last": e["last_seen"][11:16], "known": bool(e["known"])}
            for e in r["index"].entities()]


def find_object(r, text, start=None, end=None):
    return r["index"].find_object(text, start, end)


def frames_between(r, start, end):
    return r["index"].frames_between(start, end)


def object_visits(r, text):
    ids = {row["track_id"] for row in r["index"].find_object(text)}
    return [x for x, e in zip(list_objects(r), r["index"].entities())
            if e["entity_id"] in ids]


def get_alerts(r, start=None, end=None):
    rows = r["index"].alerts()
    if start and end:
        s, e = start.isoformat(sep=" "), end.isoformat(sep=" ")
        rows = [a for a in rows if s <= a["ts"] <= e]
    return rows


def _count(n, kind):
    one, many = NOUN.get(kind, (kind, kind + "s"))
    return f"{n} {one if n == 1 else many}"


def one_sentence_summary(r):
    """Deterministic summary: most severe alert per rule/zone, shown in time order."""
    o = day_overview(r)
    ranked = sorted(r["index"].alerts(), key=lambda a: (
        -SEV_RANK[a["severity"]], RULE_PRIORITY.get(a["rules"].split(",")[0], 9), a["ts"]))
    top, seen = [], set()
    for a in ranked:
        key = (a["rules"].split(",")[0], a["zone"])
        if key not in seen and len(top) < 3:
            seen.add(key)
            top.append(a)
    top.sort(key=lambda a: a["ts"])
    bits = [f"{a['label'].lower()} at {a['zone'].replace('_', ' ')} ({a['ts'][11:16]})" for a in top]
    types = ", ".join(_count(n, t) for t, n in o["by_type"].items())
    nextday = " the next day" if o["start"][:10] != o["end"][:10] else ""
    if not bits:
        tail = "raised no alerts"
    else:
        highlights = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        tail = f"raised {o['alerts']} alerts, most notably {highlights}"
    return (f"From {o['start'][11:16]} to {o['end'][11:16]}{nextday} the drone tracked "
            f"{o['entities']} distinct objects ({types}) and {tail}.")