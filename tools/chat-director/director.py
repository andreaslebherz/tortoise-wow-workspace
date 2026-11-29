#!/usr/bin/env python3
"""
@brief Offline World-chat director bake-off: one LLM call per simulated minute writes the whole channel (stdlib only).

Run: python3 -I director.py --model qwen3:14b [--minutes 15] [--num-gpu N] [--tag name]
Writes runs/<tag>.json with per-minute output, timings and GPU use; metrics.py scores the runs.
"""

import argparse
import glob
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OLLAMA = "http://172.29.144.1:11434"
CULTURE = os.path.expanduser("~/tortoise-wow/server/modules/mod-azeroth-voices/data/chat_culture")

SYSTEM = """You write the next 60 seconds of the public World chat channel on a vanilla WoW private server. The players are mostly ex-Turtle WoW players (Turtle was shut down by Blizzard in May 2026). You are not a player: you are the whole channel, deciding who types what and when.

How real World chat behaves:
- Write exactly the number of messages asked for, using only speakers from AVAILABLE THIS MINUTE.
- Most messages get no reply. When someone replies it is usually 1 to 3 words (lol, kek, F, ?, true, nah, rip, gz).
- Several unrelated threads overlap. People ignore questions, talk past each other, and change topic without warning.
- The mix: LFG/LFM and WTS/WTB spam, reactions to the EVENTS, memes and in-jokes, salt and trolling, short real-life remarks, questions nobody answers.
- One thought per message, under 15 words. Never narrate what your own character is doing right now. No polite assistant phrasing, no greetings to everyone, never repeat or paraphrase an earlier line.
- Only use game facts from EVENTS or common vanilla WoW knowledge. Never invent spells, items, mechanics, NPCs or server features.
- Pick each speaker from AVAILABLE THIS MINUTE by what they would plausibly say (traders trade, newbies ask). Write words only: typing style (casing, typos, emotes) is applied later.
- Items in WTS/WTB lines come only from AUCTION HOUSE RIGHT NOW or EVENTS. A helpful player only states facts they are sure of; otherwise they joke or stay vague.
- If a real player wrote something, at most one or two regulars react, and it is fine to ignore it.

Return JSON: {"messages": [{"speaker": name, "delay_s": 0-59 ascending, "text": words, "reply_to": index into RECENT CHANNEL or null}]}"""

SCHEMA = {
    "type": "object",
    "properties": {"messages": {"type": "array", "items": {"type": "object", "properties": {
        "speaker": {"type": "string"}, "delay_s": {"type": "integer"}, "text": {"type": "string"},
        "reply_to": {"type": ["integer", "null"]}}, "required": ["speaker", "delay_s", "text", "reply_to"]}}},
    "required": ["messages"],
}


def http(path, body=None, timeout=600):
    """
    @brief Call the Ollama native API.
    """
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def gpu_used_mib():
    """
    @brief Total VRAM in use on the shared GPU, as nvidia-smi sees it from WSL.
    """
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return -1


def load_culture():
    """
    @brief Real chat lines and topic ideas from the module's chat culture files.
    """
    lines, topics = [], []
    for f in sorted(glob.glob(os.path.join(CULTURE, "*.json"))):
        j = json.load(open(f, encoding="utf-8"))
        lines += j.get("style_lines", [])
        topics += [t["premise"] for t in j.get("topics", [])] + j.get("inspirations", [])
    return lines, topics


def render_style(text, r, rng):
    """
    @brief Apply a regular's typing habits in code, so speakers stay distinct whatever the model writes.
    """
    parts = re.split(r"(\[[^\]]*\])", text.strip())
    def per_word(s, fn):
        return "".join(p if p.startswith("[") else fn(p) for p in s)
    if r["casing"] == "lower":
        parts = [p if p.startswith("[") else p.lower() for p in parts]
    elif r["casing"] == "caps":
        parts = [p if p.startswith("[") else p.upper() for p in parts]
    elif r["casing"] == "mixed":
        parts = [p if p.startswith("[") else " ".join(w.upper() if rng.random() < 0.3 else w.lower() for w in p.split(" ")) for p in parts]
    s = "".join(parts)
    if r["casing"] == "proper" and s[:1].islower():
        s = s[:1].upper() + s[1:]
    if r["typos"]:
        def typo(w):
            if len(w) > 3 and w.isalpha() and rng.random() < 0.04 * r["typos"]:
                i = rng.randrange(1, len(w) - 2)
                return w[:i] + w[i + 1] + w[i] + w[i + 2:]
            return w
        s = " ".join(w if w.startswith("[") else typo(w) for w in s.split(" "))
    p = r["punct"]
    if p == "none":
        s = s.rstrip(".").replace(", ", " ")
    elif p == "qq" and s.endswith("?"):
        s += "?"
    elif p == "!!" and rng.random() < 0.4:
        s = s.rstrip(".!") + "!!"
    elif p == "excited" and rng.random() < 0.5:
        s = s.rstrip(".") + "!"
    if r["emote"] and rng.random() < 0.25:
        s += " " + r["emote"]
    return s


def plan_minute(rng, regulars, ev):
    """
    @brief Decide in code how busy the minute is and who may speak: bursty volume and activity-weighted speakers.
    """
    roll = rng.random()
    n = rng.choice([0, 1, 1]) if roll < 0.25 else rng.randint(2, 4) if roll < 0.8 else rng.randint(5, 8)
    if ev:
        n = max(n, 1) + rng.choice([0, 1])
    names = [r["name"] for r in regulars]
    weights = [r["activity"] ** 2 for r in regulars]
    pool = []
    for e in ev:
        pool += [nm for nm in names if nm in e]
    while len(pool) < min(len(names), 2 * n + 2):
        pick = rng.choices(names, weights)[0]
        if pick not in pool:
            pool.append(pick)
    return n, pool


