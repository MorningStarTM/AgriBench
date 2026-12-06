"""
Owns: drawing the map, the buildings, the crops and the farmer.

Everything here reads one dict, the admin observation, plus the tile grid,
which never changes during a run and is read from the same data file the
engine reads. Nothing here changes state, which is the rule the
specification sets for the window, and nothing here touches a world, so
the same drawing serves a game in this process and a game on a server.

The terrain never changes during a run, so it is drawn once into a single
surface and blitted from then on. Only the things that move are redrawn
every frame.

The ground itself is autotiled from the sprite packs by ui/tiles.py, which
is what makes dirt meet grass with a shaded border rather than a straight
line. If the packs are missing the window still runs: the ground falls
back to flat colour, which is the specification's rule.
"""

import pygame

from ui import palette, tiles

# Which sprite stands for which zone. A zone with no entry, or an entry the
# manifest does not know, is drawn as a labelled box instead.
ZONE_SPRITE = {
    "bank": "bank",
    "silo": "silo",
    "barn": "barn",
    "broiler_house": "broiler_house",
    "hen_coop": "hen_coop",
    "goat_shed": "goat_shed",
    "cow_shed": "cow_shed",
    "vehicle_shed": "shed_brown",
    # These three have no artwork anywhere free. tools/make_buildings.py
    # recolours them from buildings the pack does have, which is better
    # than the specification's labelled box and honest about where the
    # shapes came from: see assets/CREDITS.md.
    "cold_room": "cold_room",
    "bakery": "bakery",
    "dairy": "dairy",
}

