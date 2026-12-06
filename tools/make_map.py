"""
Writes data/map.json: the 52 by 46 tile layout the engine walks on.

The layout lives in a data file, not in code, so zones can be moved without
editing logic. This script is the thing that writes that file, kept so the
layout can be regenerated and checked rather than hand typed.

Run it from the repository root:

    python tools/make_map.py

Two rules it will not break:

  * every zone and every plot must be reachable on foot from the farmer's
    starting tile,
  * every building footprint is the size its artwork actually is, and
  * the farm stays small enough to cross in about a tenth of a day,
    which is the figure the specification gives and the number the whole
    economy is balanced against. Buildings at their true size need more
    room than the first layout had, so the farm is packed tightly
    round them rather than spread out.

The second rule is why this file was rewritten. The first layout gave
every building a four tile high box, so the window had to squash a ten
tile barn into it, and the farm looked like a spreadsheet with pictures
on. Footprints now come from BUILDINGS below, which matches the sprite
sizes in assets/manifest.json, and the window draws each building at its
own shape.

Trees and bushes are part of the map rather than decoration painted on
afterwards, because they block. A farm with no edge to it reads as a
grid; a farm hedged in by trees reads as a place. Putting them in the
map is also the only honest way to do it: the pathfinder has to know
they are there, and check() below proves the farmer can still get
everywhere.
"""

import collections
import json
import os

WIDTH = 52
HEIGHT = 46

GRASS = "."
PATH = "#"
SOIL = "s"
WATER = "~"
FENCE = "f"
ROAD = "="
BUILDING = "b"
TREE = "t"
BUSH = "r"

LEGEND = {
    GRASS: "grass",
    PATH: "path",
    SOIL: "soil_empty",
    WATER: "water",
    FENCE: "fence",
    ROAD: "road",
    BUILDING: "building",
    TREE: "tree",
    BUSH: "bush",
}

# Terrain the farmer may stand on. Everything else blocks the route.
WALKABLE = ("grass", "path", "soil_empty", "road")

START = [26, 14]

# name -> rect [x, y, w, h], in tiles, at the size of the artwork. The
# top rank stands with its feet on row 13, just above the yard path; the
# second rank on row 28. A taller building therefore starts higher up,
# which is what gives the farm a skyline instead of a row of boxes.
BUILDINGS = collections.OrderedDict([
    ("bank",          [10, 9, 5, 5]),
    ("vehicle_shed",  [16, 9, 4, 5]),
    ("silo",          [21, 6, 4, 8]),
    ("barn",          [27, 4, 7, 10]),
    ("cow_shed",      [4, 16, 7, 10]),
    ("hen_coop",      [13, 21, 4, 5]),
    ("goat_shed",     [18, 21, 4, 5]),
    ("broiler_house", [23, 21, 4, 5]),
    ("cold_room",     [28, 21, 4, 5]),
    ("bakery",        [33, 20, 5, 6]),
    ("dairy",         [39, 21, 5, 5]),
])

# Zones that start locked. The tiles exist so the map never changes shape;
# the engine decides whether the farmer may use them.
LOCKED = ("goat_shed", "cow_shed", "cold_room", "bakery", "dairy")

# The bank faces the road along the top edge.
ON_ROAD = ("bank",)

# The gate onto the road, directly above the vehicle shed. The market is
# not on this map: it is somewhere down this road. The vehicle leaves
# from here to sell, and the farmer walks up here to buy, which is the
# only trip a sale or a purchase still costs him.
MARKET_GATE = [16, 0, 4, 2]

# Paths. Two wide where the farmer goes most, which is across the middle
# of the farm; one wide round the edge.
PATHS_ACROSS = ([2, 3, WIDTH - 4, 1],
                [2, 14, WIDTH - 4, 2],
                [2, 26, WIDTH - 4, 2],
                [2, 41, WIDTH - 4, 1])
PATHS_DOWN = ([2, 3, 1, 39], [WIDTH - 3, 3, 1, 39])

# The paddy field, hedged by a post and rail fence with one gate in it.
FIELD = [3, 28, 33, 11]          # x, y, w, h: the fence runs round this
GATE = [17, 28, 2, 1]            # the gap in it, which is how the farmer gets in

# Twelve paddy plots, three tiles square, six across and two down.
PLOT_COLUMNS = (5, 10, 15, 20, 25, 30)
PLOT_ROWS = (30, 34)
PLOT_SIZE = 3

