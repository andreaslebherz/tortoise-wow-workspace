#!/usr/bin/env python3
"""
@brief Score director bake-off runs: realism, grounding, speed and GPU use per model (stdlib only).

Run: python3 -I metrics.py [runs/*.json]
"""

import glob
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EVENT_KEYS = {"Varnak": ["varnak", "mor'ladim", "morladim", " f ", " f\n", "rip", "o7"], "mankriks": ["mankrik", "wife"],
              "Onyxia": ["onyxia", "ony", "hard chores"], "Scarlet Monastery": ["sm", "cath", "heal"],
              "Krol Blade": ["krol", "need", "ninja"], "hunter pet": ["pet", "cat", "boar", "wolf", "raptor"],
              "lag spike": ["lag", "ping", "dc", "freeze"], "reached level 60": ["60", "ding", "gz", "grats", "gratz"],
              "Black Lotus": ["lotus"], "world chat is dead": ["dead", "alive", "here", "quiet"]}


def words(t):
    """
    @brief Lowercase word tokens of a line.
    """
    return re.findall(r"[a-z0-9']+", t.lower())


def score(path, market):
    """
    @brief Compute one model's row of metrics from a run file.
    """
    d = json.load(open(path, encoding="utf-8"))
    mins = [m for m in d["minutes"] if "error" not in m]
    called = [m for m in mins if m.get("asked")]
    lines = [x for m in mins for x in m.get("messages", [])]
    raw = [x["raw"] for x in lines]
    if not raw:
        return {"run": os.path.basename(path), "lines": 0}
    w = [len(words(t)) for t in raw]
    bigrams = [tuple(ws[i:i + 2]) for ws in map(words, raw) for i in range(len(ws) - 1)]
    starts = {}
    for t in raw:
        k = " ".join(words(t)[:2])
        starts[k] = starts.get(k, 0) + 1
    echo = 0
    seen = []
    for t in raw:
        ws = set(words(t))
        if ws and any(len(ws & s) / len(ws) >= 0.6 for s in seen if s):
            echo += 1
        seen.append(ws)
    trade = [t for t in raw if re.search(r"\b(wts|wtb|selling|buying)\b", t.lower())]
    invented = [t for t in trade if not any(i.lower() in t.lower() for i in market)]
    ev_minutes = [m for m in mins if m.get("events")]
    reacted = 0
    for m in ev_minutes:
        keys = [k for e in m["events"] for sub, ks in EVENT_KEYS.items() if sub in e for k in ks]
        text = " " + " ".join(x["raw"].lower() for x in m.get("messages", [])) + "\n"
        if any(k in text for k in keys):
            reacted += 1
    speakers = {}
    for x in lines:
        speakers[x["speaker"]] = speakers.get(x["speaker"], 0) + 1
    return {
        "run": os.path.basename(path)[:-5],
        "valid_json": f"{sum(m['valid_json'] for m in called)}/{len(called)}",
        "asked_vs_got": f"{sum(m['asked'] for m in called)}/{len(lines)}",
        "median_words": st.median(w), "le3": round(sum(x <= 3 for x in w) / len(w), 2),
        "question": round(sum('?' in t for t in raw) / len(raw), 2),
        "self_ref": round(sum(bool(re.search(r"\b(i'm|im|i am|my|i've|i'll)\b", t.lower())) for t in raw) / len(raw), 2),
        "distinct2": round(len(set(bigrams)) / max(len(bigrams), 1), 2),
        "top_start": round(max(starts.values()) / len(raw), 2),
        "echo": round(echo / len(raw), 2),
        "invented_trade": f"{len(invented)}/{len(trade)}",
        "event_react": f"{reacted}/{len(ev_minutes)}",
        "speakers": len(speakers), "top_speaker": round(max(speakers.values()) / len(lines), 2),
        "s_per_call": round(st.median([m["wall_s"] for m in called[1:]] or [0]), 1),
        "tok_s": round(st.median([m.get("tok_per_s", 0) for m in called[1:]] or [0]), 1),
        "gpu_mib": max(m.get("gpu_used_mib", -1) for m in called),
    }


def main():
    """
    @brief Print a metrics table for the given runs.
    """
    market = json.load(open(os.path.join(HERE, "market.json")))
    files = sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "runs", "*.json")))
    rows = [score(f, market) for f in files]
    keys = list(rows[0].keys())
    print("\t".join(keys))
    for r in rows:
        print("\t".join(str(r.get(k, "")) for k in keys))


if __name__ == "__main__":
    sys.exit(main())
