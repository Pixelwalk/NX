#!/usr/bin/env python3
"""Resize ``NX icon.png`` into standard hicolor app icon sizes (512x512 and 256x256)."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"Usage: {argv[0]} <source-icon.png> <hicolor-root-dir>", file=sys.stderr)
        return 2

    src = Path(argv[1])
    out_root = Path(argv[2])
    if not src.is_file():
        print(f"Source icon not found: {src}", file=sys.stderr)
        return 1

    img = Image.open(src).convert("RGBA")
    for size in (512, 256):
        dest_dir = out_root / f"{size}x{size}" / "apps"
        dest_dir.mkdir(parents=True, exist_ok=True)
        resized = img.resize((size, size), Image.Resampling.LANCZOS)
        resized.save(dest_dir / "nx.png", "PNG", optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
