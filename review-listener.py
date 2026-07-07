#!/usr/bin/env python3
"""HTML Review Loop server. Serves an HTML file with the review overlay
injected at request time, and receives comments/edits from review-overlay.js.

Usage: python3 review-listener.py <file.html> [start-port]
Writes comments.json and review.done into the file's directory.
Direct edits (POST /save) write straight to the original file on disk.
Prints the chosen port on the first line of stdout.
"""
import base64
import html
import html.entities
import json
import re
import secrets
import shutil
import sys
import threading
import time
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TARGET = Path(sys.argv[1]).expanduser().resolve()
OUT = TARGET.parent
START_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 4747

TOOL_DIR = Path(__file__).resolve().parent
OVERLAY_JS_PATH = TOOL_DIR / "review-overlay.js"

VERSION = str(int(time.time()))
TOKEN = secrets.token_urlsafe(16)
PORT = None  # set once the server has bound a port

# Guards the read-modify-write on TARGET (in _do_save) and on comments.json
# (/comment append, /done rewrite) — the server is a ThreadingHTTPServer, so
# concurrent requests are real (e.g. several saves fired close together).
_LOCK = threading.Lock()

BACKUP_RETENTION = 20
ACTIVITY_FILE = OUT / ".rv-activity"


def _touch_activity():
    """Record the time of the most recent reviewer action (save/comment/
    annotation) so watch.sh can tell whether things have gone quiet, even
    when the activity was a direct edit that never touched comments.json."""
    try:
        ACTIVITY_FILE.write_text(str(time.time()))
    except OSError:
        pass


def _inject(html):
    """Insert the review flags + overlay script before </body> (case-insensitive),
    or append them if </body> is absent."""
    overlay_src = OVERLAY_JS_PATH.read_text(encoding="utf-8")
    flags = (
        "<script>window.__REVIEW_PORT=%d;window.__REVIEW_VERSION=%s;"
        "window.__REVIEW_EDIT=1;window.__REVIEW_KEY=%s;window.__REVIEW_TOKEN=%s;</script>"
        % (PORT, json.dumps(VERSION), json.dumps(str(TARGET)), json.dumps(TOKEN))
    )
    snippet = flags + "\n<script>" + overlay_src + "</script>"
    m = re.search(r"</body>", html, re.IGNORECASE)
    if m:
        idx = m.start()
        return html[:idx] + snippet + "\n" + html[idx:]
    return html + snippet


# A run of rendered whitespace may appear in source as literal whitespace
# and/or any entity form of NBSP (U+00A0 renders as a space but sits in
# source as &nbsp;/&#160;, which \s alone would not match).
_WS_RUN = r"(?:\s|&nbsp;|&#160;|&#[xX][aA]0;)+"


def _build_tolerant_pattern(old):
    """Build a regex matching `old` (rendered text) against HTML source,
    which may use entities and/or different whitespace than the rendered
    text. Whitespace runs (including NBSP) collapse to a tolerant run;
    other chars match either their literal form or an equivalent HTML
    entity."""
    parts = []
    i, n = 0, len(old)
    while i < n:
        ch = old[i]
        if ch.isspace():
            j = i
            while j < n and old[j].isspace():
                j += 1
            parts.append(_WS_RUN)
            i = j
            continue
        alts = [re.escape(ch)]
        cp = ord(ch)
        name = html.entities.codepoint2name.get(cp)
        if name:
            alts.append("&%s;" % name)
        if cp > 127 or ch in "&<>\"'":
            alts.append("&#%d;" % cp)
            alts.append("&#x%x;" % cp)
        parts.append(alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")")
        i += 1
    return "".join(parts)


