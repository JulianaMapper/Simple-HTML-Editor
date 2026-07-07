# HTML Review Loop

A local live-review overlay for HTML files. Open any HTML file in the browser, and:

- **Edit text directly** — editing is on by default: click into a heading, paragraph, or list item and type; it autosaves straight to the real file on disk.
- **Leave click-to-comment notes** on any element — right-click works from any mode, no mode-switching needed.
- **Draw freehand annotations** (pen, arrow, box) over the page.

Comments and drawings flow back to an AI coding assistant (e.g. Claude Code) running the tool automatically, in waves, without waiting for you to click "Done reviewing" — that button now just means "I'm finished." Direct text edits never need the assistant at all — they land on disk the moment you click away from the box.

It's built for the loop where an AI assistant produces an HTML deliverable (a flyer, deck, landing page, one-pager) and a human reviewer wants to fix small things themselves and flag the rest, without a round trip through chat for every tweak.

## How it works

- **`review-listener.py`** is a small Python HTTP server (standard library only) that serves the target HTML file at `http://127.0.0.1:<PORT>/`. On every request it reads the file fresh off disk and injects the review overlay script before `</body>`, so the page always reflects the latest saved state.
- **`review-overlay.js`** is the injected client-side overlay: it renders the ✏️ Edit / 💬 Comment / 🖊 Draw toggle buttons and posts feedback back to the server.
- **`watch.sh`** polls the output directory and exits (waking the assistant) when the reviewer has gone quiet for ~45 seconds with unflushed comments pending (an interim "wave"), or when they click "Done reviewing" (the review is over).
- **`composite.py`** flattens a submitted drawing layer onto a headless-Chrome render of the original page, producing a PNG the assistant can hand to a vision-capable step for interpretation.
- **`inject.py`** is a fallback for environments with no listener process available: it bakes the overlay into a static `<file>.review.html` copy for comment/draw feedback only (no direct editing, since that requires the live server).

## The three feedback modes

Only one is active at a time. Turning on Comment or Draw suspends editing; exiting them returns to whatever the ✏️ Edit toggle was set to (on, unless you turned it off).

1. **✏️ Edit** — **on by default** in served mode. Click into any eligible text and type — including paragraphs with inline formatting (bold, italics, links, spans, line breaks): the markup is preserved through the edit, so rewording around a bold phrase or a link doesn't strip it, and links don't navigate while editing. Eligible elements get a faint dashed outline on hover so it's clear what's editable. Saving happens on blur (clicking outside the box); a toast confirms the write, and a ↶ Undo button reverts the last edit. No round trip to the assistant, no tokens spent. If two elements on the page have identical content, editing either one targets that specific element, not just the first match (see "Duplicate text" below). The toolbar toggle turns editing off if you'd rather browse without accidentally editing.
2. **💬 Comment** — **right-click any element from any mode** (the fastest way — you can be mid-edit, right-click, drop a note, keep editing), or use the 💬 button to enter click-to-comment mode with hover highlighting. Either way, type a note; comments are queued for the assistant to read and apply as edits.
3. **🖊 Draw** — freehand pen, arrow, or box annotations over the page, with an optional note, for feedback that's easier to point at than describe. Right-click-to-comment still works here too (it comments on the element under the cursor, beneath the drawing canvas).

## Auto-send: feedback arrives in waves

You no longer have to click "Done reviewing" for the assistant to see your comments/drawings. The listener tracks activity (any save, comment, or drawing) in `.rv-activity`; once there's unflushed feedback and things have been quiet for about 45 seconds, the watcher wakes the assistant with just the new items — a "wave." The assistant applies them and keeps watching. **Done reviewing** still means what it always did: flush immediately and end the round. You can keep going after a wave; the assistant doesn't consider the review over until you click Done (or close/reopen for a fresh round).

## Rolling backups

Every autosaved edit backs up the file first, as `<name>.backup-<timestamp>.html` next to the original (timestamps include microseconds so rapid edits never collide). Only the newest 20 backups per file are kept — older ones are pruned automatically. These are gitignored (`*.backup-*`); delete them once you're happy with a round.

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

## Duplicate text

If the same content appears in more than one editable element (two "TBD" placeholders, a repeated tagline, etc.), the overlay tracks which specific element you edited — by its position among eligible elements with that content, in document order — and tells the server which occurrence to replace, so editing the second one no longer changes the first. The server only counts matches spanning the full content of elements the overlay makes editable (headings, paragraphs, list items, table cells, links, blockquotes, figcaptions, spans, divs, with only text and inline formatting inside) — so a duplicate sitting in a `<title>`, an attribute, or a `<script>` block is correctly ignored rather than thrown into the same count. It isn't a full HTML parser, so a genuinely pathological case (like a `>` inside a quoted attribute) could still confuse it; a failed match falls back safely to the comment-box flow rather than silently editing the wrong spot.

## Known limitations

- Elements containing block-level children (nested `<div>`s, lists inside a section, etc.) aren't editable as a whole — their individual text-bearing children are. Inline formatting (`<strong>`, `<b>`, `<em>`, `<a>`, `<span>`, `<br>`, `<small>`, `<sup>`, `<sub>`, `<code>`, `<mark>`) inside a paragraph is fine and survives edits.
- An unclosed editable tag in the source (valid HTML, e.g. an unclosed `<p>`) can't be matched for direct editing; the edit falls back to the comment flow.

## License

MIT — see [LICENSE](LICENSE).
