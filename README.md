# Aegis: Drone Security Analyst Agent

A prototype agent that watches a property through a docked drone. It takes in telemetry and video frames as they arrive, remembers what it has seen, raises alerts when something needs attention, and answers questions about the day.

Built for the FlytBase Agentic AI Engineer assignment.

**Live demo:** https://aegis-drone-security.streamlit.app/

## What it does

- **Understands each frame.** Every frame carries detections (vehicles, people, hazards) with a persistent track ID, a zone, and a confidence.
- **Remembers across the whole day.** An entity memory tracks first seen, last seen, current zone, dwell time and visit count per object. This is how it knows the blue F150 came twice.
- **Raises alerts from explicit, configurable rules** (see below), with severity and a human-review path for uncertain events.
- **Indexes everything frame by frame** in SQLite, queryable by time or by object ("show all truck events").
- **Answers follow-up questions** ("What objects were in the video?", "Was anything suspicious after midnight?") and gives a one-sentence summary of the day.
- **Dashboard** (Streamlit) with alerts, a chat box, timeline, frame search and scrubber, objects table, and telemetry charts.

## How it works

```
simulator (frames + telemetry)
        |
        v
entity memory  ->  events (new_visit / zone_enter / present)
        |
        v
rules engine   ->  alerts (merged, de-duplicated, escalated)
        |
        v
SQLite index  <-  every frame, detection, alert, entity
        |
        v
tools  ->  rule-based agent  /  LLM agent (optional)  ->  dashboard
```

The rules never read raw frames. They read events produced by the memory, so a real detector and tracker (for example YOLO with ByteTrack) could replace the simulator without changing anything downstream.

## Alert rules

| Rule | Name | Fires when | Output |
|---|---|---|---|
| R1 | Loitering | A person stays in a zone past the day or night threshold | alert |
| R2 | Restricted-zone entry | A person or vehicle enters a restricted zone it is not allowed in, at any time | alert |
| R3 | Unknown vehicle after hours | A vehicle not on the allowlist appears between 22:00 and 06:00 | needs review ("Suspicious - Verification Required") |
| R4 | Safety event | A frame carries a smoke, fire, fall or collision tag | alert ("possible" below the confidence threshold, upgraded once when confirmed) |
| R5 | Drone safety | Low battery, altitude out of range, or geofence breach | alert |

Design choices worth knowing:

- **Alerts fire on transitions, not presence.** One alert when something enters a zone, not one per frame while it stays. Cooldowns and per-stay keys prevent repeats.
- **Overlapping rules merge.** An unknown vehicle entering a restricted zone at night triggers R2 and R3, which become one critical alert that also escalates the earlier review.
- **Unknown is not unauthorized.** An unrecognised vehicle gets a review flag, not an alert, until a rule is actually broken.
- **Telemetry alerts are edge-triggered.** They fire when a condition turns on and re-arm when it turns off.

## Default settings (all in `config.py`)

| Setting | Default |
|---|---|
| After hours | 22:00 to 06:00 (handles the midnight wrap) |
| Loitering threshold (main gate) | 10 min by day, 2 min at night |
| Restricted zones | garage (F150 allowed), storage yard |
| Repeat-alert cooldown | 5 min |
| Absence gap that starts a new visit | 5 min |
| Low battery | below 20% |
| Altitude range | 5 to 120 m |
| Hazard confirmation confidence | 0.8 |

These are starting values, not security standards. They are meant to be tuned per property.

## The simulated day

The scenario in `simulator.py` has 26 frames from 11:00 to 02:10 the next day. The expected alerts are:

| Time | Rule | What |
|---|---|---|
| 14:10 | R4 | Possible smoke at the garage (confidence 0.6) |
| 14:11 | R4 | Smoke detected (confidence 0.9, critical) |
| 19:00 | R5 | Drone altitude 135 m, above the 120 m limit |
| 00:03 | R1 | Person loitering at the main gate (first seen 00:01, night threshold 2 min) |
| 01:58 | R3 | Unknown vehicle after hours, flagged for review (later escalated) |
| 02:00 | R2 + R3 | Same vehicle enters the restricted storage yard, critical |
| 02:10 | R5 | Battery at 18% |

