from datetime import datetime, timedelta
import pytest

from config import default_config
from model import Detection, Frame, Telemetry
from memory import EntityMemory
from rules import RuleEngine
from run_demo import run_pipeline

D = datetime(2026, 12, 14)


def at(h, m, day=0):
    return D + timedelta(days=day, hours=h, minutes=m)


# ---------- helpers ----------
def stranger(zone):
    return Detection("veh_x", "vehicle", zone, {"color": "black", "make": "Toyota Hilux"})


def person(zone):
    return Detection("per_x", "person", zone, {"look": "person in grey coat"})


def run_steps(steps):
    """steps: list of (timestamp, detections). Returns every alert raised."""
    cfg = default_config()
    mem, eng = EntityMemory(cfg), RuleEngine(cfg)
    alerts = []
    for i, (ts, dets) in enumerate(steps, start=1):
        fr = Frame(i, ts, "dock_01", "main_gate", "test", dets)
        tel = Telemetry(ts, "dock_01", "main_gate", 40, 90)
        alerts += eng.process(tel, fr, mem.update(fr))
    return alerts


def person_stay(start, minutes):
    return [(start + timedelta(minutes=i), [person("main_gate")]) for i in range(minutes + 1)]


def summary(alerts):
    return [(f"{a.ts:%H:%M}", a.rules) for a in alerts]


# ---------- the scripted day ----------
@pytest.fixture(scope="module")
def day():
    return run_pipeline()


def by_entity(day, eid):
    return [a for a in day["alerts"] if a.entity_id == eid]


def test_truck_logged_correctly(day):
    lines = [l for _, l in day["logs"]]
    assert "Blue Ford F150 spotted at garage, 12:00." in lines


def test_repeat_visit_is_annotated(day):
    lines = [l for _, l in day["logs"]]
    assert "Blue Ford F150 spotted at driveway, 15:30. (visit 2)" in lines


def test_f150_counted_as_two_visits(day):
    assert day["memory"].entities["veh_f150"].visit_count == 2


def test_exact_alert_set(day):
    assert summary(day["alerts"]) == [
        ("14:10", ["R4"]), ("14:11", ["R4"]), ("19:00", ["R5"]), ("00:03", ["R1"]),
        ("01:58", ["R3"]), ("02:00", ["R2", "R3"]), ("02:10", ["R5"]),
    ]


def test_loitering_alert_raised_at_night(day):
    a = [x for x in day["alerts"] if x.rules == ["R1"]][0]
    assert f"{a.ts:%H:%M}" == "00:03" and "Person in dark hoodie" in a.message


def test_breach_escalates_earlier_review(day):
    hilux = by_entity(day, "veh_unknown1")
    assert [a.rules for a in hilux] == [["R3"], ["R2", "R3"]]
    assert hilux[0].status == "escalated"
    assert hilux[1].status == "alert" and hilux[1].severity == "critical"


def test_smoke_possible_then_confirmed(day):
    r4 = [a for a in day["alerts"] if a.rules == ["R4"]]
    assert [a.label for a in r4] == ["Possible smoke", "Smoke detected"]
    assert r4[1].severity == "critical"


def test_telemetry_alerts(day):
    r5 = [a for a in day["alerts"] if a.rules == ["R5"]]
    assert [a.label for a in r5] == ["Altitude out of range", "Low battery"]


@pytest.mark.parametrize("eid", ["veh_f150", "veh_delivery_van", "per_visitor1", "veh_owner_sedan"])
def test_expected_silent_entities(day, eid):
    assert by_entity(day, eid) == []     # allowed, daytime, under threshold, known


def test_find_all_truck_events(day):
    assert len(day["index"].find_object("truck")) == 9


def test_find_blue_truck_narrows_to_f150(day):
    rows = day["index"].find_object("blue truck")
    assert len(rows) == 5 and {r["track_id"] for r in rows} == {"veh_f150"}


def test_object_query_respects_time_window(day):
    rows = day["index"].find_object("truck", at(12, 0), at(13, 0))
    assert [r["ts"][11:16] for r in rows] == ["12:00", "12:01"]


def test_frames_between(day):
    assert len(day["index"].frames_between(at(13, 0), at(14, 30))) == 4


# ---------- edge cases with hand-built input ----------
@pytest.mark.parametrize("h,m,expected", [
    (21, 59, False), (22, 0, True), (23, 30, True), (0, 1, True),
    (5, 59, True), (6, 0, False), (12, 0, False)])
def test_after_hours_window_wraps_midnight(h, m, expected):
    assert default_config().is_after_hours(at(h, m)) is expected


@pytest.mark.parametrize("h,m,expect_review", [
    (21, 59, False), (22, 0, True), (5, 59, True), (6, 0, False)])
def test_unknown_vehicle_review_follows_window(h, m, expect_review):
    alerts = run_steps([(at(h, m), [stranger("main_gate")])])
    if expect_review:
        assert [(a.rules, a.status) for a in alerts] == [(["R3"], "needs_review")]
    else:
        assert alerts == []


def test_restricted_entry_fires_once_while_vehicle_stays():
    alerts = run_steps([(at(12, i), [stranger("storage_yard")]) for i in range(5)])
    assert [a.rules for a in alerts] == [["R2"]] and alerts[0].status == "alert"


def test_person_in_restricted_zone_alerts_even_by_day():
    alerts = run_steps([(at(12, 0), [person("storage_yard")])])
    assert [a.rules for a in alerts] == [["R2"]]


def test_no_loiter_alert_for_short_daytime_stay():
    assert run_steps(person_stay(at(12, 0), 3)) == []


def test_daytime_loiter_alert_at_ten_minutes():
    assert summary(run_steps(person_stay(at(12, 0), 10))) == [("12:10", ["R1"])]


def test_night_loiter_alert_at_two_minutes():
    assert summary(run_steps(person_stay(at(23, 0), 5))) == [("23:02", ["R1"])]


def test_low_battery_alert_is_edge_triggered():
    eng, got = RuleEngine(default_config()), []
    for i, batt in enumerate([50, 19, 18, 17, 50, 15], start=1):
        ts = at(10, i)
        tel = Telemetry(ts, "dock_01", "main_gate", 40, batt)
        got += eng.process(tel, Frame(i, ts, "dock_01", "main_gate", "none", []), [])
    assert [a.label for a in got] == ["Low battery", "Low battery"]   # fires, re-arms, fires

def _night_stay_with_break(return_minute):
    first = [(at(23, m), [person("main_gate")]) for m in range(0, 5)]                        # 23:00-23:04
    second = [(at(23, m), [person("main_gate")]) for m in range(return_minute, return_minute + 5)]
    return summary(run_steps(first + second))


def test_night_person_returns_after_long_absence_alerts_again():
    # 6 min away > absence_gap_s (5 min): new visit, new loiter episode
    assert _night_stay_with_break(10) == [("23:02", ["R1"]), ("23:12", ["R1"])]


def test_night_person_returns_after_short_absence_alerts_once():
    # 4 min away < absence_gap_s: same visit, loiter_fired suppresses a repeat
    assert _night_stay_with_break(8) == [("23:02", ["R1"])]

def test_index_stores_alerts_and_entities(day):
    assert len(day["index"].alerts()) == 7
    assert len(day["index"].entities()) == 7