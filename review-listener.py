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


def _build_tolerant_pattern(old):
    """Build a regex matching `old` (rendered textContent) against HTML
    source, which may use entities and/or different whitespace than the
    rendered text. Whitespace runs collapse to \\s+; other chars match
    either their literal form or an equivalent HTML entity."""
    parts = []
    i, n = 0, len(old)
    while i < n:
        ch = old[i]
        if ch.isspace():
            j = i
            while j < n and old[j].isspace():
                j += 1
            parts.append(r"\s+")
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


# Must match EDIT_SELECTOR in review-overlay.js so the server's occurrence
# count lines up with the browser's DOM-order occurrence count.
_LEAF_TAGS = "h1|h2|h3|h4|h5|h6|p|li|span|td|th|a|blockquote|figcaption|div"
_LEAF_RE = re.compile(
    r"<(%s)\b[^>]*>([^<]*)</\1>" % _LEAF_TAGS, re.IGNORECASE
)


def _text_segment_spans(doc):
    """Yield (start, end) spans of `doc` that are the inner text of a *leaf*
    element matching one of the overlay's editable tag names — i.e. an
    opening tag, then text with no further tags, then the matching closing
    tag. This mirrors the client-side eligibility rule (leaf element,
    `children.length === 0`) closely enough that document order here matches
    `editEls` order in the browser. Restricting to these spans (rather than
    any text between any two tags) avoids miscounting against the same
    string sitting in a non-editable spot that still happens to be
    tag-bounded, like <title>TBD</title> or a <script> literal — both would
    otherwise look like an occurrence of "TBD" that the overlay never
    offered as editable."""
    for m in _LEAF_RE.finditer(doc):
        yield m.span(2)


def _replace_nth_in_segments(doc, find_matches, replacement, occurrence):
    """Walk text segments in document order; `find_matches(segment)` returns
    a list of (start, end) spans local to that segment. Replace the
    `occurrence`-th match (0-based, counted across all segments) with
    `replacement`. Returns (new_doc, True) on success, (doc, False) if fewer
    than occurrence+1 matches exist."""
    count = 0
    for seg_start, seg_end in _text_segment_spans(doc):
        segment = doc[seg_start:seg_end]
        for m_start, m_end in find_matches(segment):
            if count == occurrence:
                abs_start, abs_end = seg_start + m_start, seg_start + m_end
                return doc[:abs_start] + replacement + doc[abs_end:], True
            count += 1
    return doc, False


def _exact_matches(segment, needle):
    spans = []
    start = 0
    while True:
        idx = segment.find(needle, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(needle)))
        start = idx + 1
    return spans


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
    """Replace the `occurrence`-th (0-based) rendered-text match of `old`
    with `new` in the original file. Tries an exact substring match first;
    if that doesn't yield enough matches, falls back to an entity-and-
    whitespace-tolerant regex, since `old` is the browser's rendered
    textContent while the source may hold HTML entities and/or differently-
    wrapped whitespace. Both paths only match within text-node spans (see
    `_text_segment_spans`) so the count lines up with DOM occurrence order.
    Returns True on success; on failure the file is left untouched."""
    escaped_new = _escape_for_html(new)

    with _LOCK:
        doc = TARGET.read_text(encoding="utf-8")

        new_doc, ok = _replace_nth_in_segments(
            doc, lambda seg: _exact_matches(seg, old), escaped_new, occurrence
        )
        if not ok:
            pattern = re.compile(_build_tolerant_pattern(old))
            new_doc, ok = _replace_nth_in_segments(
                doc,
                lambda seg: [(m.start(), m.end()) for m in pattern.finditer(seg)],
                escaped_new,
                occurrence,
            )
        if not ok:
            print(f"[save] NOT FOUND (occurrence {occurrence}): {old[:60]!r}", flush=True)
            return False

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
