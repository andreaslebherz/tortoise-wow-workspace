#!/usr/bin/env python3
"""Live monitor for the party finder test session.

Tails the newest server log and chat.log, prints every party-finder event as it
happens, and keeps a PASS/WAIT table for the live test cases. Run it before you
log in; Ctrl-C prints the final table (also written to report.txt next to this file).

    python3 tools/party-finder-test/monitor.py [--since HH:MM:SS]
"""
import argparse
import glob
import os
import re
import signal
import sys
import time
from datetime import datetime

LOGS = os.path.expanduser("~/tortoise-wow/server/logs")
HERE = os.path.dirname(os.path.abspath(__file__))

PF = re.compile(r"^(\S+ \S+) TortoiseBots: party finder: (.*)$")
DIRECTOR = re.compile(r"^(\S+ \S+) \[AzerothVoices\]\[DIRECTOR\] (\w+): (.*)$")
PARTY = re.compile(r"^(\S+ \S+) \[AzerothVoices\]\[PARTY\] (.*)$")
CHAT_WHISPER = re.compile(r"^(\S+ \S+) \[Whisp\] (\w+):\d+:\d+ -> (\w+):\d+ : (.*)$")
CHAT_CHAN = re.compile(r"^(\S+ \S+) \[Chan:(\w+)\] (\w+):\d+:\d+ : (.*)$")
GROUPISH = re.compile(r"\b(lf\d*m|lfg|lf (tank|heal|healer|heals|dps|more|group))\b", re.I)

CASES = [
    ("T1", "whisper LFM poster -> invite sent within 5 s"),
    ("T2", "joined -> fill bots added"),
    ("T2b", "bots travel and wait at the entrance"),
    ("T2c", "held bots follow again when you arrive"),
    ("T3", "duo: 'inv me' answer, leader joins your party"),
    ("T4", "refusal (band/full/no room)"),
    ("T5", "natural sentence treated as join"),
    ("T6", "LFG poster answers 'sure inv' and joins"),
    ("T7", "your World LFM/LFG -> bots answer"),
    ("T7b", "raid post gets more answers than a small one"),
    ("T8", "bot invited by hand comes to you"),
]


class State:
    def __init__(self):
        self.status = {c: "WAIT" for c, _ in CASES}
        self.note = {c: "" for c, _ in CASES}
        self.adverts = {}          # bot -> kind
        self.player_whispers = []  # (time, player, bot, text)
        self.answer_counts = []    # (missing, answers)
        self.events = []

    def ok(self, case, note):
        if self.status[case] != "PASS":
            self.status[case] = "PASS"
            self.note[case] = note
            print(f"    >>> {case} PASS: {note}")

    def table(self):
        lines = ["", "=== party finder live test ==="]
        for c, desc in CASES:
            lines.append(f"{c:4} {self.status[c]:4}  {desc}" + (f"  [{self.note[c]}]" if self.note[c] else ""))
        return "\n".join(lines)