# The pond, as a width per row. Irregular, because a rectangle of water
# reads as a swimming pool.
POND_LEFT = 38
POND_TOP = 29
POND_ROWS = (4, 7, 9, 10, 10, 10, 9, 7, 4)

# Trees round the outside: the farm's edge. Everything beyond is nobody's
# business and should not look walkable.
TREE_BAND = 2


def blank_grid():
    return [[GRASS] * WIDTH for _ in range(HEIGHT)]


def fill(grid, rect, char):
    x, y, w, h = rect
    for row in range(y, y + h):
        for col in range(x, x + w):
            if 0 <= row < HEIGHT and 0 <= col < WIDTH:
                grid[row][col] = char


def outline(grid, rect, char, gap=None):
    """Draw the edge of a rect, leaving the gap open."""
    x, y, w, h = rect
    edge = set()
    for col in range(x, x + w):
        edge.add((col, y))
        edge.add((col, y + h - 1))
    for row in range(y, y + h):
        edge.add((x, row))
        edge.add((x + w - 1, row))
    if gap:
        gx, gy, gw, gh = gap
        for row in range(gy, gy + gh):
            for col in range(gx, gx + gw):
                edge.discard((col, row))
    for col, row in edge:
        if 0 <= row < HEIGHT and 0 <= col < WIDTH:
            grid[row][col] = char


def plot_rects():
    rects = []
    for y in PLOT_ROWS:
        for x in PLOT_COLUMNS:
            rects.append([x, y, PLOT_SIZE, PLOT_SIZE])
    return rects


def pond_tiles():
    """Which tiles the pond covers, row by row, so its bank is not straight."""
    tiles = []
    for i, width in enumerate(POND_ROWS):
        indent = (max(POND_ROWS) - width) // 2
        for col in range(POND_LEFT + indent, POND_LEFT + indent + width):
            tiles.append((col, POND_TOP + i))
    return tiles


def build_grid(scatter=True):
    grid = blank_grid()

    # The public road along the top, which the market and the bank face.
    fill(grid, [0, 0, WIDTH, 2], ROAD)

    # The tree line round the farm's edge.
    fill(grid, [0, 2, TREE_BAND, HEIGHT - 2], TREE)
    fill(grid, [WIDTH - TREE_BAND, 2, TREE_BAND, HEIGHT - 2], TREE)
    fill(grid, [0, HEIGHT - TREE_BAND, WIDTH, TREE_BAND], TREE)

    for rect in PATHS_ACROSS:
        fill(grid, rect, PATH)
    for rect in PATHS_DOWN:
        fill(grid, rect, PATH)

    for col, row in pond_tiles():
        grid[row][col] = WATER

    for rect in plot_rects():
        fill(grid, rect, SOIL)

    outline(grid, FIELD, FENCE, gap=GATE)

    # Buildings last, so nothing is ever drawn over them.
    for rect in BUILDINGS.values():
        fill(grid, rect, BUILDING)

    if scatter:
        _scatter(grid)
    return grid


# ------------------------------------------------------------- scenery

def _clear_of_everything(grid, x, y):
    """
    May a tree or a bush stand here?

    Only on open grass that is well away from anything the farmer uses:
    two tiles from any building, so the tile he stands on to work is
    never taken, and never touching a path, a plot or the water, so no
    route is ever narrowed by scenery.
    """
    if grid[y][x] != GRASS:
        return False
    for row in range(y - 1, y + 2):
        for col in range(x - 1, x + 2):
            if not (0 <= row < HEIGHT and 0 <= col < WIDTH):
                return False
            if grid[row][col] not in (GRASS, TREE, BUSH):
                return False
    for rect in list(BUILDINGS.values()) + plot_rects():
        bx, by, bw, bh = rect
        if bx - 2 <= x < bx + bw + 2 and by - 2 <= y < by + bh + 2:
            return False
    return True


def _scatter(grid):
    """
    Trees and bushes in the corners the farm does not use.

    Deterministic: a tile's own coordinates decide what grows on it, so
    the map file is the same every time this is run and does not churn
    in git. Nothing is placed where it could block a route; check()
    proves that afterwards rather than trusting it.
    """
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if not _clear_of_everything(grid, x, y):
                continue
            h = ((x * 73856093) ^ (y * 19349663)) >> 3
            if h % 11 == 0:
                grid[y][x] = TREE
            elif h % 7 == 0:
                grid[y][x] = BUSH


# ---------------------------------------------------------- the checks

