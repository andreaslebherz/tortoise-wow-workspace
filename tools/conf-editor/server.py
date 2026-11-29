#!/usr/bin/env python3
"""
@brief Local web editor for the Tortoise WoW server configs (stdlib only).

Run: python3 server.py [--port 8765]  then open http://localhost:8765
"""

import argparse
import datetime
import json
import os
import re
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import catalog  # noqa: E402
import curated  # noqa: E402
from confmodel import NUMBER_RE, ConfFile, parse_doc_meta, values_equal  # noqa: E402

STATIC = os.path.join(HERE, "static")
BOOLISH = {"Enable", "Enabled", "Allow", "Use", "Auto", "Only", "Always", "Show", "Keep", "Force", "Disable",
           "Debug", "Strict", "Instant", "Skip", "Sync", "Repop", "Avoid", "Gate", "Hold", "Check", "Announce",
           "Respawn", "Diagnostics", "Log", "Monitor", "Timeline", "Suppress", "Early", "Out", "In"}
COUNTISH = {"Max", "Min", "Count", "Per", "Interval", "Size", "Level", "Limit", "Rate", "Chance", "Pct", "Percent",
            "Distance", "Yd", "Sec", "Ms", "Minutes", "Time", "Delay", "Number", "Mult", "Ratio", "Threshold",
            "Budget", "Days", "Mb", "Mi", "Ki", "Factor", "Stacks", "Depth", "Rank", "Ceiling", "Reserve", "Share",
            "Weight", "Slots", "Copper", "Cost", "Tier", "Radius", "Range", "Hours", "Seconds", "Id", "Ids",
            "Threads", "Tokens", "Scenes", "Lines", "Members", "Bots", "Groups", "Entries", "Attempts", "Retries"}
LISTISH = re.compile(r"(Ids|IDs|List|Files|Strategies|Cheats|Entries|Npcs|Prefixes|Blacklist|Whitelist|Hosts|Weights)$")


def file_def(file_id):
    """
    @brief Look up a managed file definition by id.
    """
    for f in catalog.FILES:
        if f["id"] == file_id:
            return f
    raise KeyError(file_id)


def load_conf(fd):
    """
    @brief Parse a managed file with its per-file key rules.
    """
    return ConfFile.load(fd["path"], commented_key_re=fd["commented_key_re"], section_re=fd["section_re"])


