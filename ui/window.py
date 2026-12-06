"""
Owns: the window, its input and the loan inbox.

The window is a viewer. It reads an observation from a source and draws
it. The only two things it ever changes are the clock and a loan
decision, which are exactly the two the specification allows the owner.

The source may be a server in this process or one across the network. The
window cannot tell, because both answer the same admin observation.

Controls
  space          pause and resume
  [ and ]        slower and faster
  1 2 3 4        set the speed directly
  0              zoom out until the whole map fits
  f              follow the farmer, or stop following
  arrows or WASD pan the map
  - and =        zoom out and in
  F11            fill the screen, or go back to a window
  i              switch between the inspector and the loan inbox
  click          inspect what is under the mouse
  F12            save a screenshot
  escape or q    quit

In the loan inbox
  a              approve as asked
  f              approve what the formula allows
  h              approve half of what was asked
  r              reject
  tab            the next waiting request
"""

import os
import time

import pygame

from engine.config import load_config
from engine.gridmap import load_map
from ui import palette, panels, view
from ui.assets import SpriteBank

def _screen_size(ui):
    """
    How big to open: what the config says, or what fits this screen.

    Zero for either means fit, which is what it ships as, because the
    machine that runs this is not the machine it was written on.
    """
    width = int(ui.get("window_width") or 0)
    height = int(ui.get("window_height") or 0)
    if width and height:
        return (width, height)
    margin = int(ui.get("window_margin", 90))
    try:
        info = pygame.display.Info()
        screen_w, screen_h = info.current_w, info.current_h
    except pygame.error:            # no video system: nothing to fit to
        screen_w, screen_h = 0, 0
    screen_w = screen_w if screen_w > 0 else 1280
    screen_h = screen_h if screen_h > 0 else 800
    return (max(960, screen_w - margin), max(600, screen_h - margin))


TOP_BAR = 52
STRIP = 46
# The vehicle's trip to market. The market is not on the map, so this
# strip is the only place the trip can be seen at all.
DISPATCH = 40
SIDE = 300

# The speeds the keys 1 to 4 choose, in seconds of real time per tick.
PRESETS = (7.5, 1.0, 0.1, 0.0)

INSPECTOR = "inspector"
INBOX = "inbox"


