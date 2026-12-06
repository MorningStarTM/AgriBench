"""
Owns: looking a sprite up by name and giving back something drawable.

Sprites are named in assets/manifest.json, which says the sheet, the region
and where the sprite sits on its tile. The rule from the specification: if a
sprite is missing, draw a coloured rectangle with the name on it, so the
game still runs. That rule is kept here rather than at every call site, so
nothing that draws ever has to handle a missing sprite.

Scaled copies are cached, because scaling is the slow part and the window
asks for the same few hundred sprites every frame.
"""

import json
import os

import pygame

from ui import palette

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SpriteBank(object):
    """Every sprite the window can draw, loaded as it is first asked for."""

    def __init__(self, manifest_path=None, scale=3):
        path = manifest_path or os.path.join(ROOT, "assets", "manifest.json")
        self.root = os.path.dirname(path)
        self.scale = scale
        self.missing = set()        # names asked for that the manifest lacks

        with open(path) as handle:
            data = json.load(handle)
        self.tile_size = data.get("tile_size", 16)
        self.sheet_files = data["sheets"]
        self.sprites = data["sprites"]

        self._sheets = {}           # sheet name -> Surface
        self._cut = {}              # (sprite, scale) -> Surface
        self._boxes = {}            # (name, w, h) -> Surface
        self._font = None

    # ------------------------------------------------------------ lookup

    def has(self, name):
        return name in self.sprites

    def get(self, name, scale=None):
        """
        The sprite, scaled, or a labelled box if the manifest has no such
        sprite or its file will not load. Never returns None.
        """
        scale = self.scale if scale is None else scale
        key = (name, scale)
        if key in self._cut:
            return self._cut[key]

        entry = self.sprites.get(name)
        if entry is None:
            self.missing.add(name)
            surface = self.box(name, self.tile_size * scale, self.tile_size * scale)
        else:
            surface = self._cut_sprite(entry, scale, name)
        self._cut[key] = surface
        return surface

    def anchor(self, name):
        """
        "bottom" for sprites taller than a tile, which stand on it, and
        "centre" for icons. Unknown names stand on the tile.
        """
        entry = self.sprites.get(name)
        return entry.get("anchor", "bottom") if entry else "bottom"

    def _cut_sprite(self, entry, scale, name):
        sheet = self._sheet(entry["sheet"])
        if sheet is None:
            self.missing.add(name)
            return self.box(name, entry["w"] * scale, entry["h"] * scale)
        region = pygame.Rect(entry["x"], entry["y"], entry["w"], entry["h"])
        piece = sheet.subsurface(region).copy()
        if scale != 1:
            piece = pygame.transform.scale(
                piece, (entry["w"] * scale, entry["h"] * scale)
            )
        return piece

    def sheets(self, names):
        """
        The named sheets, loaded, with None for any the manifest lacks.

        The ground is drawn from whole tilesets rather than from named
        sprites, so it needs the sheets themselves; everything else here
        goes through get().
        """
        return dict(
            (name, self._sheet(name) if name in self.sheet_files else None)
            for name in names
        )

    def _sheet(self, sheet_name):
        if sheet_name not in self._sheets:
            path = os.path.join(self.root, self.sheet_files[sheet_name])
            try:
                self._sheets[sheet_name] = pygame.image.load(path).convert_alpha()
            except (pygame.error, IOError, KeyError):
                self._sheets[sheet_name] = None
        return self._sheets[sheet_name]

    # ---------------------------------------------------------- fallback

    def box(self, name, width, height):
        """A coloured rectangle with the name on it, for a missing sprite."""
        key = (name, width, height)
        if key in self._boxes:
            return self._boxes[key]

        surface = pygame.Surface((width, height), pygame.SRCALPHA)
        colour = palette.fallback_colour(name)
        surface.fill(colour)
        pygame.draw.rect(surface, palette.TEXT_DIM, surface.get_rect(), 1)

        label = self._label(name, width - 4)
        if label is not None:
            surface.blit(label, (2, max(1, height // 2 - label.get_height() // 2)))
        self._boxes[key] = surface
        return surface

    def _label(self, name, width):
        if width < 16:
            return None
        if self._font is None:
            self._font = pygame.font.SysFont("consolas,menlo,monospace", 11)
        text = name.replace("_", " ")
        label = self._font.render(text, True, palette.TEXT)
        while label.get_width() > width and len(text) > 1:
            text = text[:-1]
            label = self._font.render(text, True, palette.TEXT)
        return label

    def report(self):
        """What the manifest could not give, for the owner to see once."""
        return sorted(self.missing)
