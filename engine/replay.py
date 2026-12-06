"""
Owns: playing a saved run back and checking it matches.

A log holds the seed, every action the agent sent and the game tick it
took effect on. That is everything needed to rebuild the run: the engine
draws its random numbers from the seed in a fixed order and never reads
the wall clock, so replaying the same actions at the same ticks gives the
same world, coin for coin.

Which is also the test. If a replay ever drifts from the log it came from,
something in the engine is reading the clock, using the global random
module or drawing out of order, and this is where it shows up.
"""

from engine import actions as action_handlers
from engine.config import load_config
from engine.logs import DAY, DECISION, HEADER, SUMMARY, read
from engine.world import World

# Actions that run on the spot rather than joining the queue, matching
# what agent_api does, so the replay follows the same path.
from engine.actions import INSTANT


def replay(path, cfg=None):
    """
    Rebuild the world a log describes.

    Returns the world, wound forward to the tick the log ended on, with
    every logged action applied at the tick it was applied at first time.
    """
    records = read(path)
    seed = _seed(records)
    world = World(seed=seed, cfg=cfg or load_config())

    for record in records:
        if record.get("kind") != DECISION:
            continue
        _advance_to(world, record["tick"])
        action = record["action"]
        if isinstance(action, dict) and action.get("a") in INSTANT:
            action_handlers.perform(world, action)
        else:
            world.enqueue(action)

    _advance_to(world, _last_tick(records))
    return world


def check(path, cfg=None):
    """
    Replay a log and compare it with what was recorded.

    Returns (matches, differences). Each difference is a plain line saying
    what was logged and what the replay produced, so a drift can be read
    without opening the file.
    """
    world = replay(path, cfg=cfg)
    records = read(path)
    problems = []

    logged_days = [r for r in records if r.get("kind") == DAY]
    for was, now in zip(logged_days, world.day_records):
        for key in ("day", "cash", "debt", "net_worth", "stock", "animals"):
            if key not in was:
                continue
            if was[key] != now.get(key):
                problems.append("day %s: %s was %r, replay gave %r"
                                % (was.get("day"), key, was[key], now.get(key)))
    if len(logged_days) != len(world.day_records):
        problems.append("the log holds %d day record(s), the replay made %d"
                        % (len(logged_days), len(world.day_records)))

    logged_summary = [r for r in records if r.get("kind") == SUMMARY]
    if logged_summary:
        now = world.summary()
        for key, value in sorted(logged_summary[-1].items()):
            if key == "kind":
                continue
            if key in now and now[key] != value:
                problems.append("summary %s: was %r, replay gave %r"
                                % (key, value, now[key]))

    return (not problems, problems)


def _seed(records):
    for record in records:
        if record.get("kind") == HEADER:
            return record.get("seed", 0)
    return 0


def _last_tick(records):
    ticks = [r["tick"] for r in records if "tick" in r]
    days = [r["tick"] for r in records if r.get("kind") == DAY and "tick" in r]
    return max(ticks + days) if ticks or days else 0


def _advance_to(world, tick):
    if tick > world.clock.tick:
        world.advance(tick - world.clock.tick)
