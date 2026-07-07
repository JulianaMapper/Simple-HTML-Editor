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

## Round 2 addendum (2026-07-05): occurrence-aware saves, locking, rolling
backups, an Edit toggle, and auto-send waves

Prompted by a real-use bug: editing the *second* of two identical "TBD"
paragraphs silently rewrote the *first*. Bundled with a few other
hardening/UX items surfaced by review.

### Occurrence-aware `/save`
- The overlay computes a 0-based `occurrence` index client-side: among the
  fixed `editEls` list (leaf elements matching `EDIT_SELECTOR`, captured at
  page load, in document order), count how many have text equal to the
  pre-edit snapshot, and note this element's position among them. The edited
  element itself is compared using its *snapshot* text, not its live
  (already-changed) text, so the count reflects the moment the old text
  existed. Sent to the server as `{old, new, occurrence}`; `occurrence`
  defaults to `0` server-side if omitted, so old clients keep working.
- Server-side, `_do_save` no longer does a blind `str.replace(..., 1)`. It
  restricts matching to spans found by `_LEAF_RE` — a regex that matches
  `<tag ...>text</tag>` for the same tag names as `EDIT_SELECTOR`
  (`h1..h6,p,li,span,td,th,a,blockquote,figcaption,div`), with `text`
  containing no further `<`, i.e. a leaf element with no child tags — and
  walks those spans in document order counting matches (exact substring
  first, entity/whitespace-tolerant regex second) until it reaches the
  requested occurrence. This mirrors the browser's `editEls` eligibility
  rule (leaf element matching `EDIT_SELECTOR`, `children.length === 0`)
  closely enough that document order lines up, and — unlike a naive
  "text between any two tags" scan — it does NOT count occurrences sitting
  in a non-editable but still tag-bounded spot, such as `<title>TBD</title>`
  or a `<script>` string literal, which the overlay never offered as
  editable in the first place. (An earlier draft of this fix used any
  inter-tag text and was caught by the test fixture itself: a page titled
  "TBD" with two "TBD" paragraphs mis-numbered the paragraphs' occurrences
  by one because `<title>` counted as occurrence 0.)
- **Known limitation, accepted as disproportionate to fix further:** this is
  a regex over raw source, not a real parser, so it can be fooled by
  pathological markup — e.g. a `>` inside a quoted attribute value throws
  off tag boundary detection, and a nested editable-tag-named element deep
  enough to defeat the `[^<]*` leaf check won't match at all (falls back to
  "not found" → the comment-box fallback, never a silent wrong edit). For
  real deliverable HTML (flyers, decks, one-pagers) — the tool's actual use
  case — this is far more accurate than the previous global first-match
  behavior and was not worth a full HTML parser for a local single-user
  tool.

### Write lock
A module-level `threading.Lock` (`_LOCK`) now guards the read-modify-write
in `_do_save` and the read-modify-write on `comments.json` in `/comment`,
`/annotation`, and `/done` — the server is a `ThreadingHTTPServer`, so two
requests landing close together (e.g. several saves fired in quick
succession) are a real race, not a theoretical one.

### Rolling per-save backups
Every successful `/save` write now snapshots the file first, unconditionally
(previously: once per server run). Filenames keep the existing
`<stem>.backup-<timestamp>.html` shape but the timestamp now includes
microseconds (`%Y-%m-%dT%H%M%S.%f`) so rapid saves can't collide, and after
each backup the directory is pruned to the newest 20 backups per stem.

### Edit becomes a toolbar toggle, off by default
Direct text editing is no longer always-on. A new `✏️ Edit` button (present
only when `window.__REVIEW_EDIT` is set, i.e. never in the `inject.py`
static fallback) toggles `contentEditable` on the eligible element set.
Comment, Draw, and Edit are mutually exclusive — activating any one turns
the other two off — implemented via three `setXMode(on)` functions that
each deactivate the others when turning on, rather than the old
`syncEdit()` that only reacted to comment/draw state. `↶ Undo` is unchanged
(still a standalone stack, still visible independent of which mode is
active).

