# HTML Review Loop

A local live-review overlay for HTML files. Open any HTML file in the browser, and:

- **Edit text directly** — click into a heading, paragraph, or list item and type; it autosaves straight to the real file on disk.
- **Leave click-to-comment notes** on any element.
- **Draw freehand annotations** (pen, arrow, box) over the page.

Comments and drawings flow back to an AI coding assistant (e.g. Claude Code) running the tool, which wakes up automatically and applies the feedback. Direct text edits never need the assistant at all — they land on disk the moment you click away from the box.

It's built for the loop where an AI assistant produces an HTML deliverable (a flyer, deck, landing page, one-pager) and a human reviewer wants to fix small things themselves and flag the rest, without a round trip through chat for every tweak.

## How it works

- **`review-listener.py`** is a small Python HTTP server (standard library only) that serves the target HTML file at `http://127.0.0.1:<PORT>/`. On every request it reads the file fresh off disk and injects the review overlay script before `</body>`, so the page always reflects the latest saved state.
- **`review-overlay.js`** is the injected client-side overlay: it makes eligible text elements editable, renders the 💬 comment and ✏️ draw tools, and posts feedback back to the server.
- **`watch.sh`** polls the output directory and exits (waking the assistant) when new comments have gone quiet for a few seconds, or when the reviewer clicks "Done reviewing."
- **`composite.py`** flattens a submitted drawing layer onto a headless-Chrome render of the original page, producing a PNG the assistant can hand to a vision-capable step for interpretation.
- **`inject.py`** is a fallback for environments with no listener process available: it bakes the overlay into a static `<file>.review.html` copy for comment/draw feedback only (no direct editing, since that requires the live server).

## The three feedback modes

1. **Direct editing** — click into any eligible text node and type. Saving happens on blur (clicking outside the box); a toast confirms the write, and a per-box ↶ Undo button reverts the last edit. No round trip to the assistant, no tokens spent.
2. **💬 Comment** — click an element, type a note. Comments are queued for the assistant to read and apply as edits.
3. **✏️ Draw** — freehand pen, arrow, or box annotations over the page, with an optional note, for feedback that's easier to point at than describe.

## Use as a Claude Code skill

This repo bundles a `SKILL.md` written for [Claude Code](https://claude.com/claude-code). Copy it into your skills directory to teach any Claude Code session the full review loop (starting the server, starting the watcher, and handling the wake-up):

```
mkdir -p ~/.claude/skills/html-review
cp SKILL.md ~/.claude/skills/html-review/SKILL.md
```

Claude Code will then pick it up automatically when you ask it to open a file "for review" or "in comment mode." The skill assumes the tool lives at `~/Tools/html-review-loop/`; adjust the paths in `SKILL.md` if you install it elsewhere.

## Manual / direct use

No AI assistant required — you can run the server yourself and use the comment/draw modes as a standalone review tool:

```
python3 review-listener.py <file.html>
```

The first line printed to stdout is the chosen port. Open the printed URL, e.g.:

```
http://127.0.0.1:4747/
```

Comments, drawings, and a "done" signal are written to `comments.json` / `review.done` next to the HTML file, for whatever process (human or automated) wants to pick them up.

## Requirements

- **Python 3** — standard library only, no dependencies, for the server, watcher, and injector.
- A modern browser.
- **Node** is only needed if you're hacking on `review-overlay.js` (`node --check` for a quick syntax check during development) — it's not required to run the tool.
- `composite.py` additionally needs `Pillow` and a local Chrome/Chromium install, but is only used for interpreting drawing annotations.

## Security model

This is a local development tool, not meant to be exposed to a network.

- The server binds to `127.0.0.1` only.
- **Same-origin only**: no CORS headers are sent, so pages on other origins can't talk to it.
- Every write (`/save`, `/comment`, `/annotation`, `/done`) requires a random per-run token that's injected into the served page and sent back as a header; requests without it are rejected.
- A **Host-header allowlist** rejects any request whose `Host` header isn't `127.0.0.1` or `localhost`, blocking DNS-rebinding attacks from an unrelated page open in the same browser.

## Known limitations

- Text split across multiple inline child elements (e.g. a sentence with an inline `<a>` or `<strong>` in the middle) isn't directly editable — leave a comment on it instead.
- If identical leaf text appears more than once on the page, direct edits and comment matching target the first occurrence.

## License

MIT — see [LICENSE](LICENSE).
