"""
Owns: the tile grid, loaded from the map data file.

The specification keeps the layout in a data file so zones can be moved
without editing logic. This module is the thing that reads that file and
answers the two questions the rest of the engine asks of it: may the farmer
stand here, and where does he stand to reach that zone.

It holds no state that changes during a run. Two worlds on the same config
share nothing through it, so it can never leak one run into another.
"""

import json
import os

_CACHE = {}


class TileMap(object):
    """The tile grid the farmer walks on."""

    def __init__(self, data):
        self.width = data["width"]
        self.height = data["height"]
        self.legend = data["legend"]
        self.tiles = data["tiles"]
        self.zones = data["zones"]
        self.plot_rects = [tuple(r) for r in data["plot_rects"]]
        self.start = tuple(data["start"])
        self._walkable_terrain = set(data["walkable"])

        if len(self.tiles) != self.height:
            raise ValueError("map says %d rows but has %d" % (self.height, len(self.tiles)))
        for y, row in enumerate(self.tiles):
            if len(row) != self.width:
                raise ValueError("map row %d is %d wide, expected %d"
                                 % (y, len(row), self.width))

        # One lookup per tile, built once, because pathfinding asks often.
        self._open = [
            [self.legend[char] in self._walkable_terrain for char in row]
            for row in self.tiles
        ]

    # ------------------------------------------------------------- the grid

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def terrain(self, x, y):
        """The name of the terrain on this tile, or None off the map."""
        if not self.in_bounds(x, y):
            return None
        return self.legend[self.tiles[y][x]]

    def walkable(self, x, y):
        """True if the farmer may stand here."""
        if not self.in_bounds(x, y):
            return False
        return self._open[y][x]

    def neighbours(self, x, y):
        """
        The four tiles the farmer can step to, always in this order.

        The order is fixed because it decides which of two equally short
        routes A star returns, and a run must be reproducible.
        """
        out = []
        for nx, ny in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
            if self.walkable(nx, ny):
                out.append((nx, ny))
        return out

    # ----------------------------------------------------------- the places

    def rect_of(self, zone):
        """The rect of a named zone, or None if the map has no such zone."""
        entry = self.zones.get(zone)
        if entry is None:
            return None
        return tuple(entry["rect"])

    def plot_rect(self, plot_id):
        """The rect of paddy plot 1 to 12, or None."""
        if 1 <= plot_id <= len(self.plot_rects):
            return self.plot_rects[plot_id - 1]
        return None

    def standing_tiles(self, rect, reach=1):
        """
        Every walkable tile the farmer can act from, sorted.

        Interaction range is 1 tile by default: the farmer must stand beside
        the target, not on it. Sorted so the goal set is always the same.
        """
        if rect is None:
            return []
        x, y, w, h = rect
        found = set()
        for row in range(y - reach, y + h + reach):
            for col in range(x - reach, x + w + reach):
                if x <= col < x + w and y <= row < y + h:
                    continue
                if self.walkable(col, row):
                    found.add((col, row))
        return sorted(found)

    def zone_names(self):
        return sorted(self.zones)

    def __repr__(self):
        return "<TileMap %dx%d %d zones>" % (self.width, self.height, len(self.zones))


def load_map(cfg):
    """
    Read the map named in the config, once per file.

    The grid never changes during a run, so the parsed map is shared. Each
    World gets the same read only object rather than parsing the file again.
    """
    path = cfg["map"]["layout_file"]
    if not os.path.isabs(path):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, path)
    key = os.path.normcase(path)
    if key not in _CACHE:
        with open(path) as handle:
            _CACHE[key] = TileMap(json.load(handle))
    grid = _CACHE[key]
    if grid.width != cfg["map"]["width"] or grid.height != cfg["map"]["height"]:
        raise ValueError(
            "config expects a %dx%d map but %s is %dx%d"
            % (cfg["map"]["width"], cfg["map"]["height"], path, grid.width, grid.height)
        )
    return grid
