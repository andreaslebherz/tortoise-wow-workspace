"""
@brief Line-preserving parser and writer for mangos-style .conf files.

Edits touch only the line that holds a key's effective value, so comments,
spacing and ordering survive a save byte for byte.
"""

import difflib
import hashlib
import re

KEY_PATTERN = r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*"
ACTIVE_RE = re.compile(rf"^(?P<indent>[ \t]*)(?P<key>{KEY_PATTERN})(?P<sep>[ \t]*=[ \t]*)(?P<rest>.*)$")
COMMENTED_RE = re.compile(rf"^(?P<indent>[ \t]*)(?P<hash>#+[ \t]*)(?P<key>{KEY_PATTERN})(?P<sep>[ \t]*=[ \t]*)(?P<rest>.*)$")
QUOTED_RE = re.compile(r'^("(?:[^"\\]|\\.)*")(?P<trail>[ \t]*(?:#.*)?)$')
BANNER_RE = re.compile(r"^#\s*([#=\-*]{4,}\s*)?$")
DEFAULT_RE = re.compile(r"^\s*Default:\s*(.*?)\s*$")
ACCEPTED_RE = re.compile(r"^\s*Accepted:\s*(.*?)\s*$")
OPTION_RE = re.compile(r"^\s*(-?\d+)\s*(?:[-=:]\s+|\s{2,})(\S.*?)\s*$")
RANGE_RES = [
    re.compile(r"\((-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\)"),
    re.compile(r"\b(-?\d+(?:\.\d+)?)\s*\.\.\s*(-?\d+(?:\.\d+)?)\b"),
]
INLINE_DEFAULT_RE = re.compile(r"\(default:?\s*([^)\s,;]+)\)", re.IGNORECASE)
NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


def split_rest(rest):
    """
    @brief Split the text after '=' into value, quote flag and trailing comment.
    """
    rest = rest.rstrip("\r\n")
    if rest.startswith('"'):
        m = QUOTED_RE.match(rest)
        if m:
            raw = m.group(1)
            return raw[1:-1], True, m.group("trail")
    m = re.search(r"[ \t]+#", rest)
    if m:
        value, trail = rest[: m.start()], rest[m.start():]
    else:
        value = rest.rstrip()
        trail = rest[len(value):]
    return value, False, trail


def values_equal(a, b):
    """
    @brief Compare two config values, treating 1.0 and 1 as the same number.
    """
    if a is None or b is None:
        return a == b
    a, b = a.strip(), b.strip()
    if NUMBER_RE.match(a) and NUMBER_RE.match(b):
        return float(a) == float(b)
    return a == b


class Occurrence:
    """
    @brief One line that assigns a key, either active or commented out.
    """

    def __init__(self, idx, m, active):
        self.idx = idx
        self.active = active
        self.indent = m.group("indent")
        self.hash = "" if active else m.group("hash")
        self.key = m.group("key")
        self.sep = m.group("sep")
        self.value, self.quoted, self.trail = split_rest(m.group("rest"))