def ts(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def newest_server_log():
    files = sorted(glob.glob(os.path.join(LOGS, "server_*.log")))
    return files[-1] if files else None


class Tail:
    def __init__(self, path, from_end):
        self.path = path
        self.fh = open(path, "r", errors="replace") if path and os.path.exists(path) else None
        if self.fh and from_end:
            self.fh.seek(0, os.SEEK_END)

    def lines(self):
        if not self.fh:
            return []
        out = []
        while True:
            line = self.fh.readline()
            if not line:
                break
            out.append(line.rstrip("\n"))
        return out


def on_pf(st, t, text):
    print(f"[PF]  {t} {text}")
    m = re.match(r"advert (lfm|lfg) (\w+) ", text)
    if m:
        st.adverts[m.group(2)] = m.group(1)
        return
    m = re.match(r"invited (\w+) to (\w+)'s group", text)
    if m:
        bot = m.group(2)
        for (wt, player, wbot, wtext) in reversed(st.player_whispers):
            if wbot == bot and ts(t) and ts(wt) and (ts(t) - ts(wt)).total_seconds() <= 5:
                st.ok("T1", f"{player} -> {bot} '{wtext}' invited after {(ts(t) - ts(wt)).total_seconds():.0f}s")
                if len(wtext.split()) >= 3:
                    st.ok("T5", f"'{wtext}'")
                break
        return
    m = re.match(r"whisper (\w+) -> (\w+): (.*)$", text)
    if m:
        bot, player, said = m.groups()
        low = said.lower()
        if "inv me" in low and st.adverts.get(bot) == "lfm":
            st.ok("T3", f"{bot}: '{said}'")
        if st.adverts.get(bot) == "lfg" and ("inv" in low or "sure" in low):
            st.note["T6"] = f"{bot}: '{said}' (waiting for join)"
        if any(k in low for k in ("sorry", "too low", "only", "full", "too many")):
            st.ok("T4", f"{bot}: '{said}'")
        return
    m = re.match(r"joined: (\w+) and (\w+)", text)
    if m:
        if st.adverts.get(m.group(2)) == "lfg":
            st.ok("T6", f"{m.group(2)} joined {m.group(1)}")
        if "T3" in st.status and "inv me" in st.note.get("T3", ""):
            st.note["T3"] += f"; {m.group(2)} joined"
        return
    if text.startswith("filled "):
        st.ok("T2", text)
        return
    if " waits at the " in text:
        st.ok("T2b", text)
        return
    if " follows " in text and text.endswith(" again"):
        st.ok("T2c", text)
        return
    m = re.match(r"player post by (\w+) \((lfm|lfg)\) .* missing (\d+): (\d+)/(\d+) bots", text)
    if m:
        missing, answers = int(m.group(3)), int(m.group(4))
        st.answer_counts.append((missing, answers))
        if answers > 0:
            st.ok("T7", f"missing {missing}: {answers} bots")
        small = [a for (mi, a) in st.answer_counts if mi <= 4]
        big = [a for (mi, a) in st.answer_counts if mi >= 10]
        if small and big and max(big) > max(small):
            st.ok("T7b", f"raid {max(big)} vs small {max(small)}")
        return
    if text.startswith("invited by hand:"):
        st.ok("T8", text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="replay the logs from this time (HH:MM:SS today) instead of only new lines")
    args = ap.parse_args()
    st = State()
    server = Tail(newest_server_log(), from_end=not args.since)
    chat = Tail(os.path.join(LOGS, "chat.log"), from_end=not args.since)
    since = None
    if args.since:
        since = datetime.combine(datetime.now().date(), datetime.strptime(args.since, "%H:%M:%S").time())

    def finish(*_):
        report = st.table()
        print(report)
        with open(os.path.join(HERE, "report.txt"), "w") as fh:
            fh.write(report + "\n")
        sys.exit(0)

    signal.signal(signal.SIGINT, finish)
    signal.signal(signal.SIGTERM, finish)
    print(f"watching {server.path} and chat.log (Ctrl-C for the table)")
    last_table = time.time()
    while True:
        latest = newest_server_log()
        if latest and latest != server.path:
            server = Tail(latest, from_end=False)
            print(f"(server restarted, now {latest})")
        for line in chat.lines():
            m = CHAT_WHISPER.match(line)
            if m and (not since or (ts(m.group(1)) and ts(m.group(1)) >= since)):
                t, player, bot, text = m.groups()
                st.player_whispers.append((t, player, bot, text))
                print(f"[YOU] {t} {player} -> {bot}: {text}")
            m = CHAT_CHAN.match(line)
            if m and GROUPISH.search(m.group(4)) and (not since or (ts(m.group(1)) and ts(m.group(1)) >= since)):
                print(f"[YOU] {m.group(1)} [{m.group(2)}] {m.group(3)}: {m.group(4)}")
        for line in server.lines():
            m = PF.match(line)
            if m:
                if since and ts(m.group(1)) and ts(m.group(1)) < since:
                    continue
                on_pf(st, m.group(1), m.group(2))
                continue
            m = PARTY.match(line)
            if m:
                print(f"[AV]  {m.group(1)} {m.group(2)}")
                continue
            m = DIRECTOR.match(line)
            if m and GROUPISH.search(m.group(3)):
                if since and ts(m.group(1)) and ts(m.group(1)) < since:
                    continue
                print(f"[LFM] {m.group(1)} {m.group(2)}: {m.group(3)}")
        if time.time() - last_table > 120:
            print(st.table())
            last_table = time.time()
        time.sleep(2)


if __name__ == "__main__":
    main()
