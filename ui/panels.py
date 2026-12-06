"""
Owns: the top bar, the inspector panel, the task strip and the loan inbox.

Everything here reads one dict: the admin observation. It never touches a
world, so the same panels draw a game running in this process and a game
running on a server somewhere else.

The inspector is read only. Clicking a thing on the map selects it; this
module turns whatever was selected into lines of text. The one panel that
changes anything is the loan inbox, and all it does is pass the owner's
decision back to the server, which is the single thing the specification
lets the window do besides setting the clock.
"""

import pygame

from ui import palette

PAD = 10
LINE = 17


class Text(object):
    """The three type sizes the window uses, loaded once."""

    def __init__(self):
        face = "consolas,menlo,dejavusansmono,monospace"
        self.small = pygame.font.SysFont(face, 12)
        self.body = pygame.font.SysFont(face, 14)
        self.big = pygame.font.SysFont(face, 18, bold=True)

    def draw(self, surface, text, pos, font=None, colour=palette.TEXT):
        font = font or self.body
        surface.blit(font.render(str(text), True, colour), pos)


# ------------------------------------------------------------------ top bar

def draw_top_bar(surface, rect, state, speed, text, source=""):
    """Cash, debt, net worth, the date, the season hint and the speed."""
    pygame.draw.rect(surface, palette.PANEL, rect)
    pygame.draw.line(surface, palette.PANEL_EDGE,
                     (rect.left, rect.bottom - 1), (rect.right, rect.bottom - 1))

    time_now = state.get("time", {})
    money = state.get("money", {})
    season = state.get("season", {})

    cells = [
        ("cash", "%.2f" % money.get("cash", 0), _cash_colour(money.get("cash", 0))),
        ("debt", "%.2f" % money.get("debt", 0),
         palette.BAD if money.get("debt") else palette.TEXT_DIM),
        ("net worth", "%.2f" % money.get("net_worth", 0), palette.TEXT),
        ("date", "%s %s, year %s" % (time_now.get("month", "?"),
                                     time_now.get("day_of_month", "?"),
                                     time_now.get("year", "?")), palette.TEXT),
        ("ticks left", time_now.get("ticks_left_in_day", "?"), palette.TEXT_DIM),
        ("speed", speed, palette.GOOD if "paused" not in str(speed) else palette.WARN),
    ]

    x = rect.left + PAD
    for label, value, colour in cells:
        text.draw(surface, label, (x, rect.top + 6), text.small, palette.TEXT_DIM)
        text.draw(surface, value, (x, rect.top + 21), text.body, colour)
        x += max(104, text.body.size(str(value))[0] + 22)

    hint = _season_hint(season)
    if hint:
        width = text.small.size(hint)[0]
        text.draw(surface, hint, (rect.right - width - PAD, rect.top + 21),
                  text.small, palette.WARN)
    if source:
        text.draw(surface, source, (rect.right - text.small.size(source)[0] - PAD,
                                    rect.top + 6), text.small, palette.TEXT_DIM)


def _cash_colour(cash):
    if cash < 50:
        return palette.BAD
    if cash < 200:
        return palette.WARN
    return palette.GOOD


def _season_hint(season):
    """A plain warning when this month is harder than normal."""
    parts = []
    if season.get("crop_yield", 1.0) < 1.0:
        parts.append("crops suffer")
    if season.get("death_factor", 1.0) > 1.0:
        parts.append("animals at risk")
    if season.get("feed_price", 1.0) > 1.0:
        parts.append("feed is dear")
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else ""


# --------------------------------------------------------- the dispatch bar

# Sim days are meaningless to someone watching a clock, so anywhere a
# duration is shown the real time is shown beside it. The rate comes from
# the observation, never from a constant here, or changing the pace in the
# config would leave the window quietly lying about it.
DEFAULT_MINUTES_A_DAY = 30.0


def _days_left(item, made_day, today, shelf_life):
    """Game days before this goes off, or None if it never does."""
    if made_day is None or today is None or not shelf_life:
        return None
    life = shelf_life.get(item)
    if life is None:
        return None
    return max(0, life - (today - made_day))


def _minutes_a_day(state):
    """How many real minutes a game day takes, as the server reports it."""
    return (state.get("time") or {}).get(
        "real_minutes_a_day", DEFAULT_MINUTES_A_DAY)


