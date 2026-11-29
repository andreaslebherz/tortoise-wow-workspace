#!/usr/bin/env python3
"""
@brief Build a blind rating sheet: real community lines mixed with director lines, answer key kept separately (stdlib only).

Run: python3 -I blind.py runs/<tag>.json [--n 20]  -> blind_test.txt (to rate) + blind_key.json (answers)
"""

import argparse
import glob
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
CULTURE = os.path.expanduser("~/tortoise-wow/server/modules/mod-azeroth-voices/data/chat_culture")


def main():
    """
    @brief Write the shuffled sheet and its key.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=3)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    real = []
    for f in ("turtle_reddit.json", "classic_reddit.json"):
        real += [x for x in json.load(open(os.path.join(CULTURE, f), encoding="utf-8"))["style_lines"] if len(x) <= 120]
    bot = []
    for r in args.runs:
        tag = os.path.basename(r)[:-5]
        bot += [(tag, x["text"]) for m in json.load(open(r, encoding="utf-8"))["minutes"] for x in m.get("messages", [])]
    items = [("real", t) for t in rng.sample(real, args.n)] + rng.sample(bot, min(args.n, len(bot)))
    rng.shuffle(items)
    with open(os.path.join(HERE, "blind_test.txt"), "w", encoding="utf-8") as f:
        f.write("Mark each line H (human) or B (bot):\n\n")
        for i, (_, t) in enumerate(items, 1):
            f.write(f"{i:2d}. [ ] {t}\n")
    json.dump([{"n": i, "source": s} for i, (s, _) in enumerate(items, 1)],
              open(os.path.join(HERE, "blind_key.json"), "w"), indent=1)
    print(f"{len(items)} lines -> blind_test.txt, key -> blind_key.json")


if __name__ == "__main__":
    main()
