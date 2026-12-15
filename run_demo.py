from datetime import datetime
from config import default_config
from simulator import build_day
from memory import EntityMemory
from rules import RuleEngine, name_of
from index import FrameIndex


def log_line(ev, is_new_visit):
    d, f = ev.detection, ev.frame
    line = f"{name_of(d)} spotted at {d.zone.replace('_', ' ')}, {f.ts:%H:%M}."
    if is_new_visit and ev.entity.visit_count > 1:
        line += f" (visit {ev.entity.visit_count})"
    return line


def run_pipeline(cfg=None, db_path=":memory:"):
    cfg = cfg or default_config()
    mem, engine, idx = EntityMemory(cfg), RuleEngine(cfg), FrameIndex(db_path)
    logs, alerts = [], []
    for tel, fr in build_day():
        events = mem.update(fr)
        new_visits = {ev.entity.entity_id for ev in events if ev.kind == "new_visit"}
        logs += [(fr.ts, log_line(ev, ev.entity.entity_id in new_visits))
                 for ev in events if ev.kind == "zone_enter"]
        alerts += engine.process(tel, fr, events)
        idx.add_step(tel, fr)
    idx.add_alerts(alerts)                       # <- these two lines save alerts and
    idx.add_entities(mem.entities.values())      #    objects into the database
    return {"cfg": cfg, "memory": mem, "index": idx, "logs": logs, "alerts": alerts}


if __name__ == "__main__":
    r = run_pipeline()
    idx = r["index"]

    print("=== LOGS ===")
    for _, line in r["logs"]:
        print(line)

    print("\n=== ALERTS ===")
    for a in r["alerts"]:
        print(f"{a.ts:%H:%M}  {a.status:<12} {a.severity:<8} {','.join(a.rules):<6} {a.message}")

    print("\n=== QUERY: all truck events ===")
    for row in idx.find_object("truck"):
        print(f"{row['ts'][11:16]}  {row['label']} at {row['zone'].replace('_', ' ')}")

    print("\n=== QUERY: frames 13:00-14:30 ===")
    for row in idx.frames_between(datetime(2026, 12, 14, 13, 0), datetime(2026, 12, 14, 14, 30)):
        print(f"{row['ts'][11:16]}  {row['description']}")