def walkable_at(grid, x, y):
    if x < 0 or y < 0 or x >= WIDTH or y >= HEIGHT:
        return False
    return LEGEND[grid[y][x]] in WALKABLE


def adjacent_tiles(grid, rect, reach=1):
    """Walkable tiles within reach of the rect, which is where the farmer stands."""
    x, y, w, h = rect
    found = set()
    for row in range(y - reach, y + h + reach):
        for col in range(x - reach, x + w + reach):
            inside = x <= col < x + w and y <= row < y + h
            if inside or not walkable_at(grid, col, row):
                continue
            near_x = x - reach <= col < x + w + reach
            near_y = y - reach <= row < y + h + reach
            if near_x and near_y:
                found.add((col, row))
    return sorted(found)


def reachable(grid, start):
    """Every tile the farmer can walk to from here, four directions only."""
    seen = {tuple(start)}
    queue = collections.deque([tuple(start)])
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
            if (nx, ny) not in seen and walkable_at(grid, nx, ny):
                seen.add((nx, ny))
                queue.append((nx, ny))
    return seen


def check(grid):
    """Refuse to write a map the farmer cannot use."""
    problems = []
    if not walkable_at(grid, START[0], START[1]):
        return ["the farmer's starting tile %s is blocked" % (START,)]
    open_tiles = reachable(grid, START)

    targets = list(BUILDINGS.items())
    targets += [("plot %d" % (i + 1), r) for i, r in enumerate(plot_rects())]
    targets.append(("the pond", [POND_LEFT, POND_TOP,
                                 max(POND_ROWS), len(POND_ROWS)]))
    targets.append(("the market gate", MARKET_GATE))
    for name, rect in targets:
        standing = adjacent_tiles(grid, rect)
        if not standing:
            problems.append("%s has no tile beside it to stand on" % name)
        elif not open_tiles.intersection(standing):
            problems.append("%s cannot be reached on foot" % name)

    for name, rect in BUILDINGS.items():
        for other, second in BUILDINGS.items():
            if name >= other:
                continue
            if _overlap(rect, second):
                problems.append("%s overlaps %s" % (name, other))
    return problems


def _overlap(a, b):
    return (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
            and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])


def layout():
    grid = build_grid()
    problems = check(grid)
    if problems:
        raise SystemExit("map is unusable:\n  " + "\n  ".join(problems))

    zones = collections.OrderedDict()
    for name, rect in BUILDINGS.items():
        zone = collections.OrderedDict()
        zone["rect"] = rect
        if name in LOCKED:
            zone["locked"] = True
        if name in ON_ROAD:
            zone["reached_by"] = "road"
        zones[name] = zone

    zones["market_gate"] = collections.OrderedDict([
        ("rect", MARKET_GATE),
        ("reached_by", "road"),
        ("off_map", True),
    ])

    rects = plot_rects()
    zones["paddies"] = collections.OrderedDict([
        ("rect", [PLOT_COLUMNS[0], PLOT_ROWS[0],
                  PLOT_COLUMNS[-1] + PLOT_SIZE - PLOT_COLUMNS[0],
                  PLOT_ROWS[-1] + PLOT_SIZE - PLOT_ROWS[0]]),
        ("plots", len(rects)),
        ("unlocked_at_start", 6),
    ])

    return collections.OrderedDict([
        ("_readme",
         "Written by tools/make_map.py. The map layout as data, never in "
         "code, so zones can be moved without editing logic. 'tiles' is one "
         "string per row, one character per tile, decoded by 'legend'. "
         "'walkable' lists the terrain the farmer may stand on. 'plot_rects' "
         "places paddy plots 1 to 12 in order, as [x, y, w, h]. Building "
         "rects are the size of the artwork, so the window never squashes "
         "one to fit."),
        ("width", WIDTH),
        ("height", HEIGHT),
        ("start", START),
        ("legend", collections.OrderedDict(sorted(LEGEND.items()))),
        ("walkable", list(WALKABLE)),
        ("tiles", ["".join(row) for row in grid]),
        ("plot_rects", rects),
        ("zones", zones),
    ])


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "data", "map.json")
    data = layout()
    with open(path, "w") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    grid = build_grid()
    open_tiles = reachable(grid, START)
    trees = sum(row.count(TREE) + row.count(BUSH) for row in grid)
    print("wrote %s" % path)
    print("%d by %d, %d walkable tiles reachable from %s, %d trees and bushes"
          % (WIDTH, HEIGHT, len(open_tiles), START, trees))


if __name__ == "__main__":
    main()
