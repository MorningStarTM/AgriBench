"""
Owns: the entry point.

  python run.py headless 7 3            virtual clock, no window, seed 7, 3 years
  python run.py server                  real time server            (milestone 8)
  python run.py admin                   pygame admin window         (milestone 9)
  python run.py watch 7                 server and window together  (milestone 9)
  python run.py replay runs/run_7.jsonl replay a saved run          (milestone 7)

The same seed, the same actions and the same loan decisions must give
identical results in every mode.
"""

import sys

from engine import actions
from engine.config import load_config
from engine.crops import EMPTY, OVERRIPE, READY
from engine.world import World


def scripted_day(world):
    """
    A deliberately simple farmer, used to exercise the engine.

    Harvest what is ready, sell it, then replant. It is not clever and it is
    not the agent: the baseline bots that balance the economy arrive in
    milestone 10, in tests/bots.py.
    """
    ready = [p.id for p in world.plots if p.state in (READY, OVERRIPE)]
    if ready:
        actions.perform(world, {"a": "harvest", "plots": ready})

    for item, qty in sorted(world.farmer.inventory.totals().items()):
        if world.market.sell_price(item) is not None:
            actions.perform(world, {"a": "sell", "item": item, "qty": qty})

    empty = [p.id for p in world.plots if p.state == EMPTY]
    if empty:
        actions.perform(world, {"a": "plant", "crop": "wheat", "plots": empty})


def headless(seed=0, years=None, cfg=None, policy=scripted_day, quiet=False):
    """
    Run a whole game on a virtual clock, with no window and no network.

    Time moves only here, a day at a time, so there is no real waiting and
    the result is identical to the same run in real time.
    """
    cfg = load_config() if cfg is None else cfg
    years = cfg["time"]["run_years"] if years is None else years
    world = World(seed=seed, cfg=cfg)
    total_ticks = world.clock.ticks_for_years(years)

    while world.clock.tick < total_ticks and not world.ended:
        if policy is not None:
            policy(world)
        world.advance(world.clock.ticks_per_day)

    if not quiet:
        _print_summary(world, years)
    return world


def _print_summary(world, years):
    summary = world.summary()
    print("seed %s, %s year(s), %d ticks" % (summary["seed"], years, summary["ticks"]))
    print("-" * 52)
    for key in ("days", "final_cash", "final_net_worth", "lowest_cash",
                "days_under_50", "overdue", "bankrupt", "ledger_entries"):
        print("%-18s %s" % (key, summary[key]))
    print("-" * 52)
    totals = world.finance.by_category()
    for category in sorted(totals, key=lambda c: -abs(totals[c])):
        print("%-18s %+10.2f" % (category, totals[category]))


def main(argv):
    if not argv:
        print(__doc__)
        return 0
    mode = argv[0]

    if mode == "headless":
        seed = int(argv[1]) if len(argv) > 1 else 0
        years = float(argv[2]) if len(argv) > 2 else None
        headless(seed=seed, years=years)
        return 0

    if mode in ("server", "admin", "watch", "replay"):
        milestone = {"replay": 7, "server": 8, "admin": 9, "watch": 9}[mode]
        print("%r arrives in milestone %d. Use 'headless' for now." % (mode, milestone))
        return 1

    print("Unknown mode %r. Modes: headless, server, admin, watch, replay." % (mode,))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
