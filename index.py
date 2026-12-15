import json
import sqlite3
from rules import name_of

# Maps a model name to the generic word a user would search for.
SYNONYMS = {"f150": "truck", "hilux": "truck", "sprinter": "van", "civic": "car"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    frame_id INTEGER PRIMARY KEY, ts TEXT, drone_id TEXT, zone TEXT, description TEXT);
CREATE TABLE IF NOT EXISTS telemetry (
    ts TEXT, drone_id TEXT, zone TEXT, altitude_m REAL, battery_pct REAL, status TEXT);
CREATE TABLE IF NOT EXISTS detections (
    id INTEGER PRIMARY KEY AUTOINCREMENT, frame_id INTEGER, ts TEXT, track_id TEXT,
    type TEXT, zone TEXT, label TEXT, confidence REAL, event_tag TEXT, search_text TEXT);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, rules TEXT, severity TEXT, status TEXT,
    label TEXT, confidence REAL, zone TEXT, entity_id TEXT, frame_ids TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT PRIMARY KEY, type TEXT, attrs TEXT, first_seen TEXT, last_seen TEXT,
    visit_count INTEGER, known INTEGER);
CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(ts);
CREATE INDEX IF NOT EXISTS idx_det_ts ON detections(ts);
CREATE INDEX IF NOT EXISTS idx_det_track ON detections(track_id);
"""


def _ts(dt):
    return dt.isoformat(sep=" ")          # sortable text: "2026-12-14 12:00:00"


def _search_text(d):
    """Everything a person might search for, in one lowercase string."""
    words = [d.type, d.zone.replace("_", " ")] + [str(v) for v in d.attrs.values()]
    if d.event_tag:
        words.append(d.event_tag)
    blob = " ".join(words).lower()
    extra = [word for key, word in SYNONYMS.items() if key in blob]
    return f"{blob} {' '.join(extra)}".strip()


class FrameIndex:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)  # Streamlit uses threads
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---------- writes ----------
    def add_step(self, tel, frame):
        self.db.execute("INSERT INTO telemetry VALUES (?,?,?,?,?,?)",
                        (_ts(tel.ts), tel.drone_id, tel.zone, tel.altitude_m,
                         tel.battery_pct, tel.status))
        self.db.execute("INSERT INTO frames VALUES (?,?,?,?,?)",
                        (frame.frame_id, _ts(frame.ts), frame.drone_id, frame.zone,
                         frame.description))
        for d in frame.detections:
            self.db.execute(
                "INSERT INTO detections (frame_id, ts, track_id, type, zone, label, "
                "confidence, event_tag, search_text) VALUES (?,?,?,?,?,?,?,?,?)",
                (frame.frame_id, _ts(frame.ts), d.track_id, d.type, d.zone, name_of(d),
                 d.confidence, d.event_tag, _search_text(d)))
        self.db.commit()

    def add_alerts(self, alerts):
        for a in alerts:
            self.db.execute(
                "INSERT INTO alerts (ts, rules, severity, status, label, confidence, zone, "
                "entity_id, frame_ids, message) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (_ts(a.ts), ",".join(a.rules), a.severity, a.status, a.label, a.confidence,
                 a.zone, a.entity_id, ",".join(map(str, a.frame_ids)), a.message))
        self.db.commit()

    def add_entities(self, entities):
        for e in entities:
            self.db.execute(
                "INSERT OR REPLACE INTO entities VALUES (?,?,?,?,?,?,?)",
                (e.entity_id, e.type, json.dumps(e.attrs), _ts(e.first_seen),
                 _ts(e.last_seen), e.visit_count, int(e.known)))
        self.db.commit()

    # ---------- reads ----------
    def _rows(self, sql, params=()):
        return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def frames_between(self, start, end):
        return self._rows("SELECT * FROM frames WHERE ts BETWEEN ? AND ? ORDER BY ts",
                          (_ts(start), _ts(end)))

    def find_object(self, text, start=None, end=None):
        """All sightings matching every word in `text`, e.g. 'truck' or 'blue truck'."""
        sql = ("SELECT ts, zone, label, track_id, frame_id, confidence "
               "FROM detections WHERE 1=1")
        params = []
        for term in text.lower().split():
            sql += " AND search_text LIKE ?"
            params.append(f"%{term}%")
        if start and end:
            sql += " AND ts BETWEEN ? AND ?"
            params += [_ts(start), _ts(end)]
        return self._rows(sql + " ORDER BY ts", params)

    def alerts(self, status=None):
        if status:
            return self._rows("SELECT * FROM alerts WHERE status=? ORDER BY ts", (status,))
        return self._rows("SELECT * FROM alerts ORDER BY ts")

    def entities(self):
        return self._rows("SELECT * FROM entities ORDER BY first_seen")

    def telemetry(self):
        return self._rows("SELECT * FROM telemetry ORDER BY ts")