def _escape_for_html(new):
    """Escape replacement text for insertion into HTML source: standard
    entities via html.escape, then any remaining non-ASCII chars as named
    (or numeric) entities so typed '&'/'™' etc. land as valid source."""
    escaped = html.escape(new, quote=False)
    out = []
    for ch in escaped:
        if ord(ch) > 127:
            name = html.entities.codepoint2name.get(ord(ch))
            out.append("&%s;" % name if name else "&#%d;" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


# Must match EDIT_SELECTOR / INLINE_OK in review-overlay.js so the server's
# occurrence count lines up with the browser's DOM-order occurrence count.
_EDIT_TAGS = "h1|h2|h3|h4|h5|h6|p|li|span|td|th|a|blockquote|figcaption|div"
_INLINE_TAGS = "strong|b|em|i|u|a|span|br|small|sup|sub|code|mark"
# Inner content of an editable element: text plus (optionally) inline
# formatting tags — but nothing else. Any non-inline tag inside breaks the
# match, so containers of block content are skipped and their editable
# descendants get matched individually instead (same rule as the overlay).
_EDIT_CONTENT = r"(?:[^<]|<(?:%s)\b[^>]*>|</(?:%s)\s*>)*" % (_INLINE_TAGS, _INLINE_TAGS)
_EDITABLE_RE = re.compile(
    r"<(%s)\b[^>]*>(%s)</\1\s*>" % (_EDIT_TAGS, _EDIT_CONTENT), re.IGNORECASE
)


def _editable_spans(doc):
    """Yield (start, end) spans of `doc` that are the inner content of an
    element the overlay treats as editable: a tag from _EDIT_TAGS whose
    content is text and/or inline formatting tags only. This mirrors the
    client-side eligibility rule (EDIT_SELECTOR element, all descendant
    elements inline, no editable ancestor — finditer's non-overlapping
    left-to-right scan naturally absorbs inline children into their
    container, just like the overlay does) closely enough that document
    order here matches `editEls` order in the browser. Restricting to
    these spans avoids miscounting against the same string sitting in a
    non-editable spot like <title>TBD</title> or a <script> literal."""
    for m in _EDITABLE_RE.finditer(doc):
        yield m.span(2)


_TOKEN_RE = re.compile(r"(<[^>]*>)")


def _fragment_tokens(fragment):
    """Split a browser-serialized innerHTML fragment into tag tokens and
    text-run tokens."""
    return [t for t in _TOKEN_RE.split(fragment) if t]


def _build_fragment_pattern(old):
    """Build a regex matching a browser-serialized innerHTML fragment
    against raw HTML source. Tag tokens match by tag name with any
    attribute serialization (quote style, spacing); text runs are first
    entity-decoded (browser serialization escapes &, <, >, NBSP) and then
    matched with the entity-and-whitespace-tolerant text pattern."""
    parts = []
    for token in _fragment_tokens(old):
        if token.startswith("<") and token.endswith(">"):
            m = re.match(r"<\s*(/?)\s*([a-zA-Z][a-zA-Z0-9]*)", token)
            if m:
                closing, name = m.groups()
                if closing:
                    parts.append(r"(?i:</\s*%s\s*>)" % name)
                else:
                    parts.append(r"(?i:<%s\b[^>]*>)" % name)
            else:
                parts.append(re.escape(token))  # comment or malformed tag
        else:
            parts.append(_build_tolerant_pattern(html.unescape(token)))
    return "".join(parts)


def _escape_fragment_for_html(new):
    """Escape a browser-serialized innerHTML fragment for insertion into
    source: tags pass through verbatim; text runs are entity-decoded and
    re-escaped so typed '&'/'™' etc. land as valid entities."""
    out = []
    for token in _fragment_tokens(new):
        if token.startswith("<") and token.endswith(">"):
            out.append(token)
        else:
            out.append(_escape_for_html(html.unescape(token)))
    return "".join(out)


def _prune_backups(keep=BACKUP_RETENTION):
    suffix = TARGET.suffix or ".html"
    backups = sorted(TARGET.parent.glob(f"{TARGET.stem}.backup-*{suffix}"))
    for old_bak in backups[:-keep] if len(backups) > keep else []:
        try:
            old_bak.unlink()
        except OSError:
            pass


def _backup():
    """Snapshot the current on-disk file before it's overwritten. Timestamp
    includes microseconds so back-to-back saves never collide. Keeps only
    the newest BACKUP_RETENTION backups per target stem."""
    ts = datetime.now().strftime("%Y-%m-%dT%H%M%S.%f")
    suffix = TARGET.suffix or ".html"
    bak = TARGET.with_name(f"{TARGET.stem}.backup-{ts}{suffix}")
    shutil.copy(TARGET, bak)
    print(f"[backup] {bak.name}", flush=True)
    _prune_backups()


def _do_save(old, new, occurrence=0):
    """Replace the inner content of the `occurrence`-th (0-based) editable
    element whose content matches `old` — a browser-serialized innerHTML
    fragment (plain text for leaf elements; text + inline tags for
    inline-formatted ones). Each editable span is tested for a *full*
    content match: exact string equality first (fast path), else the
    fragment-tolerant pattern, which absorbs entity forms, whitespace
    wrapping, and attribute-serialization differences. A single ordered
    pass keeps the occurrence index consistent even when duplicates use
    different source forms (one literal '™', one '&trade;'). Returns True
    on success; on failure the file is left untouched."""
    if not old or occurrence < 0:
        return False
    escaped_new = _escape_fragment_for_html(new)
    pattern = re.compile(_build_fragment_pattern(old))

    with _LOCK:
        doc = TARGET.read_text(encoding="utf-8")

        matches = []
        for start, end in _editable_spans(doc):
            content = doc[start:end]
            if content == old or pattern.fullmatch(content):
                matches.append((start, end))
        if occurrence >= len(matches):
            print(f"[save] NOT FOUND (occurrence {occurrence}): {old[:60]!r}", flush=True)
            return False

        start, end = matches[occurrence]
        new_doc = doc[:start] + escaped_new + doc[end:]

        _backup()
        TARGET.write_text(new_doc, encoding="utf-8")
        print(f"[save] occ={occurrence} {old[:40]!r} -> {new[:40]!r}", flush=True)
        return True


def _host_allowed(headers):
    """Reject requests whose Host header isn't localhost/127.0.0.1, to block
    DNS rebinding attacks from pages open in the browser on other origins."""
    host = headers.get("Host", "").rsplit(":", 1)[0]
    return host in ("127.0.0.1", "localhost")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(OUT), **kwargs)

    def _json(self, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()

    def do_GET(self):
        if not _host_allowed(self.headers):
            self.send_error(403, "forbidden")
            return
        if self.path in ("/", "/" + TARGET.name):
            html = TARGET.read_text(encoding="utf-8")
            out = _inject(html)
            data = out.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path == "/ping":
            self._json()
            self.wfile.write(b'{"ok": true}')
            return
        super().do_GET()

    def do_POST(self):
        if not _host_allowed(self.headers):
            self._json(403)
            self.wfile.write(b'{"ok": false, "error": "forbidden"}')
            return
        if self.headers.get("X-Review-Token") != TOKEN:
            self._json(403)
            self.wfile.write(b'{"ok": false, "error": "bad token"}')
            return

        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        data = json.loads(body or "{}")

        if self.path == "/save":
            occurrence = data.get("occurrence") or 0
            ok = _do_save(data.get("old", ""), data.get("new", ""), occurrence)
            _touch_activity()
            self._json()
            if ok:
                self.wfile.write(b'{"ok": true}')
            else:
                self.wfile.write(b'{"ok": false, "error": "not found"}')
            return

        cpath = OUT / "comments.json"
        if self.path == "/comment":
            with _LOCK:
                existing = json.loads(cpath.read_text()) if cpath.exists() else []
                existing.append(data)
                cpath.write_text(json.dumps(existing, indent=2))
            _touch_activity()
        elif self.path == "/annotation":
            with _LOCK:
                existing = json.loads(cpath.read_text()) if cpath.exists() else []
                n = len([e for e in existing if e.get("type") == "drawing"]) + 1
                fname = f"annotation-layer-{n:02d}.png"
                png = data.get("png", "")
                b64 = png.split(",", 1)[1] if "," in png else png
                (OUT / fname).write_bytes(base64.b64decode(b64))
                existing.append({
                    "type": "drawing", "layer": fname,
                    "width": data.get("width"), "height": data.get("height"),
                    "note": data.get("note", ""),
                })
                cpath.write_text(json.dumps(existing, indent=2))
            _touch_activity()
        elif self.path == "/done":
            # done carries the authoritative text batch; keep any drawing entries
            with _LOCK:
                existing = json.loads(cpath.read_text()) if cpath.exists() else []
                drawings = [e for e in existing if e.get("type") == "drawing"]
                cpath.write_text(json.dumps(data.get("comments", []) + drawings, indent=2))
                (OUT / "review.done").write_text("done")
        self._json()
        self.wfile.write(b'{"ok": true}')

    def log_message(self, *a):
        pass


for port in range(START_PORT, START_PORT + 11):
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        break
    except OSError:
        continue
else:
    sys.exit("no free port in range")

PORT = port
print(port, flush=True)
server.serve_forever()
