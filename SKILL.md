---
name: html-review
description: Open an HTML file in comment mode so the reviewer can click elements and leave feedback that flows back to this session automatically. Use whenever an HTML deliverable (flyer, deck, landing page, one-pager) is ready for review — "open it for review", "let me review this", "review mode", "comment mode" — or after producing/revising an HTML file the reviewer will want to give feedback on. Tool lives at ~/Tools/html-review-loop/.
---

# HTML Review Loop

Puts a live-editing + comment overlay on an HTML file. The reviewer can type directly into any text to fix it themselves, or leave comments/drawings for you; both flow back to this session automatically via a local listener. You don't have to wait for "Done reviewing" — feedback also arrives in automatic waves after a quiet pause, and "Done reviewing" still means the round is over.

Tool dir: `~/Tools/html-review-loop/` (`inject.py`, `review-listener.py`, `review-overlay.js`, `composite.py`).
**Never Read the overlay or listener files into context** — they are injected/run via shell only. (Only read them when developing the tool itself.)

Three feedback modes (one active at a time; Comment/Draw suspend editing, and exiting them returns to the ✏️ Edit toggle's state):

1. **✏️ Edit** — **on by default** in served mode: the reviewer just clicks into any eligible text, types, then clicks outside the box. Text with inline formatting (bold, italics, links, spans, `<br>`) is editable too — the markup survives the edit, and links don't navigate while editing. Autosaves straight to the real file, no tokens spent, ↶ Undo reverts box-by-box; the toolbar toggle turns editing off. If the same content appears more than once on the page, the overlay tells the server exactly which occurrence was edited, so it doesn't rewrite the wrong duplicate.
2. **💬 Comment** — **right-click any element, from any mode** (the fastest way — mid-edit, right-click, drop a note, keep editing) → the note box opens on that element; or use the 💬 button for click-to-comment mode with hover highlighting. Either way → a text comment for you to apply.
3. **🖊 Draw** — pen/arrow/box freehand → a drawing.

Comment and Draw flow back through the listener and watcher; direct edits never do — they land on disk immediately and don't need you.

## Start a review round

DIR = directory containing the HTML file. **Fire all three commands below as parallel Bash calls in a single message.** The server boots in ~0.15s — any perceived startup lag is per-turn round-trips, not the tool, so running these one-at-a-time across separate turns is what makes it feel slow. They self-synchronize through `<DIR>/.rv-server.out` (the server writes the chosen PORT as its first line there), so there's no need to wait between them.

1. **Server** (`run_in_background: true`) — cleans stale state, then serves. This is the long-lived task; stop it when the round ends:
   `cd "<DIR>" && rm -f comments.json review.done .rv-activity .rv-server.out && python3 ~/Tools/html-review-loop/review-listener.py "<file.html>" > .rv-server.out 2>&1`
2. **Open it** (foreground) — waits for the port to be published, then opens the browser (falls back to 4747):
   `for i in $(seq 1 100); do P=$(head -1 "<DIR>/.rv-server.out" 2>/dev/null); [ -n "$P" ] && break; sleep 0.1; done; open "http://127.0.0.1:${P:-4747}/"`
3. **Watcher** (`run_in_background: true`) — waits until the server is up (so it never fires on stale files), then watches; **its exit wakes you**:
   `until [ -s "<DIR>/.rv-server.out" ]; do sleep 0.1; done; exec bash ~/Tools/html-review-loop/watch.sh "<DIR>"`
   It exits printing `wave` when there's unflushed feedback and the reviewer has gone quiet for ~45s (an interim batch — apply it and keep watching, the round isn't over), or `done` when they click Done reviewing (the round IS over).

In that **same message**, tell the reviewer: editing is already on — click into any text, type, and **the save happens when they click outside the box** (watch for the "Saved to file ✓" toast; no tokens, ↶ Undo reverts the last edit box-by-box). For anything that needs your judgment, **right-click the element and drop a note — the fastest way to comment, works even mid-edit** — or use 💬 Comment / 🖊 Draw modes. They don't need to click Done for you to see feedback — it arrives in waves automatically — but **Done reviewing** means they're finished. Each comment also lands on their clipboard as backup.

## When the watcher wakes you

1. Read `<DIR>/comments.json` — an array of entries. Text comments are `{selector, tag, text, note}`. Drawings are `{type:"drawing", layer, width, height, note}`.
2. Skip entries you already applied this round (track selector+note pairs for text, `layer` filename for drawings; the `done` batch resends everything and reflects their edits/deletes).
3. **Drawing entries:** composite the layer over a clean render, then read the result with a subagent (never Read images in the main thread):
   `python3 ~/Tools/html-review-loop/composite.py "<original.html>" "<DIR>/<layer>" <width> <height>`
   It prints an `annotated-NN.png` path. Hand that path + the entry's `note` to a subagent to describe what they drew (arrows/boxes/scribbles + where), then apply that as an edit to the original file.
4. **Text comments:** apply to the HTML file directly (there's no `.review.html` copy in served mode — the server reads the original fresh on every request). Locate elements by selector; if a selector doesn't match, find the element by its `text` excerpt. Note: any **direct edits** they made are already in the file — don't re-apply them or be surprised the file differs from what you last wrote. A `<stem>.backup-<timestamp>.html` file may exist alongside it (one per save, newest 20 kept); leave them, they're safe to delete once the reviewer is happy.
5. If the watcher printed `wave` (not `done`): this is an interim batch, NOT the end of the review. FIRST move `comments.json` aside (`mv comments.json comments.applied.json` — otherwise the restarted watcher re-fires on the same content; the `annotation-layer-*.png` files can stay), then restart the watcher and keep listening — they're still reviewing. Briefly note what you changed.
6. If `done`: delete `comments.json`, `review.done`, `.rv-activity`, `.rv-server.out`, and any `annotation-layer-*.png`/`annotated-*.png`, kill the server task, summarize all changes, and offer another round (re-run the steps — restarting the server stamps a new version so old pins clear).

## No-listener / paste mode (Cowork etc.)

No server available (e.g. Cowork): fall back to `inject.py` to create a static `<name>.review.html` copy with the overlay baked in — comment/draw only, no direct editing (that needs the server for `/save`). If they paste a markdown block of `### Comment N` entries (Element / Selector / Note), parse it the same way and apply to the original file.