class MapView(object):
    """The map, drawn into a rectangle of the window."""

    def __init__(self, grid, sprites, rect, scale=3):
        self.grid = grid
        self.state = {}
        self.sprites = sprites
        self.rect = pygame.Rect(rect)
        self.scale = scale
        self.tile = sprites.tile_size * scale
        self.camera = [0, 0]
        self._terrain = None
        self.follow = True
        self.cfg_limit = 20     # animals drawn per pen before a count badge
        # Only for the market sign. None when pygame has no fonts, which
        # is a headless test, and the sign simply goes unlabelled.
        try:
            self.sign_font = pygame.font.SysFont("consolas,menlo,monospace", 10)
        except Exception:
            self.sign_font = None
        # Whether the last zoom came from "fit the whole map". If it did,
        # resizing the window should fit it again rather than leave the
        # map at a scale that was chosen for the old shape.
        self.scale_was_fitted = False

    # ------------------------------------------------------------- camera

    def map_size(self):
        return (self.grid.width * self.tile, self.grid.height * self.tile)

    def centre_on(self, tile_x, tile_y):
        width, height = self.map_size()
        self.camera[0] = int(tile_x * self.tile + self.tile // 2 - self.rect.width // 2)
        self.camera[1] = int(tile_y * self.tile + self.tile // 2 - self.rect.height // 2)
        self.camera[0] = max(0, min(self.camera[0], max(0, width - self.rect.width)))
        self.camera[1] = max(0, min(self.camera[1], max(0, height - self.rect.height)))

    def pan(self, dx, dy):
        self.follow = False
        width, height = self.map_size()
        self.camera[0] = max(0, min(self.camera[0] + dx, max(0, width - self.rect.width)))
        self.camera[1] = max(0, min(self.camera[1] + dy, max(0, height - self.rect.height)))

    def fit(self):
        """Zoom out until the whole map is on screen, for an overview."""
        grid = self.grid
        tile = self.sprites.tile_size
        scale = min(self.rect.width // (grid.width * tile),
                    self.rect.height // (grid.height * tile))
        self.set_scale(max(1, scale))
        self.scale_was_fitted = True
        self.follow = False
        self.camera = [0, 0]

    def set_scale(self, scale):
        self.scale_was_fitted = False
        self.scale = max(1, min(6, int(scale)))
        self.tile = self.sprites.tile_size * self.scale
        self._terrain = None

    def tile_at(self, screen_pos):
        """
        Which map tile the mouse is over, or None.

        None for a point outside the map area of the window as well as for
        one past the edge of the map, so a click on a panel can never be
        read as a click on a tile the camera happens to be scrolled over.
        """
        if not self.rect.collidepoint(screen_pos):
            return None
        x = screen_pos[0] - self.rect.x + self.camera[0]
        y = screen_pos[1] - self.rect.y + self.camera[1]
        if x < 0 or y < 0:
            return None
        tile = (x // self.tile, y // self.tile)
        if tile[0] >= self.grid.width or tile[1] >= self.grid.height:
            return None
        return (int(tile[0]), int(tile[1]))

    def to_screen(self, tile_x, tile_y):
        return (self.rect.x + tile_x * self.tile - self.camera[0],
                self.rect.y + tile_y * self.tile - self.camera[1])

    # ------------------------------------------------------------ drawing

    def draw(self, surface, state, selection=None):
        self.state = state or {}
        farmer = self.state.get("farmer")
        if self.follow and farmer:
            self.centre_on(farmer["pos"][0], farmer["pos"][1])
        clip = surface.get_clip()
        surface.set_clip(self.rect)
        surface.fill(palette.BACKGROUND, self.rect)

        surface.blit(self._terrain_layer(), self.rect.topleft,
                     pygame.Rect(self.camera[0], self.camera[1],
                                 self.rect.width, self.rect.height))
        self._draw_zones(surface)
        self._draw_plots(surface)
        self._draw_animals(surface)
        if farmer:
            self._draw_farmer(surface, farmer)
        self._draw_badges(surface)
        if selection is not None:
            self._draw_selection(surface, selection)

        surface.set_clip(clip)

    def _terrain_layer(self):
        """
        The ground, drawn once.

        Built at the tiles' own size and scaled up in one go, so the
        pixels stay square however far the camera is zoomed in.
        """
        if self._terrain is not None:
            return self._terrain
        width, height = self.map_size()
        ground = tiles.Ground(self.grid, self.sprites.sheets(tiles.sheet_names()))
        if ground.ready():
            layer = pygame.transform.scale(ground.render(), (width, height))
        else:
            layer = self._flat_terrain(width, height)
        self._terrain = layer
        return layer

    def _flat_terrain(self, width, height):
        """One colour per letter: what is drawn when the packs are absent."""
        grid = self.grid
        layer = pygame.Surface((width, height))
        for y in range(grid.height):
            for x in range(grid.width):
                colour = palette.TERRAIN.get(grid.terrain(x, y), palette.BACKGROUND)
                layer.fill(colour, (x * self.tile, y * self.tile, self.tile, self.tile))
        return layer

    def _draw_zones(self, surface):
        grid = self.grid
        for name in grid.zone_names():
            if name == "paddies":
                continue
            if name == "market_gate":
                self._draw_gate(surface, grid.rect_of(name))
                continue
            rect = grid.rect_of(name)
            box = pygame.Rect(self.to_screen(rect[0], rect[1]),
                              (rect[2] * self.tile, rect[3] * self.tile))
            if not box.colliderect(self.rect):
                continue
            sprite_name = ZONE_SPRITE.get(name)
            if sprite_name and self.sprites.has(sprite_name):
                # Scaled to the rect the map gives it, so a building never
                # covers its neighbour whatever the sprite's own shape.
                art = pygame.transform.scale(
                    self.sprites.get(sprite_name, 1), box.size
                )
            else:
                art = self.sprites.box(name, box.width, box.height)
            surface.blit(art, box.topleft)

    def _draw_gate(self, surface, rect):
        """
        The way out to the market, which is not on this map.

        A labelled box here would sit on the road like a crate. A sign
        beside the road says the same thing and leaves the road looking
        like a road, which matters because this is where the vehicle
        goes and the player needs to recognise it.
        """
        if rect is None:
            return
        box = pygame.Rect(self.to_screen(rect[0], rect[1]),
                          (rect[2] * self.tile, rect[3] * self.tile))
        if not box.colliderect(self.rect):
            return

        board = pygame.Rect(0, 0, max(28, int(self.tile * 2.4)),
                            max(11, int(self.tile * 0.8)))
        board.center = (box.centerx, box.bottom - board.height // 2)
        post = pygame.Rect(0, 0, max(2, self.tile // 6), self.tile)
        post.midtop = (board.centerx, board.bottom - 2)

        pygame.draw.rect(surface, palette.SIGN_POST, post)
        pygame.draw.rect(surface, palette.SIGN_BOARD, board, border_radius=2)
        pygame.draw.rect(surface, palette.SIGN_EDGE, board, 1, border_radius=2)
        if board.width >= 34 and self.sign_font is not None:
            label = self.sign_font.render("MARKET", True, palette.SIGN_TEXT)
            surface.blit(label, (board.centerx - label.get_width() // 2,
                                 board.centery - label.get_height() // 2))

    def _draw_plots(self, surface):
        grid = self.grid
        for plot in self.state.get("plots", []):
            rect = grid.plot_rect(plot["id"])
            if rect is None:
                continue
            box = pygame.Rect(self.to_screen(rect[0], rect[1]),
                              (rect[2] * self.tile, rect[3] * self.tile))
            if not box.colliderect(self.rect):
                continue

            # The earth itself is part of the ground layer and is already
            # drawn. A plot the farmer has not bought yet is greyed back
            # so it reads as not his, and a plot left standing too long
            # gets a dry wash over it. Nothing else is tinted: a field
            # should look like a field, not like a status light.
            if not plot.get("unlocked", True):
                self._wash(surface, box, palette.LOCKED_WASH)
            elif plot.get("state") == "overripe":
                self._wash(surface, box, palette.OVERRIPE_WASH)

            name = self._crop_sprite(plot)
            if name:
                art = self.sprites.get(name, self.scale)
                # One plant per tile of the plot, standing on the tile.
                for row in range(rect[3]):
                    for col in range(rect[2]):
                        x, y = self.to_screen(rect[0] + col, rect[1] + row)
                        surface.blit(art, (x, y + self.tile - art.get_height()))

    def _wash(self, surface, box, colour):
        """A translucent sheet over a plot, for a state the crop cannot show."""
        sheet = pygame.Surface(box.size, pygame.SRCALPHA)
        sheet.fill(colour)
        surface.blit(sheet, box.topleft)

    def _crop_sprite(self, plot):
        """
        The sprite name for what is growing here.

        The engine works out the stage and puts it in the observation, so
        the window and the inspector can never disagree about what the
        farmer is looking at.
        """
        if not plot.get("unlocked", True) or not plot.get("crop"):
            return None
        stage = plot.get("stage")
        if stage is None:
            return None
        if isinstance(stage, int):
            return "%s_stage%d" % (plot["crop"], stage)
        return "%s_%s" % (plot["crop"], stage)

    def _draw_animals(self, surface):
        """
        The animals standing in their pens.

        One sprite per animal up to the limit in the config, then a count
        badge instead, because a hundred broilers drawn one by one is a
        smear rather than a picture.

        They stand in the yard, which is the doorway row of the pen and
        the rows in front of it, never further up: a building's rect is
        the whole building, and an animal drawn in the middle of one is
        an animal standing on the wall.
        """
        grid = self.grid
        for name, pen in sorted((self.state.get("pens") or {}).items()):
            if not pen.get("built") or not pen.get("count"):
                continue
            rect = grid.rect_of(name)
            if rect is None:
                continue
            art = self.sprites.get("%s_down_idle" % _pen_sprite(pen["animal"]),
                                   self.scale)
            across = max(1, rect[2])
            shown = min(pen["count"], self.cfg_limit, across * YARD_ROWS)
            doorway = rect[1] + rect[3] - 1
            for i in range(shown):
                x, y = self.to_screen(rect[0] + i % across, doorway + i // across)
                surface.blit(art, (x, y + self.tile - art.get_height()))
            if pen["count"] > shown:
                self._count_badge(surface, rect, pen["count"], shown, across)

    def _count_badge(self, surface, rect, count, shown, across):
        """How many animals are really in there, when too many to draw."""
        label = self.sprites._label("x%d" % count, 60)
        if label is None:
            return
        rows = max(0, (shown - 1) // max(1, across))
        x, y = self.to_screen(rect[0], rect[1] + rect[3] - 1 + rows)
        box = pygame.Rect(x + 2, y + self.tile - label.get_height() - 2,
                          label.get_width() + 4, label.get_height() + 2)
        if not box.colliderect(self.rect):
            return
        surface.fill(palette.PANEL, box)
        surface.blit(label, (box.x + 2, box.y + 1))

    def _draw_farmer(self, surface, farmer):
        x, y = self.to_screen(farmer["pos"][0], farmer["pos"][1])
        route = farmer.get("route") or []
        name = "farmer_%s_%s" % (farmer.get("facing", "down"),
                                 "walk" if route else "idle")
        art = self.sprites.get(name, self.scale)
        surface.blit(art, (x, y + self.tile - art.get_height()))

        # The route ahead, so the owner can see where the farmer is going.
        if route:
            for tile in route:
                tx, ty = self.to_screen(tile[0], tile[1])
                dot = pygame.Rect(0, 0, max(2, self.tile // 6), max(2, self.tile // 6))
                dot.center = (tx + self.tile // 2, ty + self.tile // 2)
                surface.fill(palette.HIGHLIGHT, dot)

    def _draw_badges(self, surface):
        """
        A red badge on anything that needs attention.

        The specification's list: overripe plots, empty feeders, dirty
        pens, full storage and overdue loans. The owner should be able to
        find the problem without reading a single panel.
        """
        grid = self.grid
        for plot in self.state.get("plots", []):
            if plot.get("state") == "overripe":
                rect = grid.plot_rect(plot["id"])
                if rect:
                    self._badge(surface, rect)

        for name, pen in (self.state.get("pens") or {}).items():
            if not pen.get("built") or not pen.get("count"):
                continue
            if pen["feeder_days_left"] < 1 or pen["cleanliness"] < 50 \
                    or pen.get("waiting_to_collect"):
                self._badge(surface, grid.rect_of(name))

        for name, shed in (self.state.get("storage") or {}).items():
            if shed.get("owned") and shed["cap"] and shed["used"] >= shed["cap"]:
                self._badge(surface, grid.rect_of(name))

        for name, plant in (self.state.get("processing") or {}).items():
            if plant.get("built") and plant.get("waiting_to_collect"):
                self._badge(surface, grid.rect_of(name))

        bank = self.state.get("bank") or {}
        if bank.get("overdue") or any(r.get("status") == "pending"
                                      for r in bank.get("requests", [])):
            self._badge(surface, grid.rect_of("bank"))

    def _badge(self, surface, rect):
        if rect is None:
            return
        x, y = self.to_screen(rect[0] + rect[2] - 1, rect[1])
        size = max(4, self.tile // 3)
        spot = pygame.Rect(x + self.tile - size - 1, y + 1, size, size)
        if spot.colliderect(self.rect):
            pygame.draw.rect(surface, palette.BAD, spot)
            pygame.draw.rect(surface, palette.TEXT, spot, 1)

    def _draw_selection(self, surface, tile):
        x, y = self.to_screen(tile[0], tile[1])
        pygame.draw.rect(surface, palette.HIGHLIGHT,
                         (x, y, self.tile, self.tile), max(1, self.scale // 2))


def _pen_sprite(kind):
    """Which character sheet stands for this animal."""
    return {"broiler": "broiler", "hen": "hen", "goat": "goat", "cow": "cow"}.get(
        kind, kind
    )


BADGE_SIZE = 6

# How many rows of animals stand in front of a pen before the rest become
# a count. Three keeps a full coop inside the yard instead of spilling
# across the path to whatever is below it.
YARD_ROWS = 3
