#!/usr/bin/env python3
"""Create a review copy of an HTML file with the comment overlay injected.

Usage: python3 inject.py <file.html> [port]
Writes <file>.review.html next to the original and prints its path.
"""
import re
import sys
import time
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
src = Path(sys.argv[1]).expanduser().resolve()
port = sys.argv[2] if len(sys.argv) > 2 else "4747"

overlay = (TOOL_DIR / "review-overlay.js").read_text()
snippet = (
    f"\n<script>window.__REVIEW_PORT={port};"
    f'window.__REVIEW_VERSION="{int(time.time())}";</script>\n'
    f"<script>\n{overlay}\n</script>\n"
)

html = src.read_text()
m = re.search(r"</body>", html, re.I)
if m:
    html = html[: m.start()] + snippet + html[m.start() :]
else:
    html += snippet

out = src.parent / (src.stem + ".review.html")
out.write_text(html)
print(out)
