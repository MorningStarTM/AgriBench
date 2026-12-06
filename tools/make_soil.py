"""
Owns: drawing the tilled-soil autotile sheet.

The sprite packs have grass, dirt, stone and water, but no tilled earth
with furrows in it, which is the one piece of ground this game cannot do
without: a paddy has to read as *worked* from across the map, or the
whole farm looks like a car park.

So this draws one. The output is a five-by-three sheet in the same shape
as the packs' own terrain blocks, so ui/tiles.py reads it with exactly
the same code it reads theirs with:

      0   1   2   3   4
    +---+---+---+---+---+
  0 | TL| T | TR| iTL|iTR|
  1 | L | C | R |   |   |
  2 | BL| B | BR| iBL|iBR|
    +---+---+---+---+---+

Columns 0 to 2 are the nine edge pieces of a patch; columns 3 and 4 are
the four inner corners, used where two patches meet diagonally. Outside
the soil the pixels are transparent, so the grass underneath shows
through and the soil never has to know what it is lying on.

    python tools/make_soil.py

Deterministic: the speckles come from a fixed seed, so the file is the
same every time and does not churn in git.
"""

import os
import random

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, os.pardir, "assets", "generated", "soil_tilled.png")

TILE = 16
MARGIN = 3          # how far the earth is cut back at the edge of a patch

EARTH = (92, 64, 42, 255)
FURROW_HIGH = (108, 77, 51, 255)
FURROW_LOW = (76, 52, 33, 255)
RIM = (56, 38, 24, 255)
SPECK = (122, 90, 60, 255)
CLOD = (80, 55, 36, 255)


def inside(x, y, cuts, notch):
    """
    Is this pixel part of the worked earth?

    cuts says which of the four sides are the edge of the patch. notch is
    a corner where the patch is eaten into diagonally, which is what an
    inner corner is.
    """
    if "left" in cuts and x < MARGIN:
        return False
    if "right" in cuts and x >= TILE - MARGIN:
        return False
    if "top" in cuts and y < MARGIN:
        return False
    if "bottom" in cuts and y >= TILE - MARGIN:
        return False
    if notch:
        nx = x if "left" in notch else TILE - 1 - x
        ny = y if "top" in notch else TILE - 1 - y
        if nx + ny < MARGIN + 1:
            return False
    return True


def draw_tile(rng, cuts, notch=None):
    """One 16 by 16 piece of the sheet."""
    tile = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
    pixels = tile.load()

    for y in range(TILE):
        for x in range(TILE):
            if not inside(x, y, cuts, notch):
                continue
            # Furrows: a ridge every four rows, lit on top and shaded
            # under, which is what makes ploughed ground read as ploughed
            # rather than as brown paint.
            # The ridge wanders by a pixel across the tile so the rows
            # do not line up into a plank floor.
            band = (y + (1 if (x // 5) % 2 else 0)) % 5
            if band == 0:
                colour = FURROW_HIGH
            elif band == 2:
                colour = FURROW_LOW
            else:
                colour = EARTH
            if rng.random() < 0.06:
                colour = SPECK if rng.random() < 0.5 else CLOD
            pixels[x, y] = colour

    # A dark lip wherever the earth stops, so the patch has a shoulder
    # instead of a cut edge. A tile edge that is not a cut is not a stop:
    # the earth carries on into the tile next door, and a lip drawn there
    # would rule the whole field into squares.
    for y in range(TILE):
        for x in range(TILE):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < TILE and 0 <= ny < TILE:
                    if not inside(nx, ny, cuts, notch):
                        pixels[x, y] = RIM
                        break
    return tile


def build():
    rng = random.Random(20260411)
    sheet = Image.new("RGBA", (TILE * 5, TILE * 3), (0, 0, 0, 0))

    rows = ("top", "", "bottom")
    cols = ("left", "", "right")
    for row, down in enumerate(rows):
        for col, across in enumerate(cols):
            cuts = set(c for c in (down, across) if c)
            sheet.paste(draw_tile(rng, cuts), (col * TILE, row * TILE))

    # The four inner corners, in the same places the packs put theirs.
    corners = {(3, 0): ("top", "left"), (4, 0): ("top", "right"),
               (3, 2): ("bottom", "left"), (4, 2): ("bottom", "right")}
    for (col, row), notch in corners.items():
        sheet.paste(draw_tile(rng, set(), set(notch)), (col * TILE, row * TILE))

    path = os.path.normpath(OUT)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    sheet.save(path)
    print("wrote %s (%dx%d)" % (path, sheet.width, sheet.height))


if __name__ == "__main__":
    build()
