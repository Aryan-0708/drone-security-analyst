from datetime import datetime, timedelta
from model import Detection, Frame, Telemetry

BASE = datetime(2026, 12, 14)
DRONE = "dock_01"


def _t(h, m, day=0):
    return BASE + timedelta(days=day, hours=h, minutes=m)


def veh(tid, zone, color, make, conf=0.95):
    return Detection(tid, "vehicle", zone, {"color": color, "make": make}, conf)


def person(tid, zone, look, conf=0.9):
    return Detection(tid, "person", zone, {"look": look}, conf)


def hazard(tid, zone, tag, conf):
    return Detection(tid, "hazard", zone, {}, conf, event_tag=tag)


def f150(z):   return veh("veh_f150", z, "blue", "Ford F150")
def sedan(z):  return veh("veh_owner_sedan", z, "silver", "Honda Civic")
def van(z):    return veh("veh_delivery_van", z, "white", "Mercedes Sprinter")
def stranger(z): return veh("veh_unknown1", z, "black", "Toyota Hilux")
def visitor(z):  return person("per_visitor1", z, "man in grey jacket")
def night_p(z):  return person("per_night1", z, "person in dark hoodie", 0.85)


def describe(dets):
    """Text description of a frame, generated from its detections."""
    if not dets:
        return "No activity."
    parts = []
    for d in dets:
        zone = d.zone.replace("_", " ")
        if d.type == "vehicle":
            a = d.attrs
            parts.append(f"{a['color'].capitalize()} {a['make']} at {zone}")
        elif d.type == "person":
            parts.append(f"{d.attrs['look'].capitalize()} at {zone}")
        else:
            parts.append(f"{d.event_tag.capitalize()} at {zone}")
    return ". ".join(parts) + "."


# (hour, minute, day_offset, drone_zone, detections, battery_pct, altitude_m)
SCRIPT = [
    (11, 0, 0, "driveway",     [],                                           95, 40),
    (11, 59, 0, "driveway",    [f150("driveway")],                           93, 40),
    (12, 0, 0, "garage",       [f150("garage")],                             93, 40),
    (12, 1, 0, "garage",       [f150("garage")],                             92, 40),
    (13, 20, 0, "main_gate",   [van("main_gate")],                           88, 40),
    (13, 21, 0, "driveway",    [van("driveway")],                            88, 40),
    (14, 10, 0, "garage",      [hazard("haz_smoke1", "garage", "smoke", 0.6)], 85, 40),
    (14, 11, 0, "garage",      [hazard("haz_smoke1", "garage", "smoke", 0.9)], 85, 40),
    (15, 30, 0, "driveway",    [f150("driveway")],                           80, 40),
    (15, 31, 0, "garage",      [f150("garage")],                             80, 40),
    (16, 0, 0, "main_gate",    [visitor("main_gate")],                       76, 40),
    (16, 1, 0, "main_gate",    [visitor("main_gate")],                       76, 40),
    (16, 2, 0, "main_gate",    [visitor("main_gate")],                       76, 40),
    (16, 3, 0, "main_gate",    [visitor("main_gate")],                       76, 40),
    (18, 0, 0, "main_gate",    [sedan("main_gate")],                         70, 40),
    (18, 1, 0, "driveway",     [sedan("driveway")],                          70, 40),
    (19, 0, 0, "main_gate",    [],                                           68, 135),  # altitude breach
    (0, 1, 1, "main_gate",     [night_p("main_gate")],                       55, 40),
    (0, 2, 1, "main_gate",     [night_p("main_gate")],                       55, 40),
    (0, 3, 1, "main_gate",     [night_p("main_gate")],                       55, 40),
    (0, 4, 1, "main_gate",     [night_p("main_gate")],                       55, 40),
    (1, 58, 1, "main_gate",    [stranger("main_gate")],                      40, 40),
    (1, 59, 1, "driveway",     [stranger("driveway")],                       40, 40),
    (2, 0, 1, "storage_yard",  [stranger("storage_yard")],                   39, 40),
    (2, 1, 1, "storage_yard",  [stranger("storage_yard")],                   39, 40),
    (2, 10, 1, "main_gate",    [],                                           18, 35),   # low battery
]


def build_day():
    """Return a time-ordered list of (Telemetry, Frame) pairs."""
    out = []
    for i, (h, m, day, zone, dets, batt, alt) in enumerate(SCRIPT, start=1):
        ts = _t(h, m, day)
        tel = Telemetry(ts, DRONE, zone, alt, batt)
        frame = Frame(i, ts, DRONE, zone, describe(dets), dets)
        out.append((tel, frame))
    return sorted(out, key=lambda p: p[1].ts)


if __name__ == "__main__":
    for tel, fr in build_day():
        print(f"{fr.ts:%H:%M}  batt={tel.battery_pct:>3.0f}%  alt={tel.altitude_m:>3.0f}m  {fr.description}")