"""
Owns: the buildings the sprite packs do not have.

Three of this game's buildings have no free artwork anywhere: a cold
room, a bakery and a dairy. The specification's fallback is a labelled
box, and that is what the window drew, and it looked like a spreadsheet
in the middle of a farm.

So they are recoloured from buildings the pack does have. A cold room is
a shed that has been whitewashed and gone cold; a bakery is the
farmhouse in warm brick; a dairy is the glasshouse in milk white. The
shapes are the pack's, which is why they sit beside the real buildings
without looking borrowed, and the recolouring is a hue and lightness
shift rather than a repaint, so the shading stays where the artist put
it.

    python tools/make_buildings.py

These are derivative works of the VectoRaith tileset and inherit its
terms. See assets/CREDITS.md.
"""

import colorsys
import os

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, os.pardir)
SHEET = os.path.join(
    ROOT, "assets", "vectoraith_tileset_farming_sim_essentials", "Original",
    "16x16", "Tilesets (Compact)",
    "vectoraith_tileset_farmingsims_buildings.png")
OUT = os.path.join(ROOT, "assets", "generated")

TILE = 16

# name -> where to cut from the sheet, in tiles, and how to repaint it.
#
#   hue    turns the colour wheel, 0 to 1
#   sat    multiplies how strong the colour is
#   light  multiplies how light it is
#   erase  tiles of the cut to rub out, where the pack has put something
#          else in the corner of the same block
#
# "from" names the building being borrowed, for the credits file.
RECOLOURS = {
    "cold_room": {
        "from": "the brown shed", "cut": [4, 11, 4, 5],
        "hue": 0.55, "sat": 0.30, "light": 1.22,
    },
    "bakery": {
        "from": "the farmhouse", "cut": [0, 0, 5, 6],
        "hue": 0.07, "sat": 0.70, "light": 1.08,
        "erase": [[4, 0]],                 # the pack's postbox
    },
    "dairy": {
        "from": "the glasshouse", "cut": [8, 11, 5, 5],
        "hue": 0.47, "sat": 0.22, "light": 1.18,
        "erase": [[4, 0]],                 # the pack's shrub
    },
    "goat_shed": {
        "from": "the brown shed", "cut": [4, 11, 4, 5],
        "hue": 0.28, "sat": 0.45, "light": 0.95,
    },
    "broiler_house": {
        "from": "the brown shed", "cut": [4, 11, 4, 5],
        "hue": 0.98, "sat": 0.80, "light": 1.05,
    },
}


def repaint(image, hue, sat, light):
    """
    Turn every colour in the sprite the same way.

    Hue is set rather than nudged, so the result is one material
    throughout; saturation and lightness are multiplied, so the artist's
    shading survives. Fully transparent pixels and pure greys are left
    alone, because the greys are the outline and the glass.
    """
    out = image.copy()
    pixels = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
            if s < 0.06:                      # already grey: an outline
                continue
            r, g, b = colorsys.hls_to_rgb(
                hue, min(1.0, l * light), min(1.0, s * sat))
            pixels[x, y] = (int(r * 255), int(g * 255), int(b * 255), a)
    return out


def build():
    sheet = Image.open(SHEET).convert("RGBA")
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    for name, how in sorted(RECOLOURS.items()):
        x, y, w, h = how["cut"]
        piece = sheet.crop((x * TILE, y * TILE, (x + w) * TILE, (y + h) * TILE))
        painted = repaint(piece, how["hue"], how["sat"], how["light"])
        for ex, ey in how.get("erase", ()):
            painted.paste((0, 0, 0, 0),
                          (ex * TILE, ey * TILE, (ex + 1) * TILE, (ey + 1) * TILE))
        path = os.path.join(OUT, "%s.png" % name)
        painted.save(path)
        print("%-14s %dx%d tiles, from %s" % (name, w, h, how["from"]))


if __name__ == "__main__":
    build()