def _as_real(days, minutes_a_day=DEFAULT_MINUTES_A_DAY):
    """A number of game days as the real time it will actually take."""
    minutes = days * minutes_a_day
    if minutes < 90:
        return "%.0f min" % minutes
    if minutes < 60 * 48:
        return "%.1f h" % (minutes / 60.0)
    return "%.1f days" % (minutes / 1440.0)


def _cargo_text(cargo):
    """"120 wheat, 30 corn", in name order, or "empty"."""
    if not cargo:
        return "empty"
    return ", ".join("%d %s" % (cargo[item], item) for item in sorted(cargo))


def draw_dispatch_bar(surface, rect, state, text, sprites=None):
    """
    Where the vehicle is on its way to market, drawn as a track.

    The market is not on the map, so this is the only place the trip is
    visible. It reads left to right: the shed, the road, the market. The
    mark on the track is the vehicle, and it goes out and comes back, so
    a glance says both how long until the money lands and how long until
    the vehicle can be loaded again.
    """
    pygame.draw.rect(surface, palette.PANEL, rect)
    pygame.draw.line(surface, palette.PANEL_EDGE, rect.topleft, rect.topright)

    trip = state.get("dispatch") or {}
    stateword = trip.get("state", "idle")
    cargo = trip.get("cargo") or {}
    vehicle = str(trip.get("vehicle", "")).replace("_", " ")

    # Left: which vehicle, and what is on it.
    text.draw(surface, vehicle or "no vehicle",
              (rect.left + PAD, rect.top + 4), text.small, palette.TEXT_DIM)
    # Goods are in two places and the bar has to say which, or a full bay
    # behind an empty vehicle looks like nothing is happening.
    bay = trip.get("bay") or {}
    if cargo and bay:
        held = "carrying %s | %d waiting" % (_cargo_text(cargo),
                                             trip.get("bay_used", 0))
    elif cargo:
        held = "carrying %s" % _cargo_text(cargo)
    elif bay:
        held = "%s waiting (%d of %d)" % (_cargo_text(bay),
                                          trip.get("bay_used", 0),
                                          trip.get("bay_capacity", 0))
    else:
        held = "nothing to sell"
    text.draw(surface, held[:46], (rect.left + PAD, rect.top + 18), text.body,
              palette.TEXT if (cargo or bay) else palette.TEXT_DIM)

    # Right: when the money lands, or what the last trip brought back.
    right = _dispatch_note(trip)
    note_width = text.body.size(right[0])[0]
    text.draw(surface, right[0],
              (rect.right - note_width - PAD, rect.top + 18), text.body, right[1])

    # Centre: the road itself. The right end has to clear the note as well
    # as its own "market" label, or the two print on top of each other.
    left_edge = rect.left + 300
    right_edge = rect.right - note_width - text.small.size("market")[0] - PAD - 40
    if right_edge - left_edge > 80:
        _draw_track(surface, left_edge, right_edge, rect.centery,
                    stateword, trip.get("progress", 0.0), text,
                    sprites, trip.get("vehicle"))


def _dispatch_note(trip):
    """The line on the right: an ETA while away, the last takings at home."""
    state = trip.get("state", "idle")
    if state == "outbound":
        return ("sells in %d ticks" % trip.get("ticks_left", 0), palette.TRACK_DONE)
    if state == "returning":
        return ("home in %d ticks" % trip.get("ticks_left", 0), palette.TRACK_HOME)
    last = trip.get("last_sale")
    if last and last.get("earned"):
        return ("last trip +%.2f" % last["earned"], palette.GOOD)
    if trip.get("cargo"):
        return ("loaded, ready to send", palette.WARN)
    return ("in the shed", palette.TEXT_DIM)


def _draw_track(surface, left, right, y, state, progress, text,
                sprites=None, vehicle=None):
    """
    The road from the shed to the market, with the vehicle on it.

    Outbound fills from the left. On the way home the fill drains back
    towards the shed, in a different colour, so the two legs never look
    alike at the same position.
    """
    # Far enough back that the vehicle sitting at either end does not
    # park on top of the label.
    shed_width = text.small.size("shed")[0]
    text.draw(surface, "shed", (left - shed_width - 22, y - 6),
              text.small, palette.TEXT_DIM)
    text.draw(surface, "market", (right + 22, y - 6), text.small, palette.TEXT_DIM)

    pygame.draw.line(surface, palette.TRACK, (left, y), (right, y), 3)
    pygame.draw.circle(surface, palette.TRACK, (left, y), 4)
    pygame.draw.circle(surface, palette.TRACK, (right, y), 4)

    span = right - left
    if state == "outbound":
        here = left + int(span * progress)
        pygame.draw.line(surface, palette.TRACK_DONE, (left, y), (here, y), 3)
    elif state == "returning":
        here = right - int(span * progress)
        pygame.draw.line(surface, palette.TRACK_HOME, (here, y), (right, y), 3)
    else:
        return                      # in the shed: no vehicle on the road

    _draw_vehicle(surface, here, y, sprites, vehicle,
                  flip=(state == "returning"))


