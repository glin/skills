#!/usr/bin/env python3
"""Draw red boxes around changed areas on a copy of a screenshot.

Usage: box_changes.py IN.png OUT.png X1,Y1,X2,Y2 [X1,Y1,X2,Y2 ...]
       box_changes.py --size IN.png

Coordinates are whole pixels in IN.png, which stays unchanged. --size prints
the image's pixel size, so coordinates can be checked against it.
Needs Pillow (Ubuntu: apt install python3-pil, or pip install pillow).
"""
import os
import sys

try:
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("Pillow is missing. Install it with: apt install python3-pil, or pip install pillow.")

RED = (220, 0, 0, 255)
WIDTH = 3


def parse_box(text, width, height):
    parts = text.split(",")
    if len(parts) != 4 or not all(p.strip().isdigit() for p in parts):
        sys.exit(f"Box {text!r} must be four whole numbers: X1,Y1,X2,Y2.")
    x1, y1, x2, y2 = (int(p) for p in parts)
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    if x1 == x2 or y1 == y2 or x2 > width or y2 > height:
        sys.exit(f"Box {text!r} is empty or outside the {width}x{height} image.")
    return x1, y1, x2, y2


def main(argv):
    if len(argv) == 3 and argv[1] == "--size":
        with Image.open(argv[2]) as image:
            print(f"{image.width}x{image.height}")
        return
    if len(argv) < 4:
        sys.exit(__doc__.strip())
    src, dst, boxes = argv[1], argv[2], argv[3:]
    if os.path.exists(dst) and os.path.samefile(src, dst):
        sys.exit("OUT.png must differ from IN.png, so the original stays unmarked.")
    image = Image.open(src).convert("RGBA")
    draw = ImageDraw.Draw(image)
    for box in boxes:
        draw.rectangle(parse_box(box, image.width, image.height), outline=RED, width=WIDTH)
    if os.path.splitext(dst)[1].lower() in (".jpg", ".jpeg"):
        image = image.convert("RGB")
    image.save(dst)


if __name__ == "__main__":
    main(sys.argv)
