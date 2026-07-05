# Direct Text Editing Merge — Design Spec
**Date:** 2026-07-05
**Status:** Approved (merge brief from the user), implementing
**Source prototype:** Simple-HTML-Editor (local prototype sandbox)

## Goal
One unified tool: every HTML file opened via the html-review skill gets drawing
annotations + click-to-comment (existing) PLUS always-on direct text editing with
autosave to the ORIGINAL file and per-box undo (from the prototype). One server,
one watcher. Existing comment UI style kept. Existing behavior unchanged.

## Core architectural decision
**The listener becomes the server.** Direct edits write the original file on disk;
a static `.review.html` copy would go stale after the first autosave. So
`review-listener.py` now takes the HTML *file* (not a dir), serves it at
`http://127.0.0.1:<PORT>/` with the overlay injected at request time, and handles
`/save` alongside the existing `/comment`, `/annotation`, `/done`. Reloads always
show current truth. `inject.py` is kept ONLY for the no-listener/Cowork paste
fallback (unchanged, no editing there — editing is impossible without a server).

## Changes

### review-listener.py (becomes the server)
- Usage: `python3 review-listener.py <file.html> [start-port]`. Output dir = the
  file's directory. First stdout line is still the chosen port (scan 4747–4757).
- Base class switches to `SimpleHTTPRequestHandler` with `directory=<file dir>`
  so relative images/CSS keep working.
- `GET /` or `GET /<basename>`: read the original file fresh, inject before
  `</body>` (case-insensitive; append if absent):
  `<script>window.__REVIEW_PORT=<port>;window.__REVIEW_VERSION="<v>";window.__REVIEW_EDIT=1;window.__REVIEW_KEY=<json-abs-path>;</script>`
  then `<script>…review-overlay.js source (read per request, eases tool dev)…</script>`.
  Version `v` = `int(time.time())` at server start → one version per round;
  ending a round kills the server, next round restarts it → fresh version, old
  pins clear (same semantics as re-running inject.py before).
- `GET /ping`: `{"ok": true}` (liveness). Other GETs: static serving.
- `POST /save` `{old, new}`: exact first-occurrence replace in the original file.
  If exact `old` not found, retry with an entity-and-whitespace-tolerant regex
  (each char matches its literal or HTML-entity forms — `™` ↔ `&trade;` —
  and whitespace runs collapse to `\s+`); replacement text is escaped back to
  entities. Failed saves log `[save] NOT FOUND`. One-time backup
  `<stem>.backup-<YYYY-MM-DD-HHMMSS>.html` next to the original before the first
  write of the server's lifetime. Respond `{"ok": true}` or
  `{"ok": false, "error": "not found"}` (HTTP 200 either way). Print `[save]`
  lines to stdout. `/save` never touches comments.json → direct edits never wake
  Claude (zero tokens).
- `POST /comment`, `/annotation`, `/done`: unchanged. CORS removed and POSTs
  token-gated — see the hardening addendum below.

### review-overlay.js (adds the edit module, gated)
- `const EDIT = !!window.__REVIEW_EDIT;` — the whole module is inert when the
  overlay is injected by inject.py (file:// fallback), so that path is unchanged.
- localStorage key: `window.__REVIEW_KEY || location.pathname` (served pathname
  is always `/`; the key disambiguates files).
- Editable set (from prototype): `h1,h2,h3,h4,h5,h6,p,li,span,td,th,a,blockquote,figcaption`
  with `children.length === 0`, non-empty trimmed text, not inside `.rv-ui`.
  Mark `data-rv-edit`, set `contentEditable`.
- Focus snapshot → on blur, if changed, push `{el, prev}` on the edit undo stack
  and `POST /save {old: prev, new: current}`. Toast results via the existing
  `showToast`: saved ✓ / "Couldn't autosave — leave a 💬 comment instead"
  (ok:false) / offline.
- `↶ Undo` button appended to `#rv-bar` (existing `.rv-btn` style), only created
  when EDIT; hidden until the edit undo stack is non-empty (like `#rv-done`).
  Click: pop, restore `textContent`, POST the reverse save.
- Mode exclusivity: entering 💬 Comment or ✏️ Draw sets `contentEditable=false`
  on all editable elements (and removes body class `rv-edit-on`); exiting both
  restores editing. Comment-mode clicks therefore select elements as before.
- Affordance CSS (rv-style): `body.rv-edit-on [data-rv-edit]:hover` dashed
  `rgba(31,31,31,.45)` outline; `[data-rv-edit]:focus` solid `#2f6fb0` outline.
- The existing `post()` helper is adjusted (or a sibling added) so `/save` can
  read the JSON body (`ok` flag), not just `r.ok`.

### watch.sh, composite.py, inject.py
Unchanged. One watcher, same wake semantics. The prototype's watch.sh had
nothing the skill's watcher doesn't already do.

### SKILL.md (`~/.claude/skills/html-review/SKILL.md`)
- Start-round steps: server now takes the FILE and serving replaces injection —
  (1) clear stale comments.json/review.done, start
  `review-listener.py "<file.html>"` in background, read PORT; (2) start
  watch.sh as before; (3) `open "http://127.0.0.1:<PORT>/"`.
- Tell the reviewer: type directly into any text to fix it yourself — autosaves
  to the real file, no tokens, ↶ Undo reverts the last edit box-by-box; use
  💬 Comment / ✏️ Draw for anything that needs Claude.
- Wake handling: unchanged, plus — direct edits are ALREADY in the original
  file; don't re-apply them or be surprised by the file differing from what you
  wrote. A `<stem>.backup-*.html` may exist if the reviewer edited; leave it,
  note it's safe to delete once happy.
- Cleanup: no `.review.html` exists in served mode; kill the server task on
  `done` as before (restart = new round = fresh version).
- Paste-mode fallback section stays, still via inject.py (no direct editing).

## Known limitations
- Text split across inline child elements can't be edited (excluded by the
  leaf-element rule). (HTML entities were originally a miss too; fixed same day
  with the entity-tolerant matcher after a real-use failure on `&trade;`.)
- First-occurrence replace can hit the wrong duplicate if identical leaf text
  appears twice; the tolerant fallback narrows, doesn't eliminate.

## Verification
- `node --check` on review-overlay.js.
- curl: GET / has overlay + flags; /save exact + whitespace-fallback + not-found
  (file untouched, ok:false); backup created once; /comment appends; /done
  writes review.done; watch.sh exits on quiet comments.
- Live browser round on a scratch file before calling it done.

## Hardening addendum (2026-07-05)
- **Same-origin only**: no `Access-Control-Allow-*` headers anywhere; the
  served page is same-origin with the listener, so no CORS grant is needed.
  `do_OPTIONS` (CORS preflight) is removed.
- **Per-run token required on all POSTs**: the server generates a random
  `TOKEN` at startup and injects it into the served page as
  `window.__REVIEW_TOKEN`; the overlay sends it back as the `X-Review-Token`
  header on every `/save`, `/comment`, `/annotation`, and `/done` request.
  Missing or mismatched token → `403 {"ok": false, "error": "bad token"}`.
- **Host-header allowlist**: both `do_GET` and `do_POST` reject any request
  whose `Host` header (port stripped) isn't `127.0.0.1` or `localhost`, to
  block DNS-rebinding attacks from an unrelated page open in the same browser.
- The `file://` `inject.py` fallback has no listener to talk to, so it stays
  clipboard-only by design — no token, no `/save` support.
