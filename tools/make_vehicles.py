"""
Owns: the four vehicles, drawn side on for the dispatch bar.

The market is off the map and the vehicle never appears on it, so the
only place a vehicle is ever seen is the dispatch bar at the top of the
window, riding the track between the shed and the market. That wants a
small side-on silhouette, not a top-down sprite: the bar reads left to
right and a vehicle pointing away from its direction of travel looks
broken.

Nothing in the asset packs has one. VectoRaith is buildings, animals and
terrain; the only vehicle art anywhere was a top-down pack whose 26,776
files were useless at this size and in this orientation. So these are
drawn here, pixel by pixel, which has the side benefit of being the only
art in the project that carries no licence at all: it is ours.

    python tools/make_vehicles.py

Each is 24 by 14, with the wheels on the bottom row, so the bar can put
them all at the same baseline and they look like they are on one road.
"""

import os

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, os.pardir)
OUT = os.path.join(ROOT, "assets", "generated")

WIDTH, HEIGHT = 24, 14
CLEAR = (0, 0, 0, 0)

# Shared colours, so the four read as one set rather than four doodles.
TYRE = (34, 32, 38, 255)
HUB = (126, 126, 134, 255)
DARK = (28, 26, 32, 255)
GLASS = (168, 206, 230, 255)
LOAD = (196, 158, 86, 255)          # sacks and crates, the same on all four


def blank():
    return Image.new("RGBA", (WIDTH, HEIGHT), CLEAR)


def box(image, x, y, w, h, colour):
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            if 0 <= xx < WIDTH and 0 <= yy < HEIGHT:
                image.putpixel((xx, yy), colour)


def wheel(image, cx, radius=2):
    """
    A wheel sitting on the bottom row.

    Small enough that a circle equation is overkill and reads worse than
    a hand-placed square with its corners knocked off.
    """
    cy = HEIGHT - 1 - radius
    for yy in range(cy - radius, cy + radius + 1):
        for xx in range(cx - radius, cx + radius + 1):
            if abs(xx - cx) + abs(yy - cy) <= radius:
                if 0 <= xx < WIDTH and 0 <= yy < HEIGHT:
                    image.putpixel((xx, yy), TYRE)
    if 0 <= cx < WIDTH:
        image.putpixel((cx, cy), HUB)


def outline(image, colour=DARK):
    """
    Darken the pixels on the outside edge of the shape.

    At this size a silhouette with no edge dissolves into the bar's
    background, so every vehicle gets one, which is also what makes the
    four look like a set.
    """
    solid = set()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if image.getpixel((x, y))[3]:
                solid.add((x, y))
    edge = []
    for x, y in solid:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + dx, y + dy) not in solid:
                edge.append((x, y))
                break
    for x, y in edge:
        r, g, b, a = image.getpixel((x, y))
        image.putpixel((x, y), (max(0, r - 70), max(0, g - 70),
                                max(0, b - 70), a))


# ------------------------------------------------------------ the four

def hand_cart():
    """A barrow: one box, one wheel, two handles. The thing you start with."""
    img = blank()
    body = (142, 102, 62, 255)
    box(img, 6, 6, 12, 5, body)
    box(img, 7, 4, 10, 2, LOAD)             # heaped above the sides
    box(img, 1, 7, 5, 1, body)              # handles trailing behind
    box(img, 1, 9, 5, 1, body)
    wheel(img, 15, radius=2)                # the wheel leads, like a barrow
    outline(img)
    return img


def bicycle_cart():
    """A bicycle with a trailer: two thin wheels and not much else."""
    img = blank()
    frame = (74, 124, 168, 255)
    box(img, 3, 7, 9, 2, frame)             # trailer bed
    box(img, 4, 4, 7, 3, LOAD)
    box(img, 12, 8, 5, 1, frame)            # tow bar
    box(img, 16, 5, 2, 5, frame)            # the rider's post
    box(img, 15, 4, 5, 1, frame)            # handlebars
    wheel(img, 6, radius=2)
    wheel(img, 19, radius=2)
    outline(img)
    return img


def tuk_tuk():
    """Three wheels, a canopy and a cargo box. The first real step up."""
    img = blank()
    shell = (214, 176, 72, 255)
    box(img, 4, 5, 11, 6, shell)            # cargo box behind
    box(img, 5, 3, 9, 2, LOAD)
    box(img, 15, 4, 5, 7, shell)            # the cab
    box(img, 16, 5, 3, 3, GLASS)            # windscreen
    wheel(img, 6, radius=2)
    wheel(img, 11, radius=2)
    wheel(img, 18, radius=2)
    outline(img)
    return img


def small_truck():
    """A flatbed with a proper cab. The end of the line."""
    img = blank()
    shell = (186, 78, 70, 255)
    box(img, 2, 4, 13, 7, (92, 88, 96, 255))        # the bed's sides
    box(img, 3, 2, 11, 2, LOAD)                     # stacked above them
    box(img, 15, 2, 7, 9, shell)                    # the cab
    box(img, 16, 3, 5, 4, GLASS)
    wheel(img, 5, radius=2)
    wheel(img, 10, radius=2)
    wheel(img, 19, radius=2)
    outline(img)
    return img


VEHICLES = [
    ("hand_cart", hand_cart),
    ("bicycle_cart", bicycle_cart),
    ("tuk_tuk", tuk_tuk),
    ("small_truck", small_truck),
]


def build():
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    for name, draw in VEHICLES:
        image = draw()
        path = os.path.join(OUT, "vehicle_%s.png" % name)
        image.save(path)
        filled = sum(1 for y in range(HEIGHT) for x in range(WIDTH)
                     if image.getpixel((x, y))[3])
        print("vehicle_%-14s %dx%d, %d pixels drawn" % (name, WIDTH, HEIGHT, filled))


if __name__ == "__main__":
    build()
