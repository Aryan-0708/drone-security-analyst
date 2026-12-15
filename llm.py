import json
import os
from datetime import datetime, timedelta

import agent
import tools

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")   # verify in the Groq console

SYSTEM = (
    "You are the analyst for a property monitored by a docked drone. Answer ONLY from tool "
    "results; never invent sightings, times or alerts. Times are HH:MM (24h). A time earlier "
    "than the first frame means after midnight. If tools return nothing, say so. "
    "Be concise and mention times."
)

def _tool(name, desc, props):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props}}}

TIME = {"start_time": {"type": "string", "description": "HH:MM, optional"},
        "end_time": {"type": "string", "description": "HH:MM, optional"}}

TOOLS = [
    _tool("find_object", "Find sightings of an object. Use simple words like 'truck', "
          "'blue truck', 'person', 'smoke', 'garage'.",
          {"text": {"type": "string"}, **TIME}),
    _tool("get_alerts", "List security/safety alerts, optionally within a time window.", TIME),
    _tool("list_objects", "List every distinct object seen, with visit counts and whether known.", {}),
    _tool("frames_between", "Frame descriptions in a time window.", TIME),
]


def _dt(r, hhmm):
    if not hhmm:
        return None
    first = datetime.fromisoformat(r["index"].db.execute("SELECT MIN(ts) FROM frames").fetchone()[0])
    h, m = map(int, hhmm.split(":"))
    t = first.replace(hour=h, minute=m, second=0, microsecond=0)
    return t + timedelta(days=1) if t < first else t


def _run_tool(r, name, a):
    s, e = _dt(r, a.get("start_time")), _dt(r, a.get("end_time"))
    win = (s, e) if s and e else (None, None)
    if name == "find_object":
        return tools.find_object(r, a.get("text", ""), *win)
    if name == "get_alerts":
        return tools.get_alerts(r, *win)
    if name == "list_objects":
        return tools.list_objects(r)
    if name == "frames_between" and s and e:
        return tools.frames_between(r, s, e)
    return {"error": "unknown tool or missing arguments"}

def _clean(result):
    """Make tool output friendlier: 'main_gate' -> 'main gate'."""
    if isinstance(result, list):
        return [{k: (v.replace("_", " ") if k == "zone" and isinstance(v, str) else v)
                 for k, v in row.items()} for row in result]
    return result


def ask(r, question, history=None):
    """Returns (answer, mode). Falls back to the rule-based router on any problem."""
    key = os.getenv("GROQ_API_KEY")
    if not key:
        return agent.answer(r, question), "rule-based (no API key)"
    try:
        from groq import Groq
        client = Groq(api_key=key)
        messages = [{"role": "system", "content": SYSTEM}]
        for q, a in (history or [])[-4:]:                    # short memory for follow-ups
            messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        messages.append({"role": "user", "content": question})

        for _ in range(4):                                   # max 4 tool rounds
            resp = client.chat.completions.create(
                model=MODEL, messages=messages, tools=TOOLS,
                tool_choice="auto", temperature=0)
            msg = resp.choices[0].message
            if not msg.tool_calls:
                return msg.content, "llm"
            messages.append({"role": "assistant", "content": msg.content, "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                result = _clean(_run_tool(r, tc.function.name, json.loads(tc.function.arguments or "{}")))
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)[:6000]})
        return agent.answer(r, question), "rule-based (tool loop limit)"
    except Exception as exc:                                 # rate limit, bad model id, network...
        return agent.answer(r, question), f"rule-based (LLM unavailable: {type(exc).__name__})"


def summary(r):
    """One-sentence summary: the LLM only rewords facts computed by the tools."""
    facts = tools.one_sentence_summary(r)
    key = os.getenv("GROQ_API_KEY")
    if not key:
        return facts
    try:
        from groq import Groq
        resp = Groq(api_key=key).chat.completions.create(
            model=MODEL, temperature=0,
            messages=[{"role": "user", "content":
                       "Rewrite as ONE fluent sentence for a property owner. Keep every time, "
                       f"place and count exactly as given; add nothing.\n\n{facts}"}])
        return resp.choices[0].message.content.strip()
    except Exception:
        return agent.answer(r, question), f"rule-based (LLM unavailable: {type(exc).__name__}: {str(exc)[:120]})"


if __name__ == "__main__":
    from run_demo import run_pipeline
    r = run_pipeline()
    for q in ["show all truck events", "What objects were in the video?",
              "Was anything suspicious after midnight?"]:
        a, mode = ask(r, q)
        print(f"\nQ: {q}\n[{mode}]\n{a}")
    print("\nSUMMARY:", summary(r))