# HTML Review Loop — Design Spec
**Date:** 2026-07-03
**Status:** Approved design, pending implementation plan

## Purpose
A "comment mode" for HTML files Claude produces (flyers, decks, landing pages, artifacts). The reviewer opens the file in their browser, clicks elements, types comments. Comments flow back to the producing Claude Code session **automatically** via a local listener; in Claude Cowork (or any session without the listener) the same overlay falls back to **clipboard copy/paste**. Modeled on Claude Design's comment mode.

## Components

### 1. `review-overlay.js` (self-contained, zero dependencies)
Injected as the last `<script>` in a review copy of the HTML. Never read into Claude's context — injected via shell.

- Floating 💬 toggle button (bottom-right). When comment mode is ON:
  - Hover highlights the element under the cursor (outline, semi-transparent fill)
  - Click opens a small note box anchored to the element; Enter/Save stores the comment
- **Numbered pins** (Figma-style dots) on commented elements; clicking a pin reopens/edits/deletes its comment
- Persistence: comments stored in `localStorage`, keyed by file path + version, so closing/reopening the tab keeps them. New review version = fresh slate.
- On every save, the comment is:
  1. Formatted as structured markdown and **copied to clipboard** (backup / Cowork path)
  2. **POSTed to `http://localhost:<port>/comment`** if the listener responds (port baked in at injection time; default 4747)
- **"Done reviewing" button**:
  - Listener present → POSTs the full batch + `done` signal; toast "Sent to Claude ✓"
  - Listener absent → copies the entire batch as one markdown block; toast "Claude isn't listening — batch copied, paste it into your session"
- Comment markdown format per comment:
  ```
  ### Comment N
  - Element: <tag> "visible text excerpt (~80 chars)"
  - Selector: css.path > here
  - Note: <the reviewer's comment>
  ```
- Selector strategy: prefer `#id` → unique class path → `nth-child` path; always include a text excerpt so Claude can locate the element even if the selector is brittle.

### 2. `review-listener.py` (~30 lines, Python stdlib only)
- `python3 review-listener.py <output-dir> [port]`
- Serves `POST /comment` (append to `comments.json` beside the HTML), `POST /done` (write `review.done` flag), `GET /ping` (overlay liveness check)
- Sends `Access-Control-Allow-Origin: *` so `file://` pages can POST
- Port busy → tries next ports (4747–4757); chosen port is passed to the injection step

### 3. `/html-review` skill (installed at `~/.claude/skills/html-review/`)
Teaches any Claude Code session the loop:

1. Copy `file.html` → `file.review.html` (**original untouched**); inject `<script>` (overlay + chosen port) before `</body>` via shell — do NOT Read the overlay file
2. Start `review-listener.py` (background), pointing at the HTML's directory
3. Start a background watcher (Bash `run_in_background`) that exits when `review.done` appears — task exit wakes the Claude session automatically
4. `open file.review.html` in the browser
5. On wake: read `comments.json`, apply the **batch** of changes to the ORIGINAL html, delete `comments.json` + `review.done`, then offer another round (re-inject, reopen)
6. Cowork/no-listener path: user pastes the markdown batch; skill instructs Claude to parse the same format

## Data Flow
Claude produces HTML → skill injects overlay + starts listener + watcher → browser opens → the reviewer comments (clipboard + POST per comment) → "Done reviewing" → `review.done` written → watcher exits → Claude wakes, reads `comments.json`, edits original HTML → optional next round.

## Decisions
- **Batch mode** (not live-apply): Claude waits for "Done reviewing" and handles all comments in one pass. One wake per round; no editing while the reviewer is still looking.
- Review copy (`*.review.html`) keeps deliverables clean of review code.
- Clipboard-on-every-save is the universal fallback; Cowork uses paste.
- Token cost is minimal: only the comment markdown/JSON enters context; overlay/listener files are never read by Claude.

## Error Handling
- Listener down mid-review → overlay detects failed POST, toast "offline — copied to clipboard instead"
- Port conflicts → auto-increment 4747–4757
- Elements with no id/class → nth-child path + text excerpt
- Stale `localStorage` pins from a previous version → cleared when injected version stamp changes

## Home
- Tool source: `~/Tools/html-review-loop/` (`review-overlay.js`, `review-listener.py`, `README.md`, this spec)
- Skill: `~/.claude/skills/html-review/SKILL.md` (references tool files by absolute path)

## Out of Scope (v1)
- Screenshots/region annotations (text pins only)
- Multi-reviewer support
- Live sites / non-Claude-produced pages (bookmarklet variant is a possible v2)
