#!/usr/bin/env python3
"""
@brief Weekly harvester of real WoW community chatter for the Azeroth Voices bots (stdlib only).

Pulls the week's top threads from Blizzard Discourse forums (WoW: Forever by default), top Reddit
posts and comments via the Arctic Shift archive and, when a Firecrawl API key is available, extra web
search results. The local LLM rewrites the raw
material into in-game chat lines, Barrens topics and talking points, which are written to the
module's chat_culture directory as harvested.json. mangosd reads it on its next restart.

Run: python3 -I harvest.py [--config config.json] [--dry-run]
"""

import argparse
import datetime
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (X11; Linux x86_64) tortoise-chat-harvester/1.0"
FAMILIES = ["class_salt", "absurd_bait", "quest_memes", "loot_drama", "old_mmo_debate",
            "server_life", "classic_memes", "pserver_drama"]


def log(msg):
    """
    @brief Timestamped line for the cron log.
    """
    print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def http_json(url, body=None, headers=None, timeout=30):
    """
    @brief GET (or POST when body is given) a URL and decode the JSON response.
    """
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def clean_html(cooked):
    """
    @brief Flatten a Discourse post body to plain text, dropping quoted replies.
    """
    txt = re.sub(r"<aside.*?</aside>", " ", cooked, flags=re.S)
    txt = re.sub(r"<blockquote.*?</blockquote>", " ", txt, flags=re.S)
    txt = html.unescape(re.sub(r"<[^>]+>", " ", txt))
    return re.sub(r"\s+", " ", txt).strip()


def harvest_discourse(src, cfg):
    """
    @brief Collect top thread titles and short, well-liked replies from one Discourse category.
    """
    base = src["base"].rstrip("/")
    listing = http_json(f"{base}/{src['category']}/l/top.json?period={src.get('period', 'weekly')}")
    topics = listing.get("topic_list", {}).get("topics", [])[: src.get("topics", 25)]
    titles, posts = [], []
    for t in topics:
        titles.append({"text": t["title"], "likes": t.get("like_count", 0)})
        try:
            thread = http_json(f"{base}/t/{t['id']}.json")
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            log(f"  thread {t['id']} failed: {e}")
            continue
        for p in thread.get("post_stream", {}).get("posts", [])[1:]:
            text = clean_html(p.get("cooked", ""))
            likes = next((a.get("count", 0) for a in p.get("actions_summary", []) if a.get("id") == 2), 0)
            if 8 <= len(text) <= cfg["max_post_chars"] and likes >= cfg["min_post_likes"]:
                posts.append({"text": text, "likes": likes, "topic": t["title"]})
        time.sleep(cfg.get("request_delay_seconds", 0.5))
    log(f"  {src['name']}: {len(titles)} threads, {len(posts)} short liked replies")
    return titles, posts


def arctic_get(path, params, tries=5):
    """
    @brief Query the Arctic Shift Reddit archive, backing off on its frequent 422/429 throttling.
    """
    url = "https://arctic-shift.photon-reddit.com/api/" + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        try:
            data = http_json(url, timeout=90).get("data") or []
            time.sleep(2.5)
            return data
        except urllib.error.HTTPError as e:
            if e.code not in (422, 429, 500, 502, 503):
                raise
            time.sleep(15 * (attempt + 1))
    return []


def harvest_reddit(src, cfg):
    """
    @brief Collect last week's top post titles and short upvoted comments from one subreddit.
    """
    today = datetime.date.today()
    after = (today - datetime.timedelta(days=src.get("days", 7))).isoformat()
    posts = arctic_get("posts/search", {"subreddit": src["subreddit"], "after": after,
                                        "before": (today + datetime.timedelta(days=1)).isoformat(), "limit": "auto"})
    posts = [p for p in posts if p.get("num_comments", 0) >= src.get("min_comments", 5)]
    posts.sort(key=lambda p: -(p.get("score", 0) + 2 * p.get("num_comments", 0)))
    titles, lines = [], []
    for p in posts[: src.get("posts", 15)]:
        titles.append({"text": p.get("title", ""), "likes": p.get("score", 0)})
        for c in arctic_get("comments/search", {"link_id": p["id"], "limit": "auto"}):
            body = re.sub(r"\s+", " ", c.get("body") or "").strip()
            if body in ("[deleted]", "[removed]") or c.get("author") == "AutoModerator":
                continue
            if 4 <= len(body) <= cfg["max_post_chars"] and c.get("score", 0) >= src.get("min_comment_score", 3):
                lines.append({"text": body, "likes": c.get("score", 0), "topic": p.get("title", "")})
    log(f"  r/{src['subreddit']}: {len(titles)} posts, {len(lines)} short upvoted comments")
    return titles, lines