def words(name):
    """
    @brief CamelCase words of a key segment, so 'Ambient' does not count as the unit 'Mb'.
    """
    return set(re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", name))


def looks_like_list(v):
    """
    @brief Comma separated tokens rather than a sentence that happens to contain commas.
    """
    if "," not in v or v.lstrip().startswith("{") or len(v) > 600:
        return False
    return all(len(item.strip()) <= 40 and item.strip().count(" ") <= 2 for item in v.split(","))


def default_literal(text, meta):
    """
    @brief Turn a 'Default:' comment into a writable value, or None when it is prose.
    """
    if text is None:
        return None
    t = text.strip()
    if t.lower() in ("empty", "(empty)", '""', "none (empty)"):
        return ""
    if NUMBER_RE.match(t):
        return t
    m = re.match(r"^(-?\d+(?:\.\d+)?)(?:\s*\(|%$|s$|ms$)", t)
    if m:
        return m.group(1)
    if len(t) >= 2 and t[0] == t[-1] == '"':
        return t[1:-1]
    if meta.get("enum") and t in meta["enum"]:
        return t
    if " " in t or "(" in t:
        return None
    return t


def infer_type(key, short, value, default, meta, cur, doc="", single_doc=True):
    """
    @brief Pick the widget for a key from curated hints, comment metadata and the values themselves.
    """
    if cur and cur.get("type"):
        return cur["type"]
    vals = [v for v in (value, default) if v not in (None, "")]
    if meta.get("enum"):
        return "enum"
    if meta.get("accepted", "").replace(" ", "") in ("0/1", "0or1", "0|1"):
        return "bool"
    last = short.split(".")[-1]
    w = words(last)
    last_word = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", last)[-1:] or [""]
    unit_last = last_word[0] in COUNTISH
    if single_doc and meta.get("range") and meta["range"][1] > 1 and meta["range"][0] >= 0 and not w & BOOLISH:
        unit_last = True
    if meta.get("options"):
        ids = {o[0] for o in meta["options"]}
        if ids == {"0", "1"} and not unit_last:
            return "bool"
        if vals and all(v in ids for v in vals) and ids != {"0", "1"}:
            return "enum"
    if vals and all(v in ("0", "1") for v in vals) and not unit_last:
        if w & BOOLISH or not w & {"Max", "Min", "Per", "Count", "Number", "ID"}:
            return "bool"
    if vals and all(NUMBER_RE.match(v) for v in vals):
        return "number"
    if LISTISH.search(last) and not any(len(v) > 90 and " " in v for v in vals):
        return "list"
    if vals and all(looks_like_list(v) for v in vals):
        return "list"
    if any(len(v) > 70 for v in vals) or (value or "").lstrip().startswith("{"):
        return "text"
    return "string"


def build_defaults(fd, cf, dist):
    """
    @brief key -> {value, commented, quoted, literal, source, text} describing each key's default.
    """
    out = {}
    for key in cf.order:
        doc_occ = next((o for o in cf.occ[key] if cf.comment_block(o.idx)), cf.occ[key][0])
        doc = cf.comment_block(doc_occ.idx)
        meta = parse_doc_meta(doc)
        d = None
        if dist and key in dist.occ:
            s = dist.slot(key)
            d = {"value": s.value, "commented": not dist.is_active(key), "quoted": s.quoted, "source": "dist"}
        elif "default" in meta and cf.block_key_count(doc_occ.idx) == 1:
            lit = default_literal(meta["default"], meta)
            d = {"value": lit, "commented": False, "quoted": cf.slot(key).quoted, "source": "comment",
                 "text": meta["default"]}
        elif any(not o.active for o in cf.occ[key]):
            c = [o for o in cf.occ[key] if not o.active][-1]
            d = {"value": c.value, "commented": True, "quoted": c.quoted, "source": "commented line"}
        elif cf.block_key_count(doc_occ.idx) == 1:
            m = re.search(r"\(default:?\s*([^)\s,;]+)\)|Default:\s*(\S+)", doc, re.IGNORECASE)
            if m:
                v = (m.group(1) or m.group(2)).rstrip(".")
                d = {"value": v, "commented": False, "quoted": cf.slot(key).quoted, "source": "comment", "text": v}
        out[key] = (d, doc, meta, doc_occ)
    return out


def build_payload(file_id):
    """
    @brief Everything the frontend needs for one file: groups, families, entries and shared doc texts.
    """
    fd = file_def(file_id)
    cf = load_conf(fd)
    dist = None
    if fd.get("dist") and os.path.exists(fd["dist"]):
        dist = ConfFile.load(fd["dist"], commented_key_re=fd["commented_key_re"], section_re=fd["section_re"])
    sections = cf.sections()
    defaults = build_defaults(fd, cf, dist)
    docs, doc_index = [], {}
    entries = []
    for key in cf.order:
        d, doc, meta, doc_occ = defaults[key]
        section = None
        for idx, title in sections:
            if idx <= doc_occ.idx:
                section = title
        short = key[len(fd["prefix"]):] if fd["prefix"] and key.startswith(fd["prefix"]) else key
        kind, gid, segs = catalog.classify(file_id, key, section)
        if doc not in doc_index:
            doc_index[doc] = len(docs)
            docs.append(doc)
        slot = cf.slot(key)
        value = slot.value
        cur = curated.CURATED.get(file_id, {}).get(key)
        dval = d["value"] if d else None
        if d and dval is None and d.get("text") is not None and values_equal(value, d["text"].strip('"')):
            # Prose 'Default:' text that matches the value verbatim is a literal after all.
            d["value"] = dval = value
        entries.append({
            "key": key,
            "short": short,
            "value": value,
            "active": cf.is_active(key),
            "line": slot.idx + 1,
            "count": len(cf.occ[key]),
            "lines": [o.idx + 1 for o in cf.occ[key]],
            "note": slot.trail.strip().lstrip("#").strip(),
            "default": dval,
            "defaultCommented": bool(d and d.get("commented")),
            "defaultSource": d["source"] if d else None,
            "defaultText": d.get("text") if d else None,
            "isDefault": dval is not None and values_equal(value, dval),
            "doc": doc_index[doc],
            "meta": meta,
            "type": (cur or {}).get("type") or catalog.type_override(file_id, short) or infer_type(key, short, value, dval, meta, cur, doc,
                                                                             cf.block_key_count(doc_occ.idx) == 1),
            "kind": kind,
            "group": gid,
            "segs": segs,
            "curated": cur,
        })
    return {
        "id": file_id,
        "name": fd["name"],
        "subtitle": fd["subtitle"],
        "icon": fd["icon"],
        "path": fd["path"],
        "apply": fd["apply"],
        "sha": cf.sha(),
        "groups": catalog.groups_for(file_id, sections),
        "families": [{k: v for k, v in f.items() if k != "re"} for f in catalog.FAMILIES.get(file_id, [])],
        "docs": docs,
        "entries": entries,
    }


def plan_save(file_id, changes, sha):
    """
    @brief Compute the new text and diff for a set of changes, refusing if the file changed on disk.
    """
    fd = file_def(file_id)
    cf = load_conf(fd)
    if sha and sha != cf.sha():
        raise RuntimeError("conflict")
    dist = None
    if fd.get("dist") and os.path.exists(fd["dist"]):
        dist = ConfFile.load(fd["dist"], commented_key_re=fd["commented_key_re"], section_re=fd["section_re"])
    dmap = {k: v[0] for k, v in build_defaults(fd, cf, dist).items() if v[0]}
    new_text = cf.apply(changes, dmap)
    return fd, cf, new_text, cf.diff(new_text, os.path.basename(fd["path"]))


def write_with_backup(fd, new_text):
    """
    @brief Back up once per day (same .bak-YYYYMMDD naming as the existing backups), then write in place.

    Writing in place keeps the file's owner, group and mode intact.
    """
    path = fd["path"]
    backup = f"{path}.bak-{datetime.date.today():%Y%m%d}"
    made = False
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
        made = True
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(new_text)
    return backup, made


class Handler(BaseHTTPRequestHandler):
    """
    @brief Serves the static frontend and the small JSON API.
    """

    server_version = "ConfEditor/1.0"

    def log_message(self, fmt, *args):
        """
        @brief Quieter log: only API calls.
        """
        if "/api/" in str(args[0] if args else ""):
            sys.stderr.write("[conf-editor] " + (fmt % args) + "\n")

    def _json(self, code, obj):
        """
        @brief Send a JSON response.
        """
        body = json.dumps(obj).encode("utf-8", "surrogateescape")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """
        @brief Static files and read-only API endpoints.
        """
        path = self.path.split("?", 1)[0]
        if path == "/api/files":
            return self._json(200, [{"id": f["id"], "name": f["name"], "subtitle": f["subtitle"], "icon": f["icon"],
                                     "exists": os.path.exists(f["path"])} for f in catalog.FILES])
        if path.startswith("/api/file/"):
            try:
                return self._json(200, build_payload(path.rsplit("/", 1)[1]))
            except KeyError:
                return self._json(404, {"error": "unknown file"})
        if path == "/":
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            self.send_error(404)
            return
        ctype = {".html": "text/html", ".css": "text/css", ".js": "application/javascript",
                 ".svg": "image/svg+xml"}.get(os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        """
        @brief /api/preview and /api/save. The custom header blocks cross-site form posts from other pages.
        """
        if self.headers.get("X-Conf-Editor") != "1":
            return self._json(403, {"error": "missing X-Conf-Editor header"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            fd, cf, new_text, diff = plan_save(req["file"], req.get("changes", []), req.get("sha"))
        except RuntimeError:
            return self._json(409, {"error": "The file changed on disk since it was loaded. Reload to continue."})
        except (ValueError, KeyError) as e:
            return self._json(400, {"error": str(e)})
        if self.path == "/api/preview":
            return self._json(200, {"diff": diff})
        if self.path == "/api/save":
            if new_text == cf.text:
                return self._json(200, {"saved": False, "diff": ""})
            backup, made = write_with_backup(fd, new_text)
            return self._json(200, {"saved": True, "backup": backup, "backupMade": made, "diff": diff,
                                    "payload": build_payload(req["file"])})
        return self._json(404, {"error": "unknown endpoint"})


def main():
    """
    @brief Parse args and serve until Ctrl+C.
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--bind", default="127.0.0.1")
    args = ap.parse_args()
    httpd = ThreadingHTTPServer((args.bind, args.port), Handler)
    print(f"Conf editor running: http://localhost:{args.port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
