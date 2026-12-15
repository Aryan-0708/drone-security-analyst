import re
from datetime import datetime, timedelta
import tools

STOP = {"in", "at", "the", "a", "an", "of", "all", "show", "me", "events", "event", "what",
        "was", "were", "video", "and", "to", "is", "there", "any", "how", "many", "times",
        "did", "do", "enter", "entered", "between", "from", "list", "who", "which", "are"}
ALIASES = {"people": "person", "persons": "person", "cars": "car", "trucks": "truck",
           "vans": "van", "vehicles": "vehicle"}

EXAMPLES = ("Try: 'show all truck events', 'what objects were in the video?', "
            "'how many times did the blue truck enter?', 'alerts between 00:00 and 03:00', "
            "'what happened at 14:10?', or 'summarize the video'.")


def _vocab(idx):
    words = set()
    for row in idx._rows("SELECT DISTINCT search_text FROM detections"):
        words.update(row["search_text"].split())
    return words


def _terms(q, vocab):
    out = []
    for w in re.findall(r"[a-z0-9]+", q):
        w = ALIASES.get(w, w)
        if w in vocab and w not in STOP and w not in out:
            out.append(w)
    return out


def _window(q, r):
    first = datetime.fromisoformat(r["index"].db.execute("SELECT MIN(ts) FROM frames").fetchone()[0])
    times = []
    for h, m in re.findall(r"\b(\d{1,2}):(\d{2})\b", q):
        t = first.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
        times.append(t + timedelta(days=1) if t < first else t)   # after-midnight = next day
    if len(times) >= 2:
        return min(times), max(times)
    if len(times) == 1:
        return times[0] - timedelta(minutes=2), times[0] + timedelta(minutes=2)
    return None


def _sighting(row):
    return f"{row['ts'][11:16]}  {row['label']} at {row['zone'].replace('_', ' ')}"


def answer(r, question):
    q = question.lower()
    win = _window(q, r)
    terms = _terms(q, _vocab(r["index"]))

    if re.search(r"summar|overview|what happened|tl;?dr", q) and not terms and not win:
        return tools.one_sentence_summary(r)

    if re.search(r"alert|suspicious|unauthori[sz]ed|incident|threat|danger|security|warning|loiter", q):
        rows = tools.get_alerts(r, *(win or (None, None)))
        if not rows:
            return "No alerts in that period."
        return "\n".join(f"{a['ts'][11:16]}  [{a['status']}/{a['severity']}] {a['message']}" for a in rows)

    if not terms and re.search(r"objects|entities|inventory|what was in|who was|list", q):
        rows = tools.list_objects(r)
        return "\n".join(
            f"{o['label']} ({o['type']}): {o['visits']} visit(s), {o['first']}-{o['last']}, "
            f"{'known' if o['known'] else 'not on allowlist'}" for o in rows)

    if terms and re.search(r"how many|times|visits?|enter", q):
        rows = tools.object_visits(r, " ".join(terms))
        if not rows:
            return f"Nothing matching '{' '.join(terms)}' was seen."
        return "\n".join(f"{o['label']}: {o['visits']} visit(s), first {o['first']}, last {o['last']}"
                         for o in rows)

    if terms:
        rows = tools.find_object(r, " ".join(terms), *(win or (None, None)))
        if not rows:
            return f"No sightings of '{' '.join(terms)}' in that period."
        return "\n".join(_sighting(x) for x in rows)

    if win:
        rows = tools.frames_between(r, *win)
        return "\n".join(f"{x['ts'][11:16]}  {x['description']}" for x in rows) or "No frames in that period."

    return "I couldn't map that to a query. " + EXAMPLES


if __name__ == "__main__":
    from run_demo import run_pipeline
    r = run_pipeline()
    for q in ["show all truck events", "what objects were in the video?",
              "how many times did the blue truck enter?", "alerts between 00:00 and 03:00",
              "what happened at 14:10?", "summarize the video", "tell me a joke"]:
        print(f"\nQ: {q}\n{answer(r, q)}")