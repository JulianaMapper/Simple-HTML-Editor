---
name: html-review
description: Open an HTML file in comment mode so the reviewer can click elements and leave feedback that flows back to this session automatically. Use whenever an HTML deliverable (flyer, deck, landing page, one-pager) is ready for review — "open it for review", "let me review this", "review mode", "comment mode" — or after producing/revising an HTML file the reviewer will want to give feedback on. Tool lives at ~/Tools/html-review-loop/.
---

# HTML Review Loop

Puts a live-editing + comment overlay on an HTML file. The reviewer can type directly into any text to fix it themselves, or leave comments/drawings for you; both flow back to this session automatically via a local listener, waking you when they click "Done reviewing".

Tool dir: `~/Tools/html-review-loop/` (`inject.py`, `review-listener.py`, `review-overlay.js`, `composite.py`).
**Never Read the overlay or listener files into context** — they are injected/run via shell only. (Only read them when developing the tool itself.)

Three ways to give feedback in the browser: **direct editing** (click into any text and type — autosaves straight to the real file, no tokens spent, ↶ Undo reverts box-by-box), **💬 Comment** (click an element, type a note → text comment for you to apply), and **✏️ Draw** (pen/arrow/box freehand → a drawing). Comment and Draw flow back through the listener and watcher; direct edits never do — they land on disk immediately and don't wake you.

## Start a review round

Run these steps (DIR = directory containing the HTML file):

1. **Start the server** (background Bash, `run_in_background: true`):
   `python3 ~/Tools/html-review-loop/review-listener.py "<file.html>"`
   Its first stdout line is the chosen PORT (usually 4747). Remove any stale `<DIR>/comments.json` and `<DIR>/review.done` first.
2. **Start the watcher** (background Bash, `run_in_background: true`) — its exit wakes you:
   `bash ~/Tools/html-review-loop/watch.sh "<DIR>"`
   It exits printing `comments` when new comments have been quiet for ~10s (apply them right away), or `done` when they click Done reviewing.
3. **Open it**: `open "http://127.0.0.1:<PORT>/"` and tell the reviewer: type directly into any text to fix it themselves — **the save happens when they click outside the box** (watch for the "Saved to file ✓" toast; no tokens, ↶ Undo reverts the last edit box-by-box); use 💬 Comment or ✏️ Draw for anything that needs your judgment. **Done reviewing** means that's everything. Each comment also lands on their clipboard as backup.

## When the watcher wakes you

1. Read `<DIR>/comments.json` — an array of entries. Text comments are `{selector, tag, text, note}`. Drawings are `{type:"drawing", layer, width, height, note}`.
2. Skip entries you already applied this round (track selector+note pairs for text, `layer` filename for drawings; the `done` batch resends everything and reflects their edits/deletes).
3. **Drawing entries:** composite the layer over a clean render, then read the result with a subagent (never Read images in the main thread):
   `python3 ~/Tools/html-review-loop/composite.py "<original.html>" "<DIR>/<layer>" <width> <height>`
   It prints an `annotated-NN.png` path. Hand that path + the entry's `note` to a subagent to describe what they drew (arrows/boxes/scribbles + where), then apply that as an edit to the original file.
4. **Text comments:** apply to the HTML file directly (there's no `.review.html` copy in served mode — the server reads the original fresh on every request). Locate elements by selector; if a selector doesn't match, find the element by its `text` excerpt. Note: any **direct edits** they made are already in the file — don't re-apply them or be surprised the file differs from what you last wrote. A `<stem>.backup-*.html` may exist alongside it if they edited directly; leave it, it's safe to delete once they're happy.
5. If the watcher printed `comments` (not `done`): FIRST move `comments.json` aside (`mv comments.json comments.applied.json` — otherwise the restarted watcher re-fires on the same content; the `annotation-layer-*.png` files can stay), then restart the watcher and keep listening — they may still be reviewing. Briefly note what you changed.
6. If `done`: delete `comments.json`, `review.done`, and any `annotation-layer-*.png`/`annotated-*.png`, kill the server task, summarize all changes, and offer another round (re-run the steps — restarting the server stamps a new version so old pins clear).

## No-listener / paste mode (Cowork etc.)

No server available (e.g. Cowork): fall back to `inject.py` to create a static `<name>.review.html` copy with the overlay baked in — comment/draw only, no direct editing (that needs the server for `/save`). If they paste a markdown block of `### Comment N` entries (Element / Selector / Note), parse it the same way and apply to the original file.
