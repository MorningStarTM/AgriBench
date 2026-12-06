"""
Owns: turning the map's letters into drawn ground.

The map is a grid of letters: grass, path, road, water, soil. Drawn one
flat colour per letter it reads as a spreadsheet. Drawn with the packs'
own tiles it reads as a farm, and the difference is entirely in the
edges: where dirt meets grass there has to be a rounded, shaded border,
or the eye sees squares.

The packs give those borders as a three by three block. Read it like
this, with the material inside and whatever it lies on outside:

      0   1   2        3   4
    +---+---+---+    +---+---+
  0 | TL| T | TR|    |iTL|iTR|      the nine edge pieces, and
  1 | L | C | R |    |   |   |      the four inner corners, for
  2 | BL| B | BR|    |iBL|iBR|      where two patches meet diagonally
    +---+---+---+    +---+---+

A tile cannot be chosen whole, because its four corners can each need a
different piece: a tile with grass only to its north-west needs an inner
corner there and plain fill everywhere else. So each tile is built from
four eight by eight quarters, and each quarter is chosen from the three
neighbours that touch it. That is the whole trick, and it gives every
one of the sixteen cases from a block of thirteen tiles.

Everything here is deterministic. Which blade of grass goes on which
tile comes from the tile's own coordinates, so the same map always draws
the same way, in this process and on a server.

Nothing here reads the world. The ground does not change during a run,
so the layer is built once and blitted from then on.
"""

import pygame

QUAD = 8            # a tile is four of these
TILE = 16


class Tileset(object):
    """A sheet of 16 by 16 tiles, cut on demand."""

    def __init__(self, surface, tile=TILE):
        self.surface = surface
        self.tile = tile

    def at(self, col, row):
        return self.surface.subsurface(
            pygame.Rect(col * self.tile, row * self.tile, self.tile, self.tile)
        )

    def quad(self, col, row, qx, qy):
        """One quarter of a tile: qx and qy are 0 for left/top, 1 for right/bottom."""
        return self.surface.subsurface(pygame.Rect(
            col * self.tile + qx * QUAD, row * self.tile + qy * QUAD, QUAD, QUAD
        ))


class Blob(object):
    """
    One material's edge block, able to answer for any arrangement.

    col and row are where the three by three starts on the sheet. inner
    is where the two by three of inner corners starts, or None for a
    block that has none, in which case a diagonal gap is simply filled
    and the join is square. The packs' dirt and water have inner
    corners; their stone paving does not.
    """

    def __init__(self, tileset, col, row, inner=None):
        self.sheet = tileset
        self.col = col
        self.row = row
        self.inner = inner

    def quad(self, qx, qy, side, down, corner):
        """
        The quarter to draw, given what its three neighbours are.

        side is the tile left or right of this one, down is the one above
        or below, corner is the one diagonally between them. True means
        the same material, so the quarter can run into it.
        """
        if side and down:
            if corner or self.inner is None:
                return self.sheet.quad(self.col + 1, self.row + 1, qx, qy)
            return self.sheet.quad(self.inner[0] + qx,
                                   self.inner[1] + (0 if qy == 0 else 2), qx, qy)
        if side:
            # Open to the side, cut off above or below: a horizontal edge.
            return self.sheet.quad(self.col + 1,
                                   self.row + (0 if qy == 0 else 2), qx, qy)
        if down:
            return self.sheet.quad(self.col + (0 if qx == 0 else 2),
                                   self.row + 1, qx, qy)
        return self.sheet.quad(self.col + (0 if qx == 0 else 2),
                               self.row + (0 if qy == 0 else 2), qx, qy)

    def draw(self, target, x, y, same):
        """
        Draw one tile of this material at pixel x, y.

        same(dx, dy) answers whether the neighbour that many tiles away
        is the same material.
        """
        for qy in (0, 1):
            dy = -1 if qy == 0 else 1
            for qx in (0, 1):
                dx = -1 if qx == 0 else 1
                target.blit(
                    self.quad(qx, qy, same(dx, 0), same(0, dy), same(dx, dy)),
                    (x + qx * QUAD, y + qy * QUAD),
                )