Cases that should stay silent: the owner's F150 entering the garage, a delivery van by day, a visitor at the gate for 3 minutes by day, and the owner's sedan.

## Run it locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt pytest

python run_demo.py        # logs, alerts and sample queries in the terminal
python agent.py           # sample questions answered by the rule-based agent
pytest -v                 # 36 tests
streamlit run app.py      # the dashboard
```

### Optional: AI-written answers

The app works with no API key, using a deterministic rule-based router. To let an LLM choose the tools and word the answers, create a `.env` file (never commit it):

```
GROQ_API_KEY=your_key
GROQ_MODEL=openai/gpt-oss-20b
```

On Streamlit Cloud, put the same two values in the app's Secrets. If the key is missing, rate-limited, or the model errors, the agent falls back to the rule-based router, and the dashboard labels which one answered.

The model never computes facts. Every time, count and alert comes from a tool reading the SQLite index. The model only picks which tool to call and phrases the result.

## Files

| File | Role |
|---|---|
| `model.py` | Data shapes: Detection, Frame, Telemetry, Entity, Alert |
| `config.py` | Property settings, zones, thresholds, after-hours logic |
| `simulator.py` | The scripted day of text frames and telemetry |
| `memory.py` | Entity memory: visits, dwell, zone changes, events |
| `rules.py` | Rules R1 to R5, merging, cooldowns, escalation |
| `index.py` | SQLite frame index, queryable by time or object |
| `run_demo.py` | Runs the pipeline end to end |
| `tools.py` | Query functions the agents call (find, alerts, objects, summary) |
| `agent.py` | Rule-based question router (no API key needed) |
| `llm.py` | Tool-calling LLM layer with automatic fallback |
| `app.py` | Streamlit dashboard |
| `test_agent.py` | 36 tests (see below) |

## Tests

`pytest -v` runs 36 tests covering:

- the scripted day end to end (the exact alert set, times, rules and statuses)
- entities that must stay silent (allowed, daytime, under threshold, known)
- the after-hours window at its boundaries, including the midnight wrap
- loitering thresholds by day and night, and a person who leaves and returns
- one alert per stay in a restricted zone, not one per frame
- edge-triggered battery alerts that re-arm
- the index queries: all truck events, "blue truck", time windows, and that alerts and entities are actually stored

## Known limitations

- **Input is simulated.** Frames are text descriptions with track IDs supplied by the simulator. A real tracker would produce IDs, and would likely drop a track when someone is out of sight for more than a few seconds, so returning people would need re-identification.
- **Loitering alerts fire after the threshold, not on arrival.** A person first seen at 00:01 alerts at 00:03, because it takes 2 minutes of dwell to know they are loitering.
- **No rule for a lone person after hours** (planned as R6), so a person alone at the gate is not flagged until the loitering threshold passes.
- **Search is a simple SQLite `LIKE`** with a small synonym map, so "truck" matches an F150 only because of that map.
- **The index is written after the run, not live.** A streaming version would update alert rows as they escalate.
- **The rule-based router is keyword matching.** Rephrased questions can miss, which is the reason for the LLM layer. Alert questions filter by time only.

## Scaling and next steps

- Real video: YOLO with ByteTrack on sampled frames (about 1 fps), with a vision-language model captioning only keyframes or changes to control cost.
- Message queue (for example Redis Streams or Kafka) between ingestion and analysis, so slow model calls never block telemetry.
- Per-site, per-day partitioned storage, with SQLite replaced by Postgres and full-text or vector search (FTS5, then embeddings) for semantic queries.
- Rolling summaries per hour and per day to keep the agent's context bounded on long videos.
- Hysteresis on the battery and altitude alerts, and an escalating severity for repeat loitering episodes.