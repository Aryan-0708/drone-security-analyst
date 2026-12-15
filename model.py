from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Detection:
    track_id: str                 # persistent ID, e.g. "veh_f150"
    type: str                     # "person" | "vehicle"
    zone: str
    attrs: dict = field(default_factory=dict)   # {"color": "blue", "make": "Ford F150"}
    confidence: float = 1.0
    event_tag: Optional[str] = None             # "smoke" | "fire" | "fall" | "collision"


@dataclass
class Telemetry:
    ts: datetime
    drone_id: str
    zone: str
    altitude_m: float
    battery_pct: float
    status: str = "ok"


@dataclass
class Frame:
    frame_id: int
    ts: datetime
    drone_id: str
    zone: str
    description: str
    detections: list = field(default_factory=list)


@dataclass
class Entity:
    entity_id: str
    type: str
    attrs: dict
    first_seen: datetime
    last_seen: datetime
    visit_count: int = 0
    current_zone: Optional[str] = None
    zone_entered_at: Optional[datetime] = None
    known: bool = False


@dataclass
class Alert:
    ts: datetime
    rules: list                   # merged rules, e.g. ["R2", "R3"]
    severity: str                 # "low" | "medium" | "high" | "critical"
    status: str                   # "alert" | "needs_review"
    label: str
    confidence: float
    zone: str
    entity_id: Optional[str]
    frame_ids: list
    message: str