# Where each material's block sits on the summer terrain sheet. Found by
# eye, once, from the sheet itself; see tools/show_sheet.py.
TERRAIN_BLOCKS = {
    "path":  {"sheet": "vr_terrain", "at": (0, 2), "inner": (3, 2)},
    "water": {"sheet": "vr_terrain", "at": (0, 8), "inner": (3, 8)},
    "road":  {"sheet": "vr_terrain", "at": (11, 0), "inner": None},
    "soil_empty": {"sheet": "gen_soil", "at": (0, 0), "inner": (3, 0)},
}

# Scenery, all from the details sheet, as (column, row) on it. Trees are
# three tiles wide and three tall with the trunk at the bottom middle.
TREES = ((5, 6), (5, 6), (5, 6), (5, 9), (5, 9), (1, 6), (9, 6))
UNDERGROWTH = ((0, 4), (3, 4), (1, 4), (2, 4), (4, 4), (0, 5), (1, 5), (4, 5))
FLOWERS = ((0, 6), (0, 7), (4, 6), (4, 7), (8, 6), (8, 7), (8, 8))

# Fence pieces: a rail with a post at its left end, in the middle, at its
# right end, and the three parts of a run going down the screen.
RAIL_LEFT, RAIL_MID, RAIL_RIGHT = (9, 3), (10, 3), (11, 3)
POST_TOP, POST_MID, POST_END = (8, 0), (8, 1), (8, 2)


def sheet_names():
    """Which sheets the ground needs, for the caller to load."""
    names = set(["vr_terrain", "vr_details"])
    for where in TERRAIN_BLOCKS.values():
        names.add(where["sheet"])
    return sorted(names)


# Grass is the ground everything else lies on, so it is laid down whole
# rather than edged. Mostly plain, with the odd tuft, because a field of
# identical tiles reads as graph paper.
GRASS = ((0, 1), (1, 1), (0, 1), (1, 1), (0, 1), (1, 1), (2, 1), (1, 0), (2, 0))

# What the ground under a tile is, where the tile itself is not ground:
# a building stands on dirt, a fence in the grass.
UNDER = {"building": "path", "fence": "grass"}


def _variant(x, y, count):
    """
    Which variant this tile gets: a hash of where it is.

    Not random: the same tile always gets the same blade of grass, in
    every process, so two windows on the same farm look the same.
    """
    h = (x * 73856093) ^ (y * 19349663)
    return (h >> 4) % count


