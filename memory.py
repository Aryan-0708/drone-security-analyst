from dataclasses import dataclass
from config import Config
from model import Detection, Entity, Frame


@dataclass
class Event:
    kind: str            # "new_visit" | "zone_enter" | "present"
    entity: Entity
    detection: Detection
    frame: Frame
    dwell_s: float       # seconds spent in the current zone as of this frame


class EntityMemory:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.entities: dict[str, Entity] = {}

    def update(self, frame: Frame) -> list[Event]:
        """Fold one frame into memory and return the events it produced."""
        events = []
        for d in frame.detections:
            ent = self.entities.get(d.track_id)

            if ent is None:                                   # first ever sighting
                ent = Entity(d.track_id, d.type, d.attrs, frame.ts, frame.ts,
                             1, d.zone, frame.ts, d.track_id in self.cfg.allowlist)
                self.entities[d.track_id] = ent
                kinds = ["new_visit", "zone_enter"]
            else:
                gap = (frame.ts - ent.last_seen).total_seconds()
                if gap > self.cfg.absence_gap_s:              # was gone, now back
                    ent.visit_count += 1
                    ent.current_zone, ent.zone_entered_at = d.zone, frame.ts
                    kinds = ["new_visit", "zone_enter"]
                elif d.zone != ent.current_zone:              # moved to another zone
                    ent.current_zone, ent.zone_entered_at = d.zone, frame.ts
                    kinds = ["zone_enter"]
                else:                                         # still in the same place
                    kinds = ["present"]

            ent.last_seen = frame.ts
            dwell = (frame.ts - ent.zone_entered_at).total_seconds()
            events.extend(Event(k, ent, d, frame, dwell) for k in kinds)
        return events


if __name__ == "__main__":
    from config import default_config
    from simulator import build_day

    mem = EntityMemory(default_config())
    for tel, fr in build_day():
        mem.update(fr)
    for e in mem.entities.values():
        print(f"{e.entity_id:<18} {e.type:<8} visits={e.visit_count} "
              f"first={e.first_seen:%H:%M} last={e.last_seen:%H:%M} known={e.known}")