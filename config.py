from dataclasses import dataclass, field
from datetime import datetime, time


@dataclass
class ZoneConfig:
    name: str
    restricted: bool = False
    allowed_entities: list = field(default_factory=list)


@dataclass
class Config:
    zones: dict = field(default_factory=dict)            # name -> ZoneConfig
    after_hours_start: time = time(22, 0)
    after_hours_end: time = time(6, 0)
    loiter_s: dict = field(default_factory=dict)         # zone -> {"day": s, "night": s}
    default_loiter_s: dict = field(default_factory=lambda: {"day": 600, "night": 120})
    allowlist: list = field(default_factory=list)        # known entity IDs
    cooldown_s: int = 300
    battery_low_pct: float = 20.0
    altitude_range_m: tuple = (5.0, 120.0)
    absence_gap_s: int = 300   # unseen this long = left; next sighting is a new visit
    hazard_confirm_conf: float = 0.8   # below this, a hazard is reported as "possible"

    def is_after_hours(self, ts: datetime) -> bool:
        t = ts.time()
        s, e = self.after_hours_start, self.after_hours_end
        if s <= e:                       # window doesn't cross midnight
            return s <= t < e
        return t >= s or t < e           # window crosses midnight (22:00-06:00)        # window crosses midnight (22:00-06:00)

    def loiter_threshold(self, zone: str, ts: datetime) -> int:
        period = "night" if self.is_after_hours(ts) else "day"
        return self.loiter_s.get(zone, self.default_loiter_s)[period]


def default_config() -> Config:
    return Config(
        zones={
            "main_gate": ZoneConfig("main_gate"),
            "driveway": ZoneConfig("driveway"),
            "garage": ZoneConfig("garage", restricted=True, allowed_entities=["veh_f150"]),
            "storage_yard": ZoneConfig("storage_yard", restricted=True),
        },
        allowlist=["veh_f150", "veh_owner_sedan"],
        loiter_s={"main_gate": {"day": 600, "night": 120}},
    )