def harvest_firecrawl(cfg):
    """
    @brief Optional Firecrawl web search; returns markdown snippets, or nothing without an API key.
    """
    fc = cfg.get("firecrawl", {})
    key = os.environ.get(fc.get("api_key_env", "FIRECRAWL_API_KEY"), "").strip()
    if not key or not fc.get("queries"):
        log("  firecrawl: no API key or queries, skipped")
        return []
    snippets = []
    for query in fc["queries"]:
        try:
            res = http_json("https://api.firecrawl.dev/v2/search", {
                "query": query, "limit": fc.get("limit", 5), "tbs": fc.get("tbs", "qdr:w"),
                "scrapeOptions": {"formats": ["markdown"], "onlyMainContent": True},
            }, headers={"Authorization": f"Bearer {key}"}, timeout=90)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            log(f"  firecrawl '{query}' failed: {e}")
            continue
        for item in res.get("data", {}).get("web", []) or []:
            md = (item.get("markdown") or item.get("description") or "").strip()
            if md:
                snippets.append(md[: fc.get("max_chars_per_page", 4000)])
    log(f"  firecrawl: {len(snippets)} pages")
    return snippets


def llm_extract(cfg, material):
    """
    @brief Ask the local LLM to turn raw community material into chat lines, topics and talking points.
    """
    llm = cfg["llm"]
    system = (
        "You convert real World of Warcraft community posts into material for a bot that imitates human players "
        "in the World chat of Turtle WoW, a vanilla+ server the players love and are playing right now. They also follow "
        "WoW Classic news but never treat Turtle as gone or dead.\n"
        "Return ONLY a JSON object with keys:\n"
        '  "style_lines": up to 25 short world-chat messages (max 120 chars) in real player style: mostly '
        "lowercase, abbreviations, slang, sarcasm, salt, jokes. Rewrite forum prose into how it would be typed in chat.\n"
        '  "topics": up to 8 objects {"family", "premise", "variants"}; family is one of '
        + ", ".join(FAMILIES) + "; premise is a one-sentence funny discussion topic; variants are 3 opener chat lines.\n"
        '  "inspirations": up to 8 short talking points (max 140 chars) about what players joke or rage about right now.\n'
        "Variety: at most a third of the output may be about the forum drama itself; turn the rest into general "
        "vanilla WoW jokes it inspires (classes, loot, dungeons, leveling, ganking, gold, guilds, hardcore deaths). "
        "Be funny and specific, not just whiny; make lines sound like different people (trolls, veterans, newbies, "
        "try-hards, tired dads).\n"
        "Rules: never include real people's names, account names, streamer names or forum usernames (say 'a streamer' "
        "or 'some guy'); no identity-based slurs; profanity, insults and crude jokes are fine; no URLs; nothing "
        "about real-world politics."
    )
    body = {
        "model": llm["model"],
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": "Raw material:\n" + material}],
        "temperature": llm.get("temperature", 0.8),
        "max_tokens": llm.get("max_tokens", 3000),
        "response_format": {"type": "json_object"},
    }
    body.update(llm.get("extra_body", {}))
    res = http_json(llm["url"], body, timeout=llm.get("timeout_seconds", 300))
    content = res["choices"][0]["message"]["content"]
    match = re.search(r"\{.*\}", content, flags=re.S)
    if not match:
        raise ValueError("LLM returned no JSON object")
    return json.loads(match.group(0))


def build_batches(titles, posts, snippets, cfg):
    """
    @brief Split collected material into prompt-sized batches.
    """
    lines = [f"[thread title, {t['likes']} likes] {t['text']}" for t in sorted(titles, key=lambda t: -t["likes"])]
    lines += [f"[reply, {p['likes']} upvotes, thread: {p['topic']}] {p['text']}"
              for p in sorted(posts, key=lambda p: -p["likes"])[: cfg["max_posts"]]]
    lines += [f"[web page excerpt] {s}" for s in snippets]
    # Filtering only the output lets the LLM paraphrase names past the blocklist; never show them at all.
    lines = [line for line in lines if not any(re.search(pat, line.lower()) for pat in cfg["blocklist_patterns"])]
    batches, cur, size = [], [], 0
    for line in lines:
        if cur and size + len(line) > cfg["batch_chars"]:
            batches.append("\n".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        batches.append("\n".join(cur))
    return batches[: cfg["max_batches"]]


def acceptable(text, cfg, max_len):
    """
    @brief Reject empty, overlong, linked, @-mentioned or blocklisted text.
    """
    if not isinstance(text, str):
        return False
    t = text.strip()
    if not t or len(t) > max_len or "http" in t.lower() or "@" in t:
        return False
    low = t.lower()
    return not any(re.search(pat, low) for pat in cfg["blocklist_patterns"])


def load_state(path):
    """
    @brief Load dated harvest history used for ageing and deduplication.
    """
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"style_lines": [], "topics": [], "inspirations": []}


