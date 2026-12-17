"""
Owns: saving and loading the world.

The world is saved to disk so a stopped server resumes from the same tick.
Time away counts. The save notes the real time it was written and the
next start advances the ticks the gap was worth, so a farm closed at
eight in the morning and opened at one has had five hours happen to it:
the wheat is ready, and the feeders are five hours emptier. An agent
that visits ten times a day is not expected to hold the laptop open in
between.

The save file is small on purpose. A world is a pure function of its seed
and the actions applied to it at their ticks, and the run log already
holds both, so the save holds the seed, the log and the tick reached. A
restart replays that log and lands in exactly the world it left, coin for
coin, rather than trusting a serialiser to have remembered every field.
"""

import json
import os
import time

import agent_api
from engine import replay as replay_module
from engine.journals import Journals
from engine.logs import RunLog
from server.loop import REAL


def save(farm):
    """Write what is needed to pick the run back up."""
    state = {
        "seed": farm.seed,
        "tick": farm.world.clock.tick,
        "log_path": farm.log_path,
        "seconds_per_tick": farm.clockwork.seconds_per_tick,
        "paused": farm.clockwork.paused,
        "mode": farm.clockwork.mode,
        # The one wall-clock reading the engine is ever told about, and
        # it is told as a number of ticks, never as a date.
        "saved_at": time.time(),
        # An autosave is not a stop. Only a stop may pause on the way out.
        "stopped_cleanly": bool(getattr(farm, "_stopping", False)),
    }
    path = farm.terms["state_file"]
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w") as handle:
        json.dump(state, handle, sort_keys=True)
    return state


def saved_state(path):
    """The saved state, or None when there is nothing to resume."""
    if not os.path.exists(path):
        return None
    with open(path) as handle:
        return json.load(handle)


def resume(cfg, state):
    """
    Rebuild the world the save describes.

    Returns (agent, admin, world, caught_up), the last being what the
    gap was worth: see catch_up(). The log and the three journals are
    reopened in append mode, so the restart leaves no seam in them: one
    run, one set of files.

    The journals are not rebuilt from the replay. They were written as the
    run happened and the replay would write them a second time, so what
    they hold of the time before the restart stands as it was recorded.
    """
    world = replay_module.replay(state["log_path"], cfg=cfg)
    target = state["tick"]
    if world.clock.tick < target:
        world.advance(target - world.clock.tick)
    caught_up = catch_up(world, cfg, state)

    log = RunLog(path=state["log_path"], seed=state["seed"], enabled=False)
    log.path = state["log_path"]
    log.enabled = True
    log._handle = open(state["log_path"], "a")
    log.write("resumed", {"tick": world.clock.tick,
                          "away_seconds": round(caught_up["away_seconds"], 3),
                          "caught_up_ticks": caught_up["ticks"],
                          "dropped_ticks": caught_up["dropped"]})

    world.log = log
    world.journals = Journals(log_path=state["log_path"], seed=state["seed"],
                              append=True).catch_up(world)
    return (agent_api.AgentAPI(world, log), agent_api.AdminAPI(world, log),
            world, caught_up)


def owed_ticks(cfg, state, now=None):
    """
    How many ticks the time away is worth.

    Returns (ticks, away_seconds, dropped). Dropped is what the ceiling
    refused, kept so the resume can be honest about having shortened the
    gap rather than quietly pretending it was smaller.

    A virtual clock owes nothing: in that mode real seconds buy no ticks
    while the server runs, so they must not buy any while it is off.
    """
    terms = cfg["server"]
    if not terms.get("catch_up_on_resume"):
        return (0, 0.0, 0)
    if state.get("mode", terms["clock_mode"]) != REAL:
        return (0, 0.0, 0)
    # A paused farm owes nothing. Pausing is the owner saying nothing
    # happens until further notice, and a maintenance window that
    # charged you for its own length would make the pause button a lie.
    if state.get("paused"):
        return (0, 0.0, 0)
    saved_at = state.get("saved_at")
    if not saved_at:
        return (0, 0.0, 0)

    away = max(0.0, (time.time() if now is None else now) - float(saved_at))
    per_tick = float(state.get("seconds_per_tick", cfg["time"]["seconds_per_tick"]))
    if per_tick <= 0:
        return (0, away, 0)

    ticks = int(away / per_tick)
    ceiling = terms.get("max_catch_up_ticks") or 0
    dropped = 0
    if ceiling and ticks > ceiling:
        dropped = ticks - ceiling
        ticks = ceiling
    return (ticks, away, dropped)


def catch_up(world, cfg, state, now=None):
    """
    Run the ticks the gap was worth.

    Nobody was deciding while they ran, so these ticks are the farm
    looking after itself: the ovens finish, the crops ripen and then go
    over, the feeders empty, and anything that needed a hand does not get
    one. That is the point -- being away has to cost something, or the
    clock is a formality.
    """
    ticks, away, dropped = owed_ticks(cfg, state, now=now)
    if ticks:
        world.advance(ticks)
    return {"ticks": ticks, "away_seconds": away, "dropped": dropped,
            "tick": world.clock.tick}
