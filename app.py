import os
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Aegis · Drone Security Analyst", page_icon="🛰️", layout="wide")

# On Streamlit Cloud, secrets live in st.secrets. Copy them into env vars BEFORE importing llm.
try:
    for _k in ("GROQ_API_KEY", "GROQ_MODEL"):
        if _k in st.secrets:
            os.environ[_k] = str(st.secrets[_k])
except Exception:
    pass  # no secrets file locally; llm.py reads .env instead

import llm  # noqa: E402
import tools  # noqa: E402
from run_demo import run_pipeline  # noqa: E402


@st.cache_resource
def get_run():
    return run_pipeline()          # the whole pipeline runs once and is shared


@st.cache_data
def get_summary():
    return llm.summary(get_run())  # one LLM call, then cached


r = get_run()
idx, cfg = r["index"], r["cfg"]
START, END = idx.db.execute("SELECT MIN(ts), MAX(ts) FROM frames").fetchone()


def when(ts):
    """'2026-12-15 00:03:00' -> '00:03 (+1d)' so night events are clearly on day 2."""
    return ts[11:16] + (" (+1d)" if ts[:10] != START[:10] else "")


def zone_name(z):
    return z.replace("_", " ")


# ---------------- sidebar: property settings ----------------
with st.sidebar:
    st.header("Property settings")
    st.markdown(f"**After hours:** {cfg.after_hours_start:%H:%M} – {cfg.after_hours_end:%H:%M}")
    st.markdown(f"**Loitering:** {cfg.default_loiter_s['day'] // 60} min by day, "
                f"{cfg.default_loiter_s['night'] // 60} min at night")
    st.markdown("**Restricted zones:** " + ", ".join(zone_name(z.name) for z in cfg.zones.values() if z.restricted))
    st.markdown("**Known entities:** " + ", ".join(cfg.allowlist))
    st.markdown(f"**Repeat-alert cooldown:** {cfg.cooldown_s // 60} min")
    st.markdown(f"**Drone limits:** battery ≥ {cfg.battery_low_pct:.0f}%, "
                f"altitude {cfg.altitude_range_m[0]:.0f}–{cfg.altitude_range_m[1]:.0f} m")
    with st.expander("Alert rules"):
        st.table(pd.DataFrame([
            ("R1", "Loitering", "Person stays in a zone past the day/night limit", "alert"),
            ("R2", "Restricted entry", "Person/vehicle enters a restricted zone they aren't allowed in", "alert"),
            ("R3", "Unknown vehicle", "Vehicle not on the allowlist appears after hours", "needs review"),
            ("R4", "Safety event", "Smoke / fire / fall / collision (possible if low confidence)", "alert"),
            ("R5", "Drone safety", "Low battery, altitude out of range, geofence breach", "alert"),
        ], columns=["Rule", "Name", "Fires when", "Output"]).set_index("Rule"))
    key_on = bool(os.getenv("GROQ_API_KEY"))
    st.markdown("**Answers:** " + (f"AI ({os.getenv('GROQ_MODEL', 'default model')}) with rule-based fallback"
                                   if key_on else "rule-based (no API key set)"))

# ---------------- header ----------------
st.title("🛰️ Aegis — Drone Security Analyst")
st.caption(f"Simulated dock drone · monitoring {START[11:16]} → {END[11:16]} (next day)")
st.info(get_summary() or "No summary available.", icon="📝")

alerts = idx.alerts()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Frames indexed", idx.db.execute("SELECT COUNT(*) FROM frames").fetchone()[0])
c2.metric("Objects tracked", len(idx.entities()))
c3.metric("Alerts raised", len(alerts))
c4.metric("Critical", sum(a["severity"] == "critical" for a in alerts))

tab_alerts, tab_chat, tab_time, tab_search, tab_obj, tab_tel = st.tabs(
    ["🚨 Alerts", "💬 Ask the agent", "🕒 Timeline & logs", "🔎 Search frames", "🧾 Objects", "📡 Telemetry"])

# ---------------- alerts ----------------
with tab_alerts:
    sevs = st.multiselect("Severity", ["critical", "high", "medium", "low"],
                          default=["critical", "high", "medium", "low"])
    STATUS = {"alert": "alert", "needs_review": "needs human review", "escalated": "escalated to a later alert"}
    shown = [a for a in alerts if a["severity"] in sevs]
    if not shown:
        st.write("No alerts match the filter.")
    for a in shown:
        box = {"critical": st.error, "high": st.warning}.get(a["severity"], st.info)
        icon = {"critical": "🚨", "high": "⚠️"}.get(a["severity"], "🔎")
        box(f"**{when(a['ts'])} · {a['label']}**  \n{a['message']}  \n"
            f"`{a['rules']}` · {a['severity']} · {STATUS.get(a['status'], a['status'])} · "
            f"confidence {a['confidence']:.0%}", icon=icon)

# ---------------- chat ----------------
EXAMPLES = ["Show all truck events", "What objects were in the video?",
            "Was anything suspicious after midnight?", "How many times did the blue truck enter?"]


