"""
Owns: the colours the window draws with.

The ground is drawn from the sprite packs by ui/tiles.py, not from here.
The terrain colours below are the fallback: if a pack is missing, the
window still runs and still reads correctly, one flat colour per letter,
which is the specification's rule. Everything else here is chrome, and
the washes laid over a plot to say what its earth cannot.
"""

# Chrome
BACKGROUND = (18, 20, 24)
PANEL = (28, 31, 38)
PANEL_EDGE = (52, 57, 68)
TEXT = (226, 230, 238)
TEXT_DIM = (142, 150, 165)
GOOD = (118, 196, 124)
BAD = (219, 102, 102)
WARN = (226, 176, 84)
HIGHLIGHT = (247, 220, 111)

# The dispatch bar's track: the road to market, the part already driven,
# and the vehicle itself sitting on it.
TRACK = (46, 51, 62)
TRACK_DONE = (118, 160, 210)
TRACK_HOME = (118, 196, 124)
VEHICLE_MARK = (236, 241, 250)

# The signpost at the gate, which stands where the market is not.
SIGN_POST = (96, 72, 46)
SIGN_BOARD = (176, 140, 88)
SIGN_EDGE = (72, 54, 34)
SIGN_TEXT = (38, 28, 18)

# Terrain, by the name the map legend gives it.
TERRAIN = {
    "grass":      (86, 126, 71),
    "path":       (154, 133, 98),
    "soil_empty": (108, 79, 54),
    "water":      (62, 110, 152),
    "fence":      (120, 92, 60),
    "road":       (92, 92, 96),
    "building":   (74, 66, 62),
}

# A missing sprite becomes a box in this colour, with its name on it. The
# colour is picked from the name so the same thing is always the same box.
FALLBACK = [
    (132, 94, 150), (84, 124, 160), (166, 112, 80),
    (104, 140, 104), (158, 128, 72), (138, 90, 108),
]


def fallback_colour(name):
    return FALLBACK[sum(bytearray(name.encode("utf-8"))) % len(FALLBACK)]


# Washes laid over a plot, as red green blue and how opaque. The earth is
# drawn from tiles now, so these say only what the earth cannot: that a
# plot is not owned yet, or that its crop has been left standing.
LOCKED_WASH = (26, 28, 34, 150)
OVERRIPE_WASH = (132, 86, 40, 70)

# Plot states, used for the tint over a paddy square.
PLOT_STATE = {
    "locked":   (58, 58, 62),
    "empty":    (108, 79, 54),
    "growing":  (124, 150, 78),
    "ready":    (214, 186, 88),
    "overripe": (150, 104, 62),
}