class Ground(object):
    """The map's ground, drawn once into one surface."""

    def __init__(self, grid, sheets):
        """
        sheets maps a sheet name to a loaded Surface. A name that is
        missing, or a sheet that would not load, leaves that material to
        be filled with flat colour by the caller, which is the
        specification's fallback and keeps the window running.
        """
        self.grid = grid
        self.blobs = {}
        self.grass = None

        terrain = sheets.get("vr_terrain")
        if terrain is not None:
            self.grass = Tileset(terrain)
        details = sheets.get("vr_details")
        self.details = Tileset(details) if details is not None else None
        for name, where in TERRAIN_BLOCKS.items():
            sheet = sheets.get(where["sheet"])
            if sheet is None:
                continue
            at = where["at"]
            self.blobs[name] = Blob(Tileset(sheet), at[0], at[1],
                                    where.get("inner"))

    def ready(self):
        """Can real tiles be drawn, or must the caller fall back to colour?"""
        return self.grass is not None and "path" in self.blobs

    def render(self):
        """The whole map's ground at one pixel per pixel, ready to scale."""
        grid = self.grid
        surface = pygame.Surface((grid.width * TILE, grid.height * TILE))

        for y in range(grid.height):
            for x in range(grid.width):
                col, row = GRASS[_variant(x, y, len(GRASS))]
                surface.blit(self.grass.at(col, row), (x * TILE, y * TILE))

        # Everything else goes over the grass, each material on its own
        # pass so a material always edges against what is already there.
        for name in ("path", "road", "water", "soil_empty"):
            blob = self.blobs.get(name)
            if blob is None:
                continue
            for y in range(grid.height):
                for x in range(grid.width):
                    if self._material(x, y) != name:
                        continue
                    blob.draw(surface, x * TILE, y * TILE,
                              _neighbours(self._material, x, y, name))

        if self.details is not None:
            self._flowers(surface)
            self._fences(surface)
            self._scenery(surface)
        return surface

    # ---------------------------------------------------------- scenery

    def _flowers(self, surface):
        """
        A few flowers in the grass.

        Only on grass with grass all round it, so a flower never sits
        half under a wall, and never near a path, where it would look
        like something the farmer was supposed to pick.
        """
        grid = self.grid
        for y in range(grid.height):
            for x in range(grid.width):
                if self._material(x, y) != "grass":
                    continue
                if _variant(x + 7, y + 13, 23) != 0:
                    continue
                if any(self._material(x + dx, y + dy) != "grass"
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    continue
                col, row = FLOWERS[_variant(x, y + 1, len(FLOWERS))]
                surface.blit(self.details.at(col, row), (x * TILE, y * TILE))

    def _fences(self, surface):
        """
        The post and rail round the paddy field.

        A tile with a fence beside it gets a rail running that way; the
        ends and corners get a post, so the run reads as a fence rather
        than as a dashed line.
        """
        grid = self.grid
        for y in range(grid.height):
            for x in range(grid.width):
                if grid.terrain(x, y) != "fence":
                    continue
                left = self._is_fence(x - 1, y)
                right = self._is_fence(x + 1, y)
                up = self._is_fence(x, y - 1)
                down = self._is_fence(x, y + 1)
                at = (x * TILE, y * TILE)
                if left or right:
                    if not left:
                        piece = RAIL_LEFT
                    elif not right:
                        piece = RAIL_RIGHT
                    else:
                        piece = RAIL_MID
                    surface.blit(self.details.at(*piece), at)
                if up or down:
                    if not up:
                        piece = POST_TOP
                    elif not down:
                        piece = POST_END
                    else:
                        piece = POST_MID
                    surface.blit(self.details.at(*piece), at)

    def _is_fence(self, x, y):
        grid = self.grid
        if not (0 <= x < grid.width and 0 <= y < grid.height):
            return False
        return grid.terrain(x, y) == "fence"

    def _scenery(self, surface):
        """
        The trees and bushes the map says are there.

        A tree is three tiles across, so one is not drawn on every tree
        tile: the first tile of each little group gets the tree and the
        rest get undergrowth under it. That turns a block of tree tiles
        into a hedgerow instead of a wall of identical trunks.
        """
        grid = self.grid
        taken = set()
        trees = []
        for y in range(grid.height):
            for x in range(grid.width):
                if grid.terrain(x, y) not in ("tree", "bush"):
                    continue
                if grid.terrain(x, y) == "bush" or _near(taken, x, y):
                    col, row = UNDERGROWTH[_variant(x, y, len(UNDERGROWTH))]
                    surface.blit(self.details.at(col, row), (x * TILE, y * TILE))
                    continue
                taken.add((x, y))
                trees.append((x, y))

        # Trees last and from the back forwards, so a nearer tree laps
        # over the one behind it the way it would if you were standing in
        # the field.
        for x, y in sorted(trees, key=lambda t: (t[1], t[0])):
            col, row = TREES[_variant(x, y, len(TREES))]
            canopy = self.details.surface.subsurface(
                pygame.Rect(col * TILE, row * TILE, TILE * 3, TILE * 3))
            surface.blit(canopy, ((x - 1) * TILE, (y - 2) * TILE))

    def _material(self, x, y):
        """
        What this tile is made of, for the purpose of drawing.

        Off the edge of the map counts as whatever the nearest tile is,
        so a path that runs to the border is not given an edge it would
        not have if the map carried on.
        """
        grid = self.grid
        x = max(0, min(x, grid.width - 1))
        y = max(0, min(y, grid.height - 1))
        name = grid.terrain(x, y)
        return UNDER.get(name, name)


def _near(taken, x, y):
    """Is there already a tree within one tile of here?"""
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if (x + dx, y + dy) in taken:
                return True
    return False


def _neighbours(material, x, y, name):
    """A same(dx, dy) function for one tile, as Blob.draw wants it."""
    def same(dx, dy):
        return material(x + dx, y + dy) == name
    return same
