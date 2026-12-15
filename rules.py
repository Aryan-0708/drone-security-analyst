from model import Alert
from config import Config
from memory import Event

SEV_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def name_of(d):
    if d.type == "vehicle":
        return f"{d.attrs['color'].capitalize()} {d.attrs['make']}"
    if d.type == "person":
        return d.attrs["look"].capitalize()
    return d.event_tag.capitalize()


class RuleEngine:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.last_fired = {}      # cooldown: (entity, zone, rules, label) -> ts
        self.loiter_fired = set() # one R1 alert per stay: (entity, zone_entered_at)
        self.hazard_state = {}    # (track_id, tag) -> "possible" | "confirmed"
        self.open_reviews = {}    # entity_id -> needs_review alert awaiting a verdict
        self.active = {}          # telemetry conditions currently "on"

    # ---------- public entry point ----------
    def process(self, tel, frame, events):
        alerts = self._telemetry_alerts(tel, frame)
        grouped = {}                                   # entity_id -> (event, hits)
        for ev in events:
            for hit in self._hits(ev):
                grouped.setdefault(ev.entity.entity_id, (ev, []))[1].append(hit)
        for ev, hits in grouped.values():
            alert = self._build(ev, hits)
            if alert:
                alerts.append(alert)
        return alerts

    # ---------- entity rules R1-R4 ----------
    def _hits(self, ev: Event):
        """Rule hits for one event: list of (rule, severity, status, label)."""
        cfg, ent, d, f = self.cfg, ev.entity, ev.detection, ev.frame
        if d.type == "hazard":
            return self._hazard_hits(d)
        hits = []
        zone = cfg.zones.get(d.zone)

        # R2: restricted-zone entry (fires on the transition, not on presence)
        if (ev.kind == "zone_enter" and zone and zone.restricted
                and ent.entity_id not in zone.allowed_entities):
            hits.append(("R2", "high", "alert", "Unauthorized entry"))

        # R3: unknown vehicle after hours (on arrival, or when it also breaches R2)
        if d.type == "vehicle" and not ent.known and cfg.is_after_hours(f.ts):
            if ev.kind == "new_visit" or any(h[0] == "R2" for h in hits):
                hits.append(("R3", "medium", "needs_review",
                             "Suspicious - Verification Required"))

        # R1: loitering (dwell in the current zone beyond the zone/time threshold)
        if d.type == "person" and ev.kind == "present":
            key = (ent.entity_id, ent.zone_entered_at)
            if ev.dwell_s >= cfg.loiter_threshold(d.zone, f.ts) and key not in self.loiter_fired:
                self.loiter_fired.add(key)
                hits.append(("R1", "high", "alert", "Person loitering"))
        return hits

    def _hazard_hits(self, d):
        """R4: 'possible' at low confidence, upgraded once when confidence crosses the line."""
        key = (d.track_id, d.event_tag)
        confirmed = d.confidence >= self.cfg.hazard_confirm_conf
        state = self.hazard_state.get(key)
        if state == "confirmed" or (state == "possible" and not confirmed):
            return []
        self.hazard_state[key] = "confirmed" if confirmed else "possible"
        if confirmed:
            return [("R4", "critical", "alert", f"{d.event_tag.capitalize()} detected")]
        return [("R4", "high", "alert", f"Possible {d.event_tag}")]

    # ---------- merge + cooldown ----------
    def _build(self, ev, hits):
        cfg, ent, d, f = self.cfg, ev.entity, ev.detection, ev.frame
        rules = sorted({h[0] for h in hits})
        severity = max((h[1] for h in hits), key=SEV_RANK.get)
        if {"R2", "R3"} <= set(rules):
            severity = "critical"                      # breach + suspicious = worst case
        status = "alert" if any(h[2] == "alert" for h in hits) else "needs_review"
        label = max((h for h in hits if h[2] == status), key=lambda h: SEV_RANK[h[1]])[3]

        ck = (ent.entity_id, d.zone, tuple(rules), label)
        last = self.last_fired.get(ck)
        if last and (f.ts - last).total_seconds() < cfg.cooldown_s:
            return None                                # cooldown: suppress repeats
        self.last_fired[ck] = f.ts

        zone = d.zone.replace("_", " ")
        msg = f"{label}: {name_of(d)} at {zone}, {f.ts:%H:%M}." if d.type != "hazard" \
            else f"{label} at {zone}, {f.ts:%H:%M}."
        if "R1" in rules:
            msg += f" On site {ev.dwell_s / 60:.0f} min."
        if {"R2", "R3"} <= set(rules):
            msg += " Unknown vehicle after hours."
            old = self.open_reviews.pop(ent.entity_id, None)
            if old:                                    # escalate the earlier review
                old.status = "escalated"
                msg += f" Escalated from review flagged at {old.ts:%H:%M}."

        alert = Alert(f.ts, rules, severity, status, label, d.confidence,
                      d.zone, ent.entity_id, [f.frame_id], msg)
        if rules == ["R3"]:
            self.open_reviews[ent.entity_id] = alert
        return alert

    # ---------- R5: telemetry safety ----------
    def _edge(self, name, active, make):
        """Fire once when a condition turns on; re-arm when it turns off."""
        was = self.active.get(name, False)
        self.active[name] = active
        return [make()] if active and not was else []

    def _telemetry_alerts(self, tel, frame):
        cfg = self.cfg
        lo, hi = cfg.altitude_range_m

        def tel_alert(label, msg):
            return Alert(tel.ts, ["R5"], "high", "alert", label, 1.0,
                         tel.zone, None, [frame.frame_id], msg)

        out = []
        out += self._edge("altitude", not (lo <= tel.altitude_m <= hi), lambda: tel_alert(
            "Altitude out of range",
            f"Altitude out of range: {tel.altitude_m:.0f} m (allowed {lo:.0f}-{hi:.0f} m), {tel.ts:%H:%M}."))
        out += self._edge("battery", tel.battery_pct < cfg.battery_low_pct, lambda: tel_alert(
            "Low battery",
            f"Low battery: {tel.battery_pct:.0f}%, {tel.ts:%H:%M}. Return drone to dock."))
        out += self._edge("geofence", tel.zone not in cfg.zones, lambda: tel_alert(
            "Geofence breach", f"Drone outside known zones ({tel.zone}), {tel.ts:%H:%M}."))
        return out


if __name__ == "__main__":
    from config import default_config
    from simulator import build_day
    from memory import EntityMemory

    cfg = default_config()
    mem, engine = EntityMemory(cfg), RuleEngine(cfg)
    all_alerts = []
    for tel, fr in build_day():
        all_alerts += engine.process(tel, fr, mem.update(fr))
    for a in all_alerts:
        print(f"{a.ts:%H:%M}  {a.status:<12} {a.severity:<8} {','.join(a.rules):<6} {a.message}")