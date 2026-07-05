#!/usr/bin/env python3
"""Composite a returned drawing layer over a clean render of the original HTML.

Usage: python3 composite.py <original.html> <layer.png> <width> <height> [out.png]

Renders the ORIGINAL file (no overlay UI) headless at the given CSS pixel size,
then pastes the transparent drawing layer on top. Prints the output PNG path.
The result is what the reviewer drew on, ready for a Sonnet subagent to read.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
]


def chrome():
    for c in CHROME_CANDIDATES:
        if Path(c).exists():
            return c
    sys.exit("Chrome not found")


def main():
    src = Path(sys.argv[1]).expanduser().resolve()
    layer = Path(sys.argv[2]).expanduser().resolve()
    w, h = int(sys.argv[3]), int(sys.argv[4])
    out = Path(sys.argv[5]).expanduser().resolve() if len(sys.argv) > 5 \
        else layer.with_name(layer.name.replace("annotation-layer", "annotated"))

    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "base.png"
        subprocess.run([
            chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--force-device-scale-factor=1", f"--window-size={w},{h}",
            f"--screenshot={base}", src.as_uri(),
        ], check=True, capture_output=True)
        bg = Image.open(base).convert("RGBA")
        fg = Image.open(layer).convert("RGBA")
        if bg.size != fg.size:
            fg = fg.resize(bg.size)
        bg.alpha_composite(fg)
        bg.convert("RGB").save(out)
    print(out)


if __name__ == "__main__":
    main()