def _draw_vehicle(surface, x, y, sprites, vehicle, flip=False):
    """
    The vehicle on the track, drawn side on and facing where it is going.

    Returning, it is flipped, because a truck driving home backwards is
    the first thing anyone would notice. If the art is missing it falls
    back to a plain mark rather than leaving the track empty: the
    position is the information, the picture is the manners.
    """
    name = "vehicle_%s" % vehicle if vehicle else None
    if sprites is not None and name and sprites.has(name):
        art = sprites.get(name, 1)
        art = pygame.transform.scale(art, (int(art.get_width() * 1.3),
                                           int(art.get_height() * 1.3)))
        if flip:
            art = pygame.transform.flip(art, True, False)
        surface.blit(art, (x - art.get_width() // 2,
                           y - art.get_height() // 2))
        return
    mark = pygame.Rect(0, 0, 11, 9)
    mark.center = (x, y)
    pygame.draw.rect(surface, palette.VEHICLE_MARK, mark, border_radius=2)


# ------------------------------------------------------------- task strip

def draw_task_strip(surface, rect, state, message, text):
    """The farmer's current task, the next five queued, and the last message."""
    pygame.draw.rect(surface, palette.PANEL, rect)
    pygame.draw.line(surface, palette.PANEL_EDGE, rect.topleft, rect.topright)

    farmer = state.get("farmer", {})
    current = farmer.get("current")
    if current is None:
        busy = farmer.get("busy_ticks", 0)
        now = "idle" if not busy else "finishing (%d ticks)" % busy
        colour = palette.TEXT_DIM
    else:
        now = current
        route = farmer.get("route") or []
        if route:
            now += "  (walking, %d tiles to go)" % len(route)
        colour = palette.TEXT

    text.draw(surface, "now", (rect.left + PAD, rect.top + 5), text.small, palette.TEXT_DIM)
    text.draw(surface, now, (rect.left + PAD + 38, rect.top + 4), text.body, colour)

    queued = (farmer.get("queue") or [])[1:6]
    line = " -> ".join(queued) if queued else "nothing queued"
    text.draw(surface, "next", (rect.left + PAD, rect.top + 25), text.small, palette.TEXT_DIM)
    text.draw(surface, line, (rect.left + PAD + 38, rect.top + 24), text.small,
              palette.TEXT if queued else palette.TEXT_DIM)

    if message:
        shown = message[:90]
        width = text.small.size(shown)[0]
        text.draw(surface, shown, (rect.right - width - PAD, rect.top + 24),
                  text.small, palette.TEXT_DIM)


def latest_note(state):
    """The agent's last note, which the bottom strip shows beside its task."""
    for result in reversed(state.get("last_results") or []):
        if result.get("note"):
            return result["note"]
    results = state.get("last_results") or []
    return results[-1]["message"] if results else ""


# -------------------------------------------------------------- inspector

def draw_lines(surface, rect, lines, text, scroll=0):
    """Draw a list of (kind, value) pairs into a panel."""
    pygame.draw.rect(surface, palette.PANEL, rect)
    pygame.draw.line(surface, palette.PANEL_EDGE, rect.topleft, rect.bottomleft)

    y = rect.top + PAD - scroll
    for kind, value in lines:
        if y > rect.bottom - LINE:
            break
        if y < rect.top - LINE:
            y += 26 if kind == "title" else (8 if kind == "gap" else LINE)
            continue
        if kind == "title":
            text.draw(surface, value, (rect.left + PAD, y), text.big)
            y += 26
        elif kind == "gap":
            y += 8
        elif kind == "head":
            text.draw(surface, str(value).upper(), (rect.left + PAD, y), text.small,
                      palette.TEXT_DIM)
            y += LINE
        elif kind == "warn":
            text.draw(surface, value, (rect.left + PAD, y), text.body, palette.WARN)
            y += LINE
        elif kind == "good":
            text.draw(surface, value, (rect.left + PAD, y), text.body, palette.GOOD)
            y += LINE
        else:
            label, shown = value
            text.draw(surface, label, (rect.left + PAD, y), text.small, palette.TEXT_DIM)
            width = text.body.size(str(shown))[0]
            text.draw(surface, shown, (rect.right - width - PAD, y - 1), text.body)
            y += LINE
    return y


# ---------------------------------------------------- what was clicked on

def inspect(state, grid, tile):
    """
    Turn the selected tile into lines for the inspector.

    Returns a list of (kind, value) pairs, where kind is title, head, gap,
    warn, good or row. Anything the owner can click has an entry; bare
    ground reports the terrain, so a click is never silently ignored.
    """
    if tile is None:
        return _nothing(state)

    farmer = state.get("farmer", {})
    if list(farmer.get("pos", [])) == list(tile):
        return _farmer(state)

    plot = _plot_at(state, grid, tile)
    if plot is not None:
        return _plot(state, plot)

    zone = _zone_at(grid, tile)
    if zone is not None:
        return _zone(state, grid, zone)

    terrain = grid.terrain(tile[0], tile[1]) or "off the map"
    return [("title", terrain.replace("_", " ")),
            ("row", ("tile", "%d, %d" % tuple(tile))),
            ("row", ("walkable", "yes" if grid.walkable(*tile) else "no"))]


def _plot_at(state, grid, tile):
    for plot in state.get("plots", []):
        rect = grid.plot_rect(plot["id"])
        if rect and rect[0] <= tile[0] < rect[0] + rect[2] \
                and rect[1] <= tile[1] < rect[1] + rect[3]:
            return plot
    return None


def _zone_at(grid, tile):
    for name in grid.zone_names():
        if name == "paddies":
            continue
        rect = grid.rect_of(name)
        if rect[0] <= tile[0] < rect[0] + rect[2] \
                and rect[1] <= tile[1] < rect[1] + rect[3]:
            return name
    return None


def _nothing(state):
    time_now = state.get("time", {})
    idle = sum(1 for p in state.get("plots", []) if p.get("state") == "empty")
    return [
        ("title", "The farm"),
        ("head", "today"),
        ("row", ("day", time_now.get("day", "?"))),
        ("row", ("plots idle", idle)),
        ("gap", None),
        ("head", "click anything"),
        ("row", ("", "a plot, a building,")),
        ("row", ("", "the farmer, the shed or the gate")),
    ]


def _farmer(state):
    farmer = state["farmer"]
    carrying = farmer.get("carrying") or {}
    lines = [("title", "Farmer"), ("head", "position")]
    lines.append(("row", ("tile", "%d, %d" % tuple(farmer["pos"]))))
    lines.append(("row", ("facing", farmer.get("facing", "-"))))
    lines.append(("row", ("vehicle", farmer["vehicle"].replace("_", " "))))
    lines.append(("row", ("speed", "%s tiles a tick" % farmer.get("speed", "?"))))
    lines.append(("gap", None))
    lines.append(("head", "carrying %d of %d"
                  % (sum(carrying.values()), farmer["capacity"])))
    for item, qty in sorted(carrying.items()):
        lines.append(("row", (item.replace("_", " "), qty)))
    if not carrying:
        lines.append(("row", ("", "nothing")))
    lines.append(("gap", None))
    lines.append(("head", "time spent"))
    for label, key in (("walking", "walk_ticks"), ("working", "work_ticks"),
                       ("idle", "idle_ticks")):
        lines.append(("row", (label, "%s ticks" % farmer.get(key, 0))))
    lines.append(("row", ("tiles walked", farmer.get("tiles_walked", 0))))
    return lines


def _plot(state, plot):
    lines = [("title", "Plot %d" % plot["id"])]
    if not plot.get("unlocked", True):
        lines.append(("head", "locked"))
        cost = state.get("plots_next_unlock_cost")
        lines.append(("row", ("next unlock costs",
                              "%.2f" % cost if cost else "-")))
        return lines

    lines.append(("head", "crop"))
    lines.append(("row", ("state", plot["state"])))
    lines.append(("row", ("crop", plot.get("crop") or "-")))
    if plot.get("crop"):
        lines.append(("row", ("growth", "%s%%" % plot.get("percent", 0))))
        lines.append(("row", ("ready in", "%s ticks" % plot.get("ready_in_ticks", 0))))
        lines.append(("row", ("stage", plot.get("stage", "-"))))
    if plot["state"] == "overripe":
        lines.append(("gap", None))
        lines.append(("warn", "overripe: losing yield"))
        lines.append(("row", ("days past ripe", plot.get("overripe_days", 0))))
    return lines


def _zone(state, grid, name):
    lines = [("title", name.replace("_", " ").title())]

    pen = (state.get("pens") or {}).get(name)
    if pen is not None:
        return _pen(name, pen, _minutes_a_day(state),
                    today=(state.get("time") or {}).get("day"),
                    shelf_life=(state.get("spoilage") or {}))

    shed = (state.get("storage") or {}).get(name)
    if shed is not None:
        return _storage(name, shed)

    plant = (state.get("processing") or {}).get(name)
    if plant is not None:
        return _processor(name, plant)

    if name == "market_gate":
        # The gate is where the market is reached from, so the prices
        # belong here: it is the only place on the map that stands for it.
        return _market(state)
    if name == "vehicle_shed":
        return _dispatch(state)
    if name == "bank":
        return _bank(state)

    if grid.zones.get(name, {}).get("locked"):
        lines.append(("head", "locked"))
    else:
        lines.append(("head", "nothing to show yet"))
    return lines


def _dispatch(state):
    """
    The shed: the vehicle, the bay, and where the trip has got to.

    This is the only honest place to read the sale pipeline, because the
    goods are in three places at once: the bay, the vehicle, and already
    sold.
    """
    trip = state.get("dispatch") or {}
    lines = [("title", "Vehicle Shed"), ("head", "the vehicle")]
    lines.append(("row", ("kind", str(trip.get("vehicle", "-")).replace("_", " "))))
    lines.append(("row", ("holds", trip.get("capacity", 0))))
    lines.append(("row", ("one leg", "%s ticks" % trip.get("leg_ticks", 0))))

    lines.append(("gap", None))
    state_word = trip.get("state", "idle")
    if state_word == "outbound":
        lines.append(("head", "on the way to market"))
        lines.append(("row", ("sells in", "%s ticks" % trip.get("ticks_left", 0))))
        lines.append(("row", ("home in", "%s ticks" % trip.get("ticks_to_home", 0))))
    elif state_word == "returning":
        lines.append(("head", "on the way home"))
        lines.append(("row", ("home in", "%s ticks" % trip.get("ticks_left", 0))))
    else:
        lines.append(("head", "in the shed"))

    cargo = trip.get("cargo") or {}
    if cargo:
        lines.append(("gap", None))
        lines.append(("head", "on board"))
        for item in sorted(cargo):
            lines.append(("row", (item.replace("_", " "), cargo[item])))

    bay = trip.get("bay") or {}
    lines.append(("gap", None))
    lines.append(("head", "loading bay, %s of %s"
                  % (trip.get("bay_used", 0), trip.get("bay_capacity", 0))))
    for item in sorted(bay):
        lines.append(("row", (item.replace("_", " "), bay[item])))
    if not bay:
        lines.append(("row", ("", "empty")))
    if trip.get("bay_free") == 0 and bay:
        lines.append(("warn", "the bay is full: the vehicle cannot keep up"))

    lines.append(("gap", None))
    lines.append(("head", "trips"))
    lines.append(("row", ("completed", trip.get("trips", 0))))
    last = trip.get("last_sale")
    if last:
        lines.append(("row", ("last took", "%.2f" % last.get("earned", 0))))
    return lines


def _pen(name, pen, minutes_a_day=DEFAULT_MINUTES_A_DAY,
         today=None, shelf_life=None):
    """A pen, with the death risk and every factor behind it."""
    lines = [("title", name.replace("_", " ").title())]
    if not pen.get("built"):
        lines.append(("head", "not built"))
        return lines

    lines.append(("head", "%s, %d of %d"
                  % (pen["animal"], pen["count"], pen["capacity"])))
    lines.append(("row", ("health", pen["health"])))
    # Both halves of leaving the farm: how long the feed lasts now, and
    # how long it would last if the trough were bigger.
    lines.append(("row", ("feeder", "%.1f day(s) left (%s real)"
                          % (pen["feeder_days_left"],
                             _as_real(pen["feeder_days_left"], minutes_a_day)))))
    if pen.get("trough_days"):
        lines.append(("row", ("trough", "tier %d, holds %d day(s)"
                              % (pen.get("trough", 1), pen["trough_days"]))))
        nxt = pen.get("trough_next_cost")
        lines.append(("row", ("bigger trough",
                              "%.0f coins" % nxt if nxt else "at the biggest")))
    lines.append(("row", ("cleanliness", pen["cleanliness"])))
    lines.append(("row", ("vaccinated", "yes" if pen["vaccinated"] else "no")))
    if pen.get("batch_day") is not None:
        lines.append(("row", ("batch day", pen["batch_day"])))
    lines.append(("row", ("deaths so far", pen["deaths_total"])))

    waiting = pen.get("waiting_to_collect") or {}
    if waiting:
        # With how long until it is thrown away. Output ages in the pen,
        # so a number with no clock beside it is the one thing here that
        # would mislead: it looks like stock and it is a deadline.
        lines.append(("gap", None))
        lines.append(("head", "waiting to collect"))
        oldest = pen.get("waiting_oldest_day") or {}
        for item, qty in sorted(waiting.items()):
            left = _days_left(item, oldest.get(item), today, shelf_life)
            if left is None:
                lines.append(("row", (item, qty)))
            else:
                lines.append(("row", (item, "%d, %s left"
                                      % (qty, _as_real(left, minutes_a_day)))))
        soonest = [_days_left(i, oldest.get(i), today, shelf_life) for i in waiting]
        soonest = [d for d in soonest if d is not None]
        if soonest and min(soonest) <= 1:
            lines.append(("warn", "going off: collect or lose it"))

    factors = pen.get("factors")
    if factors:
        lines.append(("gap", None))
        lines.append(("head", "daily death risk  %.3f%%"
                      % (factors["typical_risk"] * 100)))
        lines.append(("row", ("base", "%.4f" % factors["base"])))
        for key in ("season", "crowding", "feed", "hygiene", "vaccine", "age"):
            lines.append(("row", (key, "x%.2f" % factors[key])))
    return lines


def _storage(name, shed):
    lines = [("title", name.replace("_", " ").title())]
    if not shed.get("owned"):
        lines.append(("head", "not built yet"))
        return lines
    lines.append(("head", "tier %s, %s of %s used"
                  % (shed["tier"], shed["used"], shed["cap"])))
    items = shed.get("items") or {}
    for item, qty in sorted(items.items()):
        lines.append(("row", (item.replace("_", " "), qty)))
    if not items:
        lines.append(("row", ("", "empty")))
    for stack in shed.get("stacks", [])[:8]:
        left = stack.get("days_until_spoiled")
        if left is not None:
            lines.append(("row", ("  %s, %d day(s) left" % (stack["item"], left),
                                  stack["qty"])))
    return lines


def _processor(name, plant):
    lines = [("title", name.replace("_", " ").title())]
    if not plant.get("built"):
        lines.append(("head", "not built yet"))
        lines.append(("row", ("makes", ", ".join(plant.get("recipes", [])))))
        return lines

    lines.append(("head", "makes %s" % ", ".join(plant["recipes"])))
    batches = plant.get("batches") or []
    lines.append(("row", ("batches", "%d of %d slots"
                          % (len(batches), len(batches) + plant["free_slots"]))))
    for batch in batches:
        lines.append(("row", ("  %s %s" % (batch["recipe"],
                                           "working" if batch["working"] else "waiting"),
                              "%d%%, %d ticks" % (batch["percent"], batch["ticks_left"]))))
    waiting = plant.get("waiting_to_collect") or {}
    if waiting:
        lines.append(("gap", None))
        lines.append(("head", "finished, waiting"))
        for item, qty in sorted(waiting.items()):
            lines.append(("row", (item, qty)))
    return lines


def _market(state):
    prices = state.get("market") or {}
    lines = [("title", "Market"), ("head", "the market pays")]
    for item, price in sorted((prices.get("sell_prices") or {}).items()):
        lines.append(("row", (item.replace("_", " "), "%.2f" % price)))
    lines.append(("gap", None))
    lines.append(("head", "the market charges"))
    for item, price in sorted((prices.get("buy_prices") or {}).items()):
        lines.append(("row", (item.replace("_", " "), "%.2f" % price)))
    if "drift" in prices:
        lines.append(("gap", None))
        lines.append(("head", "hidden: drift and pressure"))
        for item in sorted(prices["drift"]):
            lines.append(("row", (item, "x%.3f  p%.3f"
                                  % (prices["drift"][item],
                                     prices.get("pressure", {}).get(item, 1.0)))))
    return lines


def _bank(state):
    """Loans, the appraisal broken down, and which rule holds the limit."""
    bank = state.get("bank") or {}
    lines = [("title", "Bank"), ("head", "money")]
    lines.append(("row", ("debt", "%.2f" % bank.get("debt", 0))))
    lines.append(("row", ("overdue", "%.2f" % bank.get("overdue", 0))))
    lines.append(("row", ("next installment", "%.2f" % bank.get("next_installment", 0))))

    loans = bank.get("loans") or []
    lines.append(("gap", None))
    lines.append(("head", "open loans" if loans else "no open loans"))
    for loan in loans:
        lines.append(("row", ("loan %d, %d month(s)" % (loan["id"], loan["months"]),
                              "%.2f left" % loan["balance"])))
        lines.append(("row", ("  pays", "%.2f a month" % loan["installment"])))
        if loan["missed_in_a_row"]:
            lines.append(("warn", "  missed %d in a row" % loan["missed_in_a_row"]))

    parts = bank.get("appraisal_parts")
    lines.append(("gap", None))
    lines.append(("head", "appraisal  %.2f" % bank.get("appraisal", 0)))
    if parts:
        for key in ("plots", "buildings", "animals", "vehicle", "goods"):
            lines.append(("row", (key, "%.2f" % parts[key])))

    lines.append(("gap", None))
    lines.append(("head", "would lend  %.2f" % bank.get("borrow_limit", 0)))
    limits = bank.get("limits")
    if limits:
        lines.append(("row", ("property rule", "%.2f" % limits["property"])))
        lines.append(("row", ("income rule", "%.2f" % limits["income"])))
    lines.append(("row", ("limited by", bank.get("limited_by", "-"))))
    lines.append(("row", ("mode", bank.get("mode", "-"))))

    for seizure in (bank.get("seizures") or [])[-2:]:
        lines.append(("gap", None))
        lines.append(("warn", "seized %s on day %d"
                      % (seizure["asset"], seizure["day"])))
    return lines


# ------------------------------------------------------------ loan inbox

def pending_requests(requests):
    return [r for r in (requests or []) if r.get("status") == "pending"]


def inbox_lines(requests, state, chosen=0):
    """
    The loan inbox: what was asked, and what the formula would allow.

    The owner is the bank manager, so the panel shows the same facts the
    formula uses: the amount asked, the months, the appraisal, the income
    of the last months, the debt already owed, and the amount the formula
    would allow.
    """
    waiting = pending_requests(requests)
    bank = state.get("bank") or {}
    lines = [("title", "Loan inbox")]

    if not waiting:
        lines.append(("head", "nothing waiting"))
        for request in (requests or [])[-4:]:
            lines.append(("row", ("#%d %s" % (request["id"], request["status"]),
                                  "%.2f" % request.get("granted", 0))))
            if request.get("reason"):
                lines.append(("row", ("  " + request["reason"][:28], "")))
        return lines

    for index, request in enumerate(waiting):
        mark = "> " if index == chosen else "  "
        lines.append(("head", "%srequest %d" % (mark, request["id"])))
        lines.append(("row", ("asked", "%.2f" % request["asked"])))
        lines.append(("row", ("over", "%d months" % request["months"])))
        lines.append(("row", ("formula allows",
                              "%.2f" % request["formula_would_allow"])))
        lines.append(("row", ("asked on day", request.get("day", "-"))))

    lines.append(("gap", None))
    lines.append(("head", "the farm"))
    lines.append(("row", ("appraisal", "%.2f" % bank.get("appraisal", 0))))
    lines.append(("row", ("debt already owed", "%.2f" % bank.get("debt", 0))))
    lines.append(("row", ("limited by", bank.get("limited_by", "-"))))

    lines.append(("gap", None))
    lines.append(("head", "your decision"))
    lines.append(("good", "  A   approve as asked"))
    lines.append(("row", ("F", "approve what the formula allows")))
    lines.append(("row", ("H", "approve half of what was asked")))
    lines.append(("warn", "  R   reject"))
    lines.append(("row", ("TAB", "next request")))
    return lines