def merge(state, extracted, cfg, today):
    """
    @brief Add new items with today's date, drop expired ones, dedupe and cap each pool.
    """
    cutoff = (datetime.date.fromisoformat(today) - datetime.timedelta(days=cfg["max_age_days"])).isoformat()
    for key in ("style_lines", "topics", "inspirations"):
        state[key] = [e for e in state.get(key, []) if e["date"] >= cutoff]
    seen = {key: {json.dumps(e["value"], sort_keys=True).lower() for e in state[key]} for key in state}
    added = {"style_lines": 0, "topics": 0, "inspirations": 0}

    def add(key, value):
        fp = json.dumps(value, sort_keys=True).lower()
        if fp not in seen[key]:
            seen[key].add(fp)
            state[key].append({"date": today, "value": value})
            added[key] += 1

    for batch in extracted:
        for line in batch.get("style_lines", []) or []:
            if acceptable(line, cfg, 140):
                add("style_lines", line.strip())
        for idea in batch.get("inspirations", []) or []:
            if acceptable(idea, cfg, 160):
                add("inspirations", idea.strip())
        for topic in batch.get("topics", []) or []:
            if not isinstance(topic, dict) or topic.get("family") not in FAMILIES:
                continue
            premise = topic.get("premise", "")
            variants = [v.strip() for v in topic.get("variants", []) or [] if acceptable(v, cfg, 180)]
            if acceptable(premise, cfg, 240) and variants:
                add("topics", {"family": topic["family"], "premise": premise.strip(), "variants": variants[:3]})

    caps = {"style_lines": cfg["max_style_lines"], "topics": cfg["max_topics"], "inspirations": cfg["max_inspirations"]}
    for key, cap in caps.items():
        state[key] = sorted(state[key], key=lambda e: e["date"])[-cap:]
    return added


def write_json_atomic(path, data):
    """
    @brief Write JSON via a temp file so mangosd never reads a half-written file.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def main():
    """
    @brief Harvest, extract, merge and publish one weekly run.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--dry-run", action="store_true", help="print extracted material, write nothing")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)
    output = os.path.expanduser(cfg["output"])
    state_path = os.path.expanduser(cfg.get("state", os.path.join(HERE, "state.json")))
    today = datetime.date.today().isoformat()

    log("harvest start")
    titles, posts = [], []
    for src in cfg.get("discourse", []):
        try:
            t, p = harvest_discourse(src, cfg)
            titles += t
            posts += p
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
            log(f"  {src.get('name')} failed: {e}")
    for src in cfg.get("reddit", []):
        try:
            t, p = harvest_reddit(src, cfg)
            titles += t
            posts += p
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
            log(f"  r/{src.get('subreddit')} failed: {e}")
    snippets = harvest_firecrawl(cfg)

    batches = build_batches(titles, posts, snippets, cfg)
    if not batches:
        log("nothing collected; keeping previous harvested.json")
        return 1
    extracted = []
    for i, batch in enumerate(batches, 1):
        try:
            extracted.append(llm_extract(cfg, batch))
            log(f"  llm batch {i}/{len(batches)} ok")
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
            log(f"  llm batch {i}/{len(batches)} failed: {e}")
    if not extracted:
        log("LLM unreachable or unusable; keeping previous harvested.json")
        return 1
    if args.dry_run:
        print(json.dumps(extracted, indent=2, ensure_ascii=False))
        return 0

    state = load_state(state_path)
    added = merge(state, extracted, cfg, today)
    topics = []
    for e in state["topics"]:
        v = e["value"]
        digest = hashlib.sha1(v["premise"].lower().encode()).hexdigest()[:10]
        topics.append({"id": f"harvest_{v['family']}_{digest}", "family": v["family"],
                       "premise": v["premise"], "variants": v["variants"]})
    write_json_atomic(output, {
        "version": 1,
        "source": "tools/chat-harvester weekly run; " + ", ".join(
                      [s["name"] for s in cfg.get("discourse", [])] + ["r/" + s["subreddit"] for s in cfg.get("reddit", [])])
                  + (", firecrawl" if snippets else ""),
        "generated_at": today,
        "topics": topics,
        "style_lines": [e["value"] for e in state["style_lines"]],
        "inspirations": [e["value"] for e in state["inspirations"]],
    })
    write_json_atomic(state_path, state)
    log(f"done: +{added['style_lines']} lines, +{added['topics']} topics, +{added['inspirations']} inspirations "
        f"(totals {len(state['style_lines'])}/{len(topics)}/{len(state['inspirations'])}) -> {output}")
    log("restart mangosd to load the new material")
    return 0


if __name__ == "__main__":
    sys.exit(main())