### Auto-send comments in waves
`review-listener.py` now touches `<dir>/.rv-activity` on every `/save`,
`/comment`, and `/annotation` — a lightweight "something just happened"
timestamp, independent of `comments.json`. `watch.sh`'s quiet window moved
from a comments.json-size-stability counter (default 10s) to: unflushed
`comments.json` content AND `now - mtime(.rv-activity) >= QUIET` (default
45s). This means a wave won't fire just because comments have been quiet if
she's still actively typing edits elsewhere — genuinely idle, not just
comment-idle. Firing a wave does not end the review: the skill applies the
new feedback, moves `comments.json` aside, and restarts `watch.sh` (this
restart-to-keep-watching pattern already existed for the "comments" case;
it's now the documented, load-bearing mechanism rather than incidental).
`review.done` / the Done button is unchanged: immediate flush + end of
review, watched for on every loop iteration regardless of quiet state.

### Verification
- `node --check review-overlay.js`, `python3 -m py_compile review-listener.py
  inject.py`, `bash -n watch.sh`.
- Scratch-directory test: HTML with two identical "TBD" paragraphs;
  `occurrence=1` save changes only the second; ~10 concurrent saves to
  distinct elements all land with none lost; entity-tolerant path
  (`&trade;`) exercised with a non-zero occurrence; 25 rapid saves confirm
  backups are pruned to 20.

## Round 3 addendum (2026-07-05): edit-by-default + right-click comment

User feedback after a live round ("the default status is to edit the text,
and then I can add the comments on top of it") plus two smoke-test nits.

- **Edit is ON by default** (served mode; the `inject.py` static fallback is
  unchanged — no Edit button, comment/draw only). The round-2 mutual
  exclusivity is softened into suspend/restore: internal `editPref`
  (defaults `true`) holds the ✏️ Edit toggle's state, and effective editing
  is `editPref && !commentMode && !drawMode`. Entering Comment or Draw
  suspends editing (contentEditable off, button reads "✏️ Edit"); exiting
  them returns to whatever `editPref` was — on, unless the reviewer toggled it off.
  Clicking ✏️ Edit while suspended re-activates editing AND exits
  comment/draw; clicking it while editing turns `editPref` off.
- **Right-click → comment from any mode.** A `contextmenu` listener opens
  the existing note box (same `openBox`/`saveComment` path, selector,
  clipboard copy, `/comment` POST) on the right-clicked element, with the
  native context menu suppressed. Right-clicks on overlay UI (toolbar, note
  box, pins) keep the native menu. In draw mode the canvas covers the page,
  so the handler resolves the element *underneath* via
  `document.elementsFromPoint`, skipping overlay elements — right-click
  commenting works there too. Not gated on `__REVIEW_EDIT`, so the static
  fallback gets it as well.
- **Cosmetics:** Draw button glyph changed ✏️ → 🖊 so it's distinct from the
  Edit button; the note-box textarea gained `id="rv-note" name="rv-note"`
  (silences Chrome's a11y warning about unlabeled form fields).
- Verification: `node --check`; scratch harness re-run (occurrence/lock/
  backup behavior unchanged — server code untouched this round); served
  page grep confirms the default-on wiring and contextmenu handler are
  delivered.

## Round 4 addendum (2026-07-05): inline formatting becomes editable

Real-use bug from the NACCHO seat-drop deliverable: a paragraph ending in
`<b style="...">Leave with a free trial.</b>` was not editable. Root cause
confirmed against the file: both the overlay (leaf rule,
`children.length === 0`) and the server (`[^<]*` leaf-span regex) excluded
any element containing inline formatting children.

### Design: innerHTML is now the save representation
- **Client eligibility** (review-overlay.js): an element is editable when it
  matches `EDIT_SELECTOR`, has non-empty text, isn't overlay UI, and every
  descendant element is in `INLINE_OK`
  (`strong,b,em,i,u,a,span,br,small,sup,sub,code,mark`). Elements inside an
  already-eligible ancestor are skipped — the ancestor's contentEditable
  covers them, avoiding nested editing hosts (document-order marking makes
  this a one-pass check). Snapshots, blur-saves, undo, and occurrence
  counting all switched from `textContent` to `innerHTML`, so the payload
  carries the inline tags and the browser preserves them during typing.
- **Server matching** (review-listener.py): editable spans are now the inner
  content of `_EDIT_TAGS` elements whose content is text and/or inline tags
  only (`_EDITABLE_RE` with a tempered content pattern; any non-inline tag
  breaks the container match so its editable descendants are matched
  individually — same absorption rule as the client). `_do_save` tests each
  span for a FULL-content match in one ordered pass: exact string equality
  (fast path) or `_build_fragment_pattern`, which matches tag tokens by name
  with any attribute serialization (`(?i:<b\b[^>]*>)`) and text runs with
  the entity/whitespace-tolerant pattern after `html.unescape` (browser
  innerHTML escapes `& < >` and NBSP; source may hold any entity form, e.g.
  `&deg;` vs the literal `°` the browser sends). Replacements go through
  `_escape_fragment_for_html`: tags verbatim, text runs re-entity-escaped.
- **Full-span (not substring) matching** also fixed a latent round-2/3
  misalignment: the server used to count substring hits inside spans while
  the client counted whole-element equality; both sides now count whole
  contents, and one ordered pass (instead of exact-then-tolerant passes)
  keeps occurrence indexes correct when duplicates use different source
  forms (one literal `™`, one `&trade;`).
- **NBSP whitespace fix**: `_build_tolerant_pattern`'s whitespace run now
  matches `(?:\s|&nbsp;|&#160;|&#[xX][aA]0;)+` — U+00A0 is `.isspace()` in
  Python but sits in source as `&nbsp;`, which `\s+` alone missed.
- **Links while editing**: browsers already suppress navigation on plain
  click inside contentEditable; a capture-phase click handler
  (`editActive()` gated) preventDefaults clicks on `<a>` inside editable
  elements to make it a guarantee.

### Known limitations (accepted)
- Unclosed editable tags in source (valid HTML, e.g. unclosed `<p>`) can't
  be matched → not-found → comment-box fallback, never a wrong edit.
- HTML comments inside an editable element break the span match (they
  appear in browser innerHTML but not in `_EDIT_CONTENT`) → same safe
  fallback.
- Two elements differing only in whitespace amounts serialize to different
  innerHTML (client counts them apart) but both match one tolerant pattern
  (server counts them together) — a duplicate-occurrence edge that predates
  this round; unchanged.

### Verification
- Full harness re-run green: old suite (occurrence, title exclusion,
  entity, not-found, 10-way concurrency, backup pruning to 20, comment
  lock) plus six new inline cases copied from the real file (bold-ending
  paragraph, entities inside bold with re-escaping, link preservation,
  duplicate inline paragraphs with occurrence=1, br+bold, out-of-range
  occurrence fails safely).
- Served a scratch COPY of the real seat-drop file: span scan finds the
  bold-ending paragraph as exactly one editable span (title/script
  excluded); live POST round-trips it with `<b style>` intact, the
  browser-normalized `°`-for-`&deg;` variant matches tolerantly and
  re-escapes on write, and the reverse (undo-direction) save restores the
  original. `node --check`, `py_compile`, `bash -n` all pass.
