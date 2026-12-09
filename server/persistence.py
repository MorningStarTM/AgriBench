"""
Owns: saving and loading the world.

The world is saved to disk so a stopped server resumes from the same tick.
An outage pauses the world and never punishes the agent.

The save file is small on purpose. A world is a pure function of its seed
and the actions applied to it at their ticks, and the run log already
holds both, so the save holds the seed, the log and the tick reached. A
restart replays that log and lands in exactly the world it left, coin for
coin, rather than trusting a serialiser to have remembered every field.
"""

import json
import os

import agent_api
from engine import replay as replay_module
from engine.journals import Journals
from engine.logs import RunLog


def save(farm):
    """Write what is needed to pick the run back up."""
    state = {
        "seed": farm.seed,
        "tick": farm.world.clock.tick,
        "log_path": farm.log_path,
        "seconds_per_tick": farm.clockwork.seconds_per_tick,
        "paused": farm.clockwork.paused,
        "mode": farm.clockwork.mode,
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

    Returns (agent, admin, world). The log and the three journals are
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

    log = RunLog(path=state["log_path"], seed=state["seed"], enabled=False)
    log.path = state["log_path"]
    log.enabled = True
    log._handle = open(state["log_path"], "a")
    log.write("resumed", {"tick": world.clock.tick})

    world.log = log
    world.journals = Journals(log_path=state["log_path"], seed=state["seed"],
                              append=True).catch_up(world)
    return (agent_api.AgentAPI(world, log), agent_api.AdminAPI(world, log), world)