def main():
    """
    @brief Simulate N minutes of World chat with one model and record output, speed and GPU use.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--minutes", type=int, default=15)
    ap.add_argument("--num-gpu", type=int, default=None, help="layers on GPU; leave out for Ollama's choice")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    tag = args.tag or args.model.replace(":", "_").replace("/", "_")
    regulars = json.load(open(os.path.join(HERE, "regulars.json")))
    by_name = {r["name"].lower(): r for r in regulars}
    events = json.load(open(os.path.join(HERE, "events.json")))
    real_lines, topics = load_culture()
    market = json.load(open(os.path.join(HERE, "market.json")))
    rng = random.Random(args.seed)
    roster = "\n".join(f"- {r['name']} ({r['lvl']} {r['cls']}, activity {r['activity']}/9): {r['role']}" for r in regulars)

    history, minutes = [], []
    options = {"temperature": 0.9, "num_ctx": 8192}
    if args.num_gpu is not None:
        options["num_gpu"] = args.num_gpu
    think_ok = True
    for m in range(args.minutes):
        ev = events[m % len(events)]
        examples = rng.sample(real_lines, 8)
        ideas = rng.sample(topics, 3)
        n, pool = plan_minute(rng, regulars, ev)
        recent = "\n".join(f"{i}. [{h['t']}] {h['speaker']}: {h['text']}" for i, h in enumerate(history[-15:])) or "(nothing yet)"
        user = (f"REGULARS:\n{roster}\n\nRECENT CHANNEL (index. [time] speaker: text):\n{recent}\n\n"
                f"EVENTS THIS MINUTE:\n" + ("\n".join("- " + e for e in ev) if ev else "- none") +
                "\n\nREAL LINES FROM THIS COMMUNITY (tone reference only, never copy):\n" + "\n".join("- " + x for x in examples) +
                "\n\nTOPIC IDEAS (optional):\n" + "\n".join("- " + x for x in ideas) +
                "\n\nAUCTION HOUSE RIGHT NOW: " + ", ".join(rng.sample(market, 10)) +
                "\n\nAVAILABLE THIS MINUTE: " + ", ".join(pool) +
                f"\n\nWrite minute {m + 1} with exactly {n} message" + ("" if n == 1 else "s") + ".")
        if n == 0:
            minutes.append({"minute": m + 1, "events": ev, "asked": 0, "pool": [], "valid_json": True, "messages": [], "wall_s": 0.0})
            print(f"{tag} minute {m + 1}: silent", file=sys.stderr, flush=True)
            continue
        body = {"model": args.model, "stream": False, "format": SCHEMA, "keep_alive": "15m", "options": options,
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}
        if think_ok:
            body["think"] = "low" if args.model.startswith("gpt-oss") else False
        t0 = time.time()
        try:
            res = http("/api/chat", body)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")
            if "think" in msg and think_ok:
                think_ok = False
                body.pop("think", None)
                res = http("/api/chat", body)
            else:
                print("HTTP error", e.code, msg[:200], file=sys.stderr)
                minutes.append({"minute": m + 1, "error": msg[:300]})
                continue
        wall = time.time() - t0
        raw = res.get("message", {}).get("content", "")
        try:
            msgs = json.loads(raw).get("messages", [])
            valid = isinstance(msgs, list)
        except (json.JSONDecodeError, AttributeError):
            msgs, valid = [], False
        out = []
        for i, x in enumerate(msgs if valid else []):
            r = by_name.get(str(x.get("speaker", "")).lower())
            text = str(x.get("text", "")).strip()
            if not r or not text:
                continue
            styled = render_style(text, r, random.Random(f"{r['name']}-{m}-{i}"))
            out.append({"speaker": r["name"], "delay_s": x.get("delay_s"), "raw": text, "text": styled, "reply_to": x.get("reply_to")})
        for o in out:
            history.append({"t": f"{m + 1}:{int(o['delay_s'] or 0):02d}", "speaker": o["speaker"], "text": o["text"]})
        ps = {p["name"]: p for p in http("/api/ps").get("models", [])}.get(args.model, {})
        minutes.append({"minute": m + 1, "events": ev, "asked": n, "pool": pool, "valid_json": valid, "unknown_speakers": len(msgs) - len(out) if valid else None,
                        "messages": out, "wall_s": round(wall, 2), "load_s": round(res.get("load_duration", 0) / 1e9, 2),
                        "prompt_tokens": res.get("prompt_eval_count"), "output_tokens": res.get("eval_count"),
                        "tok_per_s": round(res.get("eval_count", 0) / max(res.get("eval_duration", 1) / 1e9, 1e-6), 1),
                        "gpu_used_mib": gpu_used_mib(), "model_size_gb": round(ps.get("size", 0) / 1e9, 2),
                        "model_vram_gb": round(ps.get("size_vram", 0) / 1e9, 2)})
        print(f"{tag} minute {m + 1}: {len(out)} msgs, {wall:.1f}s, valid={valid}", file=sys.stderr, flush=True)
    os.makedirs(os.path.join(HERE, "runs"), exist_ok=True)
    json.dump({"model": args.model, "num_gpu": args.num_gpu, "minutes": minutes},
              open(os.path.join(HERE, "runs", tag + ".json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    sys.exit(main())
