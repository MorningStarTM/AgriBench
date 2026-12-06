# -*- coding: utf-8 -*-
"""
Owns: the sprites this project draws itself, rather than downloading.

Run it from the repository root:

    python tools/generate_sprites.py

Everything it writes goes to assets/generated/, so it is never mistaken for
third-party art. Re-running overwrites, so the output is reproducible and
never needs to be edited by hand.

Three things are made here:

  cheese        No free 16x16 cheese exists. Drawn pixel by pixel.
  warning       The red badge the admin window puts on overripe plots, empty
                feeders, dirty pens, full storage and overdue loans.
  *_overripe    A ready crop that waited too long. Derived from the pack's
                own ripe sprite so it matches exactly: drained of colour and
                pulled towards brown.
"""

import json
import os

from PIL import Image

OUT_DIR = os.path.join("assets", "generated")
MANIFEST = os.path.join("assets", "manifest.json")


# --------------------------------------------------------------- pixel art

def draw(rows, palette):
    """Build an image from a character map and a colour per character."""
    h = len(rows)
    w = max(len(r) for r in rows)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in palette:
                px[x, y] = palette[ch]
    return im


# A wedge seen slightly from the side, with two holes.
CHEESE = [
    "................",
    "................",
    "................",
    "..........ooo...",
    ".......oooHHHo..",
    ".....ooHHHHHHo..",
    "...ooHHHhhHHHo..",
    "..oHHHHHhhHHHo..",
    "..oBBBBBBBBBBo..",
    "..oBBhhBBBBBBo..",
    "..oBBhhBBBhhBo..",
    "..oBBBBBBBhhBo..",
    "..oSSSSSSSSSSo..",
    "..oooooooooooo..",
    "................",
    "................",
]
CHEESE_PALETTE = {
    "o": (58, 38, 18, 255),     # outline
    "H": (255, 224, 138, 255),  # lit top face
    "B": (242, 193, 74, 255),   # body
    "S": (198, 146, 40, 255),   # shaded base
    "h": (186, 130, 30, 255),   # holes
}

# A triangle with an exclamation mark, readable at 16 pixels.
WARNING = [
    "................",
    ".......oo.......",
    "......oRRo......",
    "......oRRo......",
    ".....oRWWRo.....",
    ".....oRWWRo.....",
    "....oRRWWRRo....",
    "....oRRWWRRo....",
    "...oRRRWWRRRo...",
    "...oRRRWWRRRo...",
    "..oRRRRooRRRRo..",
    "..oRRRRWWRRRRo..",
    ".oRRRRRWWRRRRRo.",
    ".oRRRRRRRRRRRRo.",
    ".oooooooooooooo.",
    "................",
]
WARNING_PALETTE = {
    "o": (48, 20, 12, 255),      # outline
    "R": (214, 63, 47, 255),     # red body
    "W": (255, 240, 220, 255),   # the mark
}


# ------------------------------------------------------------- derived art

def wither(im, keep=0.35, brown=(140, 96, 40), darken=0.78):
    """
    Turn a ripe crop into an overripe one.

    Drains most of the colour, pulls what is left towards brown and darkens
    it, so the sprite reads as spoiled while keeping the plant's shape.
    Transparent pixels stay transparent.
    """
    out = im.copy().convert("RGBA")
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            grey = int(0.299 * r + 0.587 * g + 0.114 * b)
            nr = keep * r + (1 - keep) * (grey * brown[0] / 255.0)
            ng = keep * g + (1 - keep) * (grey * brown[1] / 255.0)
            nb = keep * b + (1 - keep) * (grey * brown[2] / 255.0)
            px[x, y] = (
                max(0, min(255, int(nr * darken))),
                max(0, min(255, int(ng * darken))),
                max(0, min(255, int(nb * darken))),
                a,
            )
    return out


def crop_from_manifest(manifest, name):
    """Cut one sprite out of its sheet, as the manifest describes it."""
    s = manifest["sprites"][name]
    sheet = Image.open(os.path.join("assets", manifest["sheets"][s["sheet"]])).convert("RGBA")
    return sheet.crop((s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]))


# ------------------------------------------------------------------- main

def main():
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with open(MANIFEST, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    made = []

    for name, rows, palette in (
        ("cheese", CHEESE, CHEESE_PALETTE),
        ("warning", WARNING, WARNING_PALETTE),
    ):
        path = os.path.join(OUT_DIR, name + ".png")
        draw(rows, palette).save(path)
        made.append(path)

    for crop in ("wheat", "corn", "pumpkin"):
        ripe = crop_from_manifest(manifest, crop + "_ripe")
        path = os.path.join(OUT_DIR, crop + "_overripe.png")
        wither(ripe).save(path)
        made.append(path)

    for path in made:
        with Image.open(path) as im:
            print("%-38s %dx%d" % (path.replace("\\", "/"), im.size[0], im.size[1]))
    return made


if __name__ == "__main__":
    main()