class ConfFile:
    """
    @brief Parsed view of a config file that keeps the original lines for rewriting.
    """

    def __init__(self, text, commented_key_re=None, section_re=None):
        self.text = text
        self.newline = "\r\n" if "\r\n" in text else "\n"
        self.lines = text.splitlines()
        self.trailing_newline = text.endswith(("\n", "\r"))
        self.commented_key_re = re.compile(commented_key_re) if commented_key_re else None
        self.section_re = re.compile(section_re, re.MULTILINE) if section_re else None
        self.order = []
        self.occ = {}
        self.line_kind = []
        self._parse()

    @classmethod
    def load(cls, path, **kw):
        """
        @brief Read a file from disk without losing undecodable bytes.
        """
        with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as f:
            return cls(f.read(), **kw)

    def sha(self):
        """
        @brief Content hash used to detect edits made outside the editor.
        """
        return hashlib.sha1(self.text.encode("utf-8", "surrogateescape")).hexdigest()

    def _parse(self):
        """
        @brief Classify each line and collect key occurrences in file order.
        """
        for idx, line in enumerate(self.lines):
            m = ACTIVE_RE.match(line)
            if m:
                self._add(Occurrence(idx, m, True))
                self.line_kind.append("key")
                continue
            m = COMMENTED_RE.match(line)
            if m and self.commented_key_re and self.commented_key_re.match(m.group("key")):
                self._add(Occurrence(idx, m, False))
                self.line_kind.append("key")
                continue
            stripped = line.strip()
            if not stripped:
                self.line_kind.append("blank")
            elif stripped.startswith("[") and stripped.endswith("]"):
                self.line_kind.append("section")
            elif stripped.startswith("#"):
                self.line_kind.append("banner" if BANNER_RE.match(stripped) else "comment")
            else:
                self.line_kind.append("other")

    def _add(self, o):
        """
        @brief Register an occurrence under its key.
        """
        if o.key not in self.occ:
            self.occ[o.key] = []
            self.order.append(o.key)
        self.occ[o.key].append(o)

    def slot(self, key):
        """
        @brief The occurrence that decides the running value: last active line, else last commented one.
        """
        occs = self.occ.get(key, [])
        active = [o for o in occs if o.active]
        if active:
            return active[-1]
        # A commented line like '# Key = 1 (when X ...)' is prose quoting the key, not a default.
        clean = [o for o in occs if not re.search(r"\s\(", o.value)]
        if clean:
            return clean[-1]
        return occs[-1] if occs else None

    def effective(self, key):
        """
        @brief Value the server reads; a commented line documents the built-in default.
        """
        s = self.slot(key)
        return s.value if s else None

    def is_active(self, key):
        """
        @brief True when at least one uncommented line sets the key.
        """
        return any(o.active for o in self.occ.get(key, []))

    def comment_block(self, idx):
        """
        @brief Prose comment lines directly above a key, skipping sibling key lines of the same block.
        """
        out = []
        j = idx - 1
        crossed_blank = False
        while j >= 0:
            kind = self.line_kind[j]
            if kind == "key":
                if out or crossed_blank:
                    break
                j -= 1
                continue
            if kind == "blank" and not out and not crossed_blank and j > 0 and self.line_kind[j - 1] == "comment":
                # mangosd.conf style: '# Key. Description' then one blank line, then the key.
                crossed_blank = True
                j -= 1
                continue
            if kind != "comment":
                break
            out.append(self.lines[j])
            j -= 1
            if len(out) > 80:
                break
        out.reverse()
        return "\n".join(re.sub(r"^\s*# ?", "", l) for l in out).strip("\n")

    def block_key_count(self, idx):
        """
        @brief Number of keys sharing the comment block above idx, to know if inline defaults are unambiguous.
        """
        n = 1
        for step in (-1, 1):
            j = idx + step
            while 0 <= j < len(self.lines) and self.line_kind[j] == "key":
                n += 1
                j += step
        return n

    def sections(self):
        """
        @brief (line index, title) pairs of section headers, in order.
        """
        if not self.section_re:
            return []
        out = []
        for idx, line in enumerate(self.lines):
            m = self.section_re.match(line)
            if m:
                out.append((idx, m.group(1).strip()))
        return out

    def render_line(self, o, value, active, quoted=None):
        """
        @brief Rebuild an occurrence line with a new value, keeping indent, separator and trailing comment.
        """
        q = o.quoted if quoted is None else quoted
        if not q and value != value.strip():
            q = True
        v = f'"{value}"' if q else value
        trail = o.trail
        prefix = o.indent + ("" if active else (o.hash or "# "))
        line = f"{prefix}{o.key}{o.sep}{v}{trail}"
        return line.rstrip() if v == "" and not trail.strip() else line

    def apply(self, changes, defaults):
        """
        @brief Return new file text with changes applied.

        changes: list of {key, op: 'set'|'reset', value}
        defaults: key -> {value, commented} describing what 'reset' writes.
        """
        lines = list(self.lines)
        for ch in changes:
            key = ch["key"]
            occs = self.occ.get(key)
            if not occs:
                raise ValueError(f"unknown key {key}")
            slot = self.slot(key)
            active = [o for o in occs if o.active]
            if ch["op"] == "set":
                value = str(ch["value"]).replace("\r", "").replace("\n", " ")
                lines[slot.idx] = self.render_line(slot, value, True)
            elif ch["op"] == "reset":
                d = defaults.get(key)
                if not d or d.get("value") is None:
                    raise ValueError(f"no default known for {key}")
                if d.get("commented") and len(active) <= 1:
                    # Commenting the line out again restores the file convention:
                    # a '#Key = value' line means "running the built-in default".
                    lines[slot.idx] = self.render_line(slot, d["value"], False, d.get("quoted"))
                else:
                    lines[slot.idx] = self.render_line(slot, d["value"], True, d.get("quoted"))
            else:
                raise ValueError(f"bad op {ch['op']}")
        text = self.newline.join(lines)
        if self.trailing_newline:
            text += self.newline
        return text

    def diff(self, new_text, name):
        """
        @brief Unified diff between the loaded text and new_text.
        """
        a = self.text.splitlines()
        b = new_text.splitlines()
        return "\n".join(difflib.unified_diff(a, b, f"{name} (disk)", f"{name} (edited)", n=2, lineterm=""))


def parse_doc_meta(doc):
    """
    @brief Pull structured hints (default, accepted values, numbered options, range) out of a comment block.
    """
    meta = {}
    options = []
    lines = doc.splitlines()
    for i, line in enumerate(lines):
        m = DEFAULT_RE.match(line)
        if m and "default" not in meta:
            parts = [m.group(1)]
            for nxt in lines[i + 1:]:
                if not re.match(r"^\s{6,}\S", nxt) or re.match(r"^\s*[A-Z][A-Za-z ]*:\s", nxt):
                    break
                parts.append(nxt.strip())
            joined = parts[0]
            for p in parts[1:]:
                joined += p if joined.endswith((",", ":")) else " " + p
            meta["default"] = joined
            continue
        m = ACCEPTED_RE.match(line)
        if m:
            meta["accepted"] = m.group(1)
            continue
        m = OPTION_RE.match(line)
        if m:
            options.append([m.group(1), m.group(2)])
    if len(options) >= 2 and len({o[0] for o in options}) == len(options):
        meta["options"] = options
    enum = re.search(r"\(Enum ([^)]*?)\.?\)", doc)
    if enum:
        meta["enum"] = [e.strip() for e in re.split(r"[/,|]", enum.group(1)) if e.strip()]
    for rr in RANGE_RES:
        m = rr.search(doc)
        if m:
            lo, hi = float(m.group(1)), float(m.group(2))
            if lo < hi:
                meta["range"] = [lo, hi]
                break
    return meta