def render(ans, mode):
    st.markdown(ans.replace("\n", "  \n") if mode.startswith("rule-based") else ans)
    st.caption(f"answered by: {mode}")


with tab_chat:
    st.caption("Answers are built from the indexed data using tools; the AI only chooses the tool and words the reply.")
    if "msgs" not in st.session_state:
        st.session_state.msgs = []
    clicked = None
    for col, ex in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        if col.button(ex, key=f"ex_{ex}"):
            clicked = ex
    for m in st.session_state.msgs:
        with st.chat_message(m["role"]):
            if m["role"] == "assistant":
                render(m["content"], m["mode"])
            else:
                st.markdown(m["content"])
    q = st.chat_input("Ask about the video…") or clicked
    if q:
        with st.chat_message("user"):
            st.markdown(q)
        msgs = st.session_state.msgs
        history = [(u["content"], a["content"]) for u, a in zip(msgs[0::2], msgs[1::2])]
        with st.chat_message("assistant"):
            with st.spinner("Checking the index…"):
                ans, mode = llm.ask(r, q, history)
            ans = ans or "No answer returned."
            render(ans, mode)
        msgs.append({"role": "user", "content": q})
        msgs.append({"role": "assistant", "content": ans, "mode": mode})

# ---------------- timeline & logs ----------------
with tab_time:
    det = pd.DataFrame(idx._rows("SELECT ts, zone, label FROM detections"))
    det["ts"] = pd.to_datetime(det["ts"])
    zones = list(cfg.zones.keys())
    base = alt.Chart(det).mark_circle(size=140).encode(
        x=alt.X("ts:T", title="Time"), y=alt.Y("zone:N", sort=zones, title="Zone"),
        color=alt.Color("label:N", title="Object"), tooltip=["ts:T", "zone", "label"])
    adf = pd.DataFrame([{"ts": a["ts"], "zone": a["zone"], "alert": a["label"]} for a in alerts])
    adf["ts"] = pd.to_datetime(adf["ts"])
    marks = alt.Chart(adf).mark_point(shape="diamond", size=320, color="red", filled=True, opacity=0.8).encode(
        x="ts:T", y=alt.Y("zone:N", sort=zones), tooltip=["ts:T", "zone", "alert"])
    st.altair_chart((base + marks).properties(height=320))
    st.caption("Circles are sightings; red diamonds are alerts.")
    st.subheader("Event log")
    st.dataframe(pd.DataFrame({"Log": [line for _, line in r["logs"]]}), hide_index=True)

# ---------------- search ----------------
with tab_search:
    frames = idx._rows("SELECT * FROM frames ORDER BY ts")
    opts = [f["ts"] for f in frames]
    c_a, c_b = st.columns([1, 2])
    text = c_a.text_input("Object, colour or place", value="truck", placeholder="blue truck, person, smoke, garage")
    lo, hi = c_b.select_slider("Time window", options=opts, value=(opts[0], opts[-1]), format_func=when)
    rows = idx.find_object(text, datetime.fromisoformat(lo), datetime.fromisoformat(hi)) if text.strip() else []
    st.caption(f"{len(rows)} matching sighting(s)")
    if rows:
        df = pd.DataFrame(rows)
        df["time"] = df["ts"].map(when)
        df["zone"] = df["zone"].map(zone_name)
        st.dataframe(df[["time", "label", "zone", "track_id", "frame_id", "confidence"]], hide_index=True)

    st.subheader("Frame viewer")
    labels = [f"#{f['frame_id']} · {when(f['ts'])}" for f in frames]
    pick = st.select_slider("Scrub through the video", options=labels)
    fr = frames[labels.index(pick)]
    tel = idx._rows("SELECT * FROM telemetry WHERE ts = ?", (fr["ts"],))[0]
    st.write(f"**{fr['description']}**")
    m1, m2, m3 = st.columns(3)
    m1.metric("Drone zone", zone_name(tel["zone"]))
    m2.metric("Battery", f"{tel['battery_pct']:.0f}%")
    m3.metric("Altitude", f"{tel['altitude_m']:.0f} m")
    dets = idx._rows("SELECT label, type, zone, confidence, event_tag FROM detections WHERE frame_id = ?",
                     (fr["frame_id"],))
    if dets:
        st.dataframe(pd.DataFrame(dets), hide_index=True)

# ---------------- objects ----------------
with tab_obj:
    objs = pd.DataFrame(tools.list_objects(r))
    objs["known"] = objs["known"].map({True: "Yes", False: "No"})
    objs.columns = ["Object", "Type", "Visits", "First seen", "Last seen", "On allowlist"]
    st.dataframe(objs, hide_index=True)
    st.caption("A new visit starts when an object returns after being unseen for 5+ minutes.")

# ---------------- telemetry ----------------
with tab_tel:
    tel_df = pd.DataFrame(idx.telemetry())
    tel_df["ts"] = pd.to_datetime(tel_df["ts"])
    st.subheader("Battery (%)")
    st.line_chart(tel_df, x="ts", y="battery_pct")
    st.subheader("Altitude (m)")
    st.line_chart(tel_df, x="ts", y="altitude_m")