class Window(object):
    """The admin window: watches a server, changes only the clock and loans."""

    def __init__(self, source, cfg=None, size=None, title="AgriBench",
                 refresh=0.1):
        pygame.init()
        pygame.display.set_caption(title)
        self.cfg = cfg or load_config()
        self.fullscreen = bool(self.cfg["ui"].get("fullscreen"))
        self.windowed_size = size or _screen_size(self.cfg["ui"])
        self.screen = self._open(self.windowed_size)
        size = self.screen.get_size()

        self.source = source
        self.grid = load_map(self.cfg)
        self.running = True
        self.selection = None
        self.message = ""
        self.panel = INSPECTOR
        self.chosen_request = 0
        self.scroll = 0
        self.refresh = refresh
        self._last_poll = 0.0

        self.text = panels.Text()
        self.sprites = SpriteBank(scale=self.cfg["map"]["scale"])
        self.pygame_clock = pygame.time.Clock()

        self.state = {}
        self.requests = []
        self.clock_state = {}
        self.poll(force=True)

        self.map_view = view.MapView(
            self.grid, self.sprites, self._map_rect(size), self.cfg["map"]["scale"]
        )
        self.map_view.cfg_limit = self.cfg["ui"]["max_animal_sprites_per_pen"]
        farmer = self.state.get("farmer")
        if farmer:
            self.map_view.centre_on(farmer["pos"][0], farmer["pos"][1])

    def _map_rect(self, size):
        return pygame.Rect(0, TOP_BAR + DISPATCH, size[0] - SIDE,
                           size[1] - TOP_BAR - DISPATCH - STRIP)

    def _open(self, size):
        """
        Open the display at this size, windowed or filling the screen.

        Resizable unless the config says otherwise, so the owner can drag
        the window to whatever suits the screen it ended up on.
        """
        if self.fullscreen:
            return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)

        current = pygame.display.get_surface()
        if current is not None and current.get_flags() & pygame.FULLSCREEN:
            # Coming back from fullscreen, SDL keeps the fullscreen size
            # if the mode it is given is resizable. Dropping to a plain
            # mode first lets the window go back to the size it was.
            pygame.display.set_mode(size)

        flags = pygame.RESIZABLE if self.cfg["ui"].get("resizable", True) else 0
        return pygame.display.set_mode(size, flags)

    def resize(self, size):
        """Take a new window size and give the map whatever is left over."""
        self.screen = self._open(size)
        self.map_view.rect = self._map_rect(self.screen.get_size())
        if self.map_view.scale_was_fitted:
            self.map_view.fit()

    def toggle_fullscreen(self):
        if not self.fullscreen:
            self.windowed_size = self.screen.get_size()
        self.fullscreen = not self.fullscreen
        self.resize(self.windowed_size)

    # --------------------------------------------------------------- loop

    def run(self, until_tick=None, frames=None):
        """Watch until the window is closed, or until this tick is reached."""
        drawn = 0
        while self.running:
            self.pygame_clock.tick(self.cfg["ui"]["fps"])
            self.handle_events()
            self.poll()
            self.draw()
            drawn += 1
            if until_tick is not None and self.tick() >= until_tick:
                self.running = False
            if frames is not None and drawn >= frames:
                break
        if self.running:
            # Out of frames, not out of window. The caller is driving this
            # one frame at a time and will be back, so the display has to
            # stay up. Only a window that is really finished tears it down.
            return self.state
        pygame.quit()
        return self.state

    def poll(self, force=False):
        """
        Ask the source for the state, no more often than the refresh rate.

        The window redraws at 60 frames a second however fast the sim
        runs, but there is no point asking a server sixty times a second
        for a world that moves once every seven and a half.
        """
        now = time.time()
        if not force and now - self._last_poll < self.refresh:
            return
        self._last_poll = now
        self.state = self.source.observe() or self.state
        self.clock_state = self.source.state() or {}
        self.requests = (self.state.get("bank") or {}).get("requests") or []
        if self.panel == INSPECTOR:
            note = panels.latest_note(self.state)
            if note:
                self.message = note

    def tick(self):
        return self.state.get("time", {}).get("tick", 0)

    # -------------------------------------------------------------- input

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                self.on_key(event)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.on_click(event.pos)
            elif event.type == pygame.VIDEORESIZE and not self.fullscreen:
                self.windowed_size = event.size
                self.resize(event.size)

        held = pygame.key.get_pressed()
        step = self.map_view.tile
        dx = (held[pygame.K_RIGHT] or held[pygame.K_d]) - \
             (held[pygame.K_LEFT] or held[pygame.K_a])
        dy = (held[pygame.K_DOWN] or held[pygame.K_s]) - \
             (held[pygame.K_UP] or held[pygame.K_w])
        if dx or dy:
            self.map_view.pan(dx * step, dy * step)

    def on_key(self, event):
        key = event.key
        if self.panel == INBOX and self.on_inbox_key(key):
            return

        if key in (pygame.K_ESCAPE, pygame.K_q):
            self.running = False
        elif key == pygame.K_SPACE:
            self.set_clock(paused=not self.clock_state.get("paused", False))
        elif key == pygame.K_LEFTBRACKET:
            self.set_clock(seconds_per_tick=max(0.01, self._speed() * 2))
        elif key == pygame.K_RIGHTBRACKET:
            self.set_clock(seconds_per_tick=self._speed() / 2.0)
        elif pygame.K_1 <= key <= pygame.K_4:
            self.set_clock(seconds_per_tick=PRESETS[key - pygame.K_1])
        elif key == pygame.K_0:
            self.map_view.fit()
        elif key == pygame.K_f:
            self.map_view.follow = not self.map_view.follow
        elif key == pygame.K_MINUS:
            self.map_view.set_scale(self.map_view.scale - 1)
        elif key in (pygame.K_EQUALS, pygame.K_PLUS):
            self.map_view.set_scale(self.map_view.scale + 1)
        elif key == pygame.K_i:
            self.panel = INBOX if self.panel == INSPECTOR else INSPECTOR
            self.scroll = 0
        elif key == pygame.K_F11:
            self.toggle_fullscreen()
        elif key == pygame.K_F12:
            self.screenshot()

    def on_inbox_key(self, key):
        """
        The owner's decision on a loan.

        Returns True when the key was a decision, so the ordinary controls
        do not also fire on it: r must not do two things at once.
        """
        waiting = panels.pending_requests(self.requests)
        if not waiting:
            if key == pygame.K_i:
                self.panel = INSPECTOR
                return True
            return False

        request = waiting[self.chosen_request % len(waiting)]
        if key == pygame.K_TAB:
            self.chosen_request = (self.chosen_request + 1) % len(waiting)
            return True
        if key == pygame.K_a:
            return self.decide(request, True, request["asked"], "approved as asked")
        if key == pygame.K_f:
            return self.decide(request, True, request["formula_would_allow"],
                               "approved what the formula allows")
        if key == pygame.K_h:
            return self.decide(request, True, request["asked"] / 2.0,
                               "approved half of what was asked")
        if key == pygame.K_r:
            return self.decide(request, False, None, "rejected by the owner")
        return False

    def decide(self, request, approve, amount, reason):
        answer = self.source.decide(request["id"], approve, amount,
                                    request["months"], reason)
        self.message = answer.get("message", reason)
        self.chosen_request = 0
        self.poll(force=True)
        return True

    def set_clock(self, **changes):
        self.clock_state = self.source.set_clock(**changes) or self.clock_state
        return self.clock_state

    def _speed(self):
        return float(self.clock_state.get("seconds_per_tick") or 1.0)

    def on_click(self, pos):
        tile = self.map_view.tile_at(pos)
        if tile is not None or self.map_view.rect.collidepoint(pos):
            self.selection = tile
            self.panel = INSPECTOR
            self.scroll = 0

    def screenshot(self, folder="runs"):
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, "shot_tick_%d.png" % self.tick())
        pygame.image.save(self.screen, path)
        self.message = "saved %s" % path
        return path

    # ------------------------------------------------------------ drawing

    def draw(self):
        size = self.screen.get_size()
        self.screen.fill(palette.BACKGROUND)

        self.map_view.draw(self.screen, self.state, self.selection)

        speed = _speed_label(self.clock_state)
        top = pygame.Rect(0, 0, size[0], TOP_BAR)
        panels.draw_top_bar(self.screen, top, self.state, speed, self.text,
                            self.source.describe())

        trip = pygame.Rect(0, TOP_BAR, size[0] - SIDE, DISPATCH)
        panels.draw_dispatch_bar(self.screen, trip, self.state, self.text,
                                 self.sprites)

        strip = pygame.Rect(0, size[1] - STRIP, size[0] - SIDE, STRIP)
        panels.draw_task_strip(self.screen, strip, self.state, self.message, self.text)

        side = pygame.Rect(size[0] - SIDE, TOP_BAR, SIDE,
                          size[1] - TOP_BAR - STRIP)
        if self.panel == INBOX:
            lines = panels.inbox_lines(self.requests, self.state, self.chosen_request)
        else:
            lines = panels.inspect(self.state, self.grid, self.selection)
        panels.draw_lines(self.screen, side, lines, self.text, self.scroll)

        self._draw_status(size)
        pygame.display.flip()

    def _draw_status(self, size):
        """The strip under the side panel: connection and anything waiting."""
        rect = pygame.Rect(size[0] - SIDE, size[1] - STRIP, SIDE, STRIP)
        pygame.draw.rect(self.screen, palette.PANEL, rect)
        pygame.draw.line(self.screen, palette.PANEL_EDGE, rect.topleft, rect.topright)

        waiting = len(panels.pending_requests(self.requests))
        if not getattr(self.source, "connected", True):
            line, colour = "offline: %s" % self.source.error, palette.BAD
        elif waiting:
            line, colour = ("%d loan request(s) waiting, press i" % waiting,
                            palette.WARN)
        else:
            line, colour = "%s panel, i to switch" % self.panel, palette.TEXT_DIM
        self.text.draw(self.screen, line, (rect.left + 10, rect.top + 6),
                       self.text.small, colour)
        self.text.draw(self.screen, "tick %s" % self.tick(),
                       (rect.left + 10, rect.top + 24), self.text.small,
                       palette.TEXT_DIM)


def _speed_label(clock_state):
    if clock_state.get("paused"):
        return "paused"
    if clock_state.get("mode") == "virtual":
        return "virtual clock"
    seconds = clock_state.get("seconds_per_tick", 0)
    if not seconds:
        return "as fast as it goes"
    return "%.3gs a tick" % seconds
