"""
Owns: the entry point.

  python run.py headless 7 3            virtual clock, no window, seed 7, 3 years
  python run.py watch 7                 pygame window, scripted farmer, fast
  python run.py watch 7 --real          the same, at real pace: 30 min a game day
  python run.py server [7]              real time server, seed 7
  python run.py admin [url]             window against a running server
  python run.py replay runs/run_7.jsonl replay a saved run and check it matches
  python run.py report 7                the three journals of seed 7, as a report
  python run.py bots 20                 the baseline bots over 20 seeds, for balancing

The same seed, the same actions and the same loan decisions must give
identical results in every mode.
"""

import sys

import agent_api
from engine import actions, journals as journals_module, replay as replay_module
from engine.config import load_config
from engine.crops import EMPTY, OVERRIPE, READY
from engine.world import World


def scripted_day(world, agent=None):
    """
    A deliberately simple farmer, used to exercise the engine.

    Harvest what is ready, sell it, then replant. The tasks are queued, not
    performed, so the farmer has to walk between the paddies and the market
    and the day's walking is paid for out of the same 240 ticks. It is not
    clever and it is not the agent: the baseline bots that balance the
    economy arrive in milestone 10, in tests/bots.py.

    The queue is only topped up when it is empty, so a day that runs out of
    ticks finishes its work the next morning instead of piling up.

    Yesterday's harvest is sold first, then today's is cut. Selling cannot
    be queued behind a harvest in the same plan, because the quantity has to
    be named when the task is queued and nobody knows the yield until the
    crop is actually cut.
    """
    if world.farmer.queue:
        return

    plan = []
    for item, qty in sorted(world.farmer.inventory.totals().items()):
        if world.market.sell_price(item) is not None:
            plan.append({"a": "sell", "item": item, "qty": qty})

    ready = [p.id for p in world.plots if p.state in (READY, OVERRIPE)]
    if ready:
        plan.append({"a": "harvest", "plots": ready})

    empty = [p.id for p in world.plots if p.state == EMPTY]
    if empty:
        plan.append({"a": "plant", "crop": "wheat", "plots": empty})

    if agent is None:
        world.enqueue_all(plan)
    else:
        agent.act_all(plan)


def headless(seed=0, years=None, cfg=None, policy=scripted_day, quiet=False,
             logging=False, log_path=None, journals=None):
    """
    Run a whole game on a virtual clock, with no window and no network.

    Time moves only here, a day at a time, so there is no real waiting and
    the result is identical to the same run in real time.

    With logging on, the run is written to runs/ as JSON lines and can be
    replayed afterwards. The policy then goes through the agent API rather
    than the world directly, so the log holds what an agent would have
    sent.
    """
    cfg = load_config() if cfg is None else cfg
    years = cfg["time"]["run_years"] if years is None else years

    if logging:
        agent, _, world = agent_api.new_run(
            seed=seed, cfg=cfg, log_path=log_path, logging=True,
            journals=journals,
        )
    else:
        agent, world = None, World(seed=seed, cfg=cfg)
    total_ticks = world.clock.ticks_for_years(years)

    while world.clock.tick < total_ticks and not world.ended:
        if policy is not None:
            policy(world, agent)
        world.advance(world.clock.ticks_per_day)

    if world.log is not None:
        world.log.summary(world.summary())
        world.log.close()
    if world.journals is not None:
        world.journals.close()
    if not quiet:
        _print_summary(world, years)
        if world.log is not None and world.log.enabled:
            print("log written to %s" % world.log.path)
        if world.journals is not None and world.journals.enabled:
            for kind in journals_module.KINDS:
                print("%-10s %s" % (kind, world.journals.paths[kind]))
    return world


def _print_summary(world, years):
    summary = world.summary()
    print("seed %s, %s year(s), %d ticks" % (summary["seed"], years, summary["ticks"]))
    print("-" * 52)
    for key in ("days", "final_cash", "final_net_worth", "lowest_cash",
                "days_under_50", "overdue", "bankrupt", "ledger_entries",
                "farmer_walk_ticks", "farmer_work_ticks", "farmer_idle_ticks",
                "farmer_tiles_walked"):
        print("%-18s %s" % (key, summary[key]))
    print("-" * 52)
    totals = world.finance.by_category()
    for category in sorted(totals, key=lambda c: -abs(totals[c])):
        print("%-18s %+10.2f" % (category, totals[category]))


def watch(seed=0, years=None, cfg=None, policy=scripted_day, real=False):
    """
    Watch a scripted run in a window: the development mode.

    The server runs in this process, which is the only difference from
    admin mode. The window reads the same observation either way, so what
    works here works over the network.

    Two paces. By default the clock is virtual and the window drives it,
    an eighth of a day a frame, so three game years go by in a couple of
    minutes and a change can be seen working. With real=True the wall
    clock drives it at seconds_per_tick instead, which is the pace the
    server runs at and the one the farm is balanced for: a game day takes
    thirty real minutes and most frames advance no ticks at all.

    The policy runs once a game day in real mode rather than once a
    frame, because at sixty frames to a tick it would otherwise be asked
    for a plan thousands of times before anything had happened.
    """
    from server import FarmServer
    from ui.sources import LocalSource
    from ui.window import Window

    cfg = load_config() if cfg is None else cfg
    years = cfg["time"]["run_years"] if years is None else years
    farm = FarmServer(seed=seed, cfg=cfg)
    source = LocalSource(farm)

    pace = "real time" if real else "fast"
    window = Window(source, cfg=cfg,
                    title="AgriBench, seed %s (%s)" % (seed, pace))

    if real:
        minutes = cfg["time"]["ticks_per_day"] * cfg["time"]["seconds_per_tick"] / 60.0
        print("real time: %.1f s a tick, %.0f min a game day. Ctrl-C or close "
              "the window to stop." % (cfg["time"]["seconds_per_tick"], minutes))
        last_day = [farm.world.clock.day_of_run]

        def tick_and_play():
            # step() turns however much wall clock has passed into whole
            # ticks and carries the remainder, so a slow frame loses no
            # game time and a fast one invents none.
            farm.step()
            today = farm.world.clock.day_of_run
            if policy is not None and today != last_day[0]:
                last_day[0] = today
                policy(farm.world, farm.agent)
    else:
        farm.set_clock(mode="virtual")

        def tick_and_play():
            if policy is not None:
                policy(farm.world, farm.agent)
            farm.advance(cfg["time"]["ticks_per_day"] // 8)

    _run_window(window, farm, tick_and_play,
                until_tick=farm.world.clock.ticks_for_years(years))
    _print_summary(farm.world, years)
    return farm.world


def admin(url=None, key=None, cfg=None):
    """
    Open the window against a server that is already running.

    Nothing is played here: the agent is somewhere else. The owner
    watches, sets the clock and answers loan requests.
    """
    from ui.sources import HttpSource
    from ui.window import Window

    cfg = load_config() if cfg is None else cfg
    terms = cfg["server"]
    url = url or "http://%s:%d" % (terms["host"], terms["port"])
    source = HttpSource(url, key or terms["admin_key"])

    window = Window(source, cfg=cfg, title="AgriBench admin, %s" % url)
    window.run()
    return 0


def _run_window(window, farm, between_frames, until_tick=None):
    """Drive a window that owns its own clock, a frame at a time."""
    while window.running:
        between_frames()
        window.run(frames=1)
        if not window.running:
            break               # the owner closed it
        if until_tick is not None and farm.world.clock.tick >= until_tick:
            break
        if farm.world.ended:
            break
    import pygame
    pygame.quit()


def _bots(seeds, years):
    """
    The baseline bots over many seeds: the tool for tuning the economy.

    They are not the agent. What the owner is looking for here is that no
    single strategy sweeps the board, because that would mean the bank is
    either free money or a trap.
    """
    from tests import bots

    print("%d seed(s), %s year(s) each. This takes a minute." % (seeds, years))
    results = bots.tournament(seeds=seeds, years=years)
    print(bots.table(results))
    print()
    won = bots.wins(results)
    for name in sorted(won, key=lambda n: -won[n]):
        print("%-24s won %d of %d" % (name, won[name], seeds))
    if max(won.values()) == seeds:
        print("")
        print("One strategy won every seed. The economy needs tuning.")
        return 1
    return 0


def _report(target):
    """
    Print the three journals of a finished run: activity, accounts, stock.

    Takes a seed or a run log path, because the journal paths are derived
    from the log's, and a run is identified by one or the other.
    """
    if target.isdigit():
        report = journals_module.reports(seed=int(target))
    else:
        report = journals_module.reports(log_path=target)
    if not report[journals_module.ACCOUNTS]["days"] and             not report[journals_module.ACTIVITY]["days"]:
        print("no journals for %s. Looked for:" % target)
        for kind in journals_module.KINDS:
            print("  " + report["paths"][kind])
        print("Run with logging on to write them, "
              "for example: python run.py headless 7 1 --log")
        return 2
    print(journals_module.text(report))
    return 0


def _replay(path):
    """Play a saved run back and say whether it matches, line by line."""
    matches, problems = replay_module.check(path)
    world = replay_module.replay(path)
    print("replayed %s" % path)
    print("%d day(s), final net worth %.2f, cash %.2f"
          % (len(world.day_records), world.net_worth(), world.finance.cash))
    if matches:
        print("the replay matches the log exactly.")
        return 0
    print("the replay does NOT match the log:")
    for line in problems[:20]:
        print("  " + line)
    if len(problems) > 20:
        print("  ... and %d more" % (len(problems) - 20))
    return 1


def main(argv):
    if not argv:
        print(__doc__)
        return 0
    mode = argv[0]

    if mode == "headless":
        seed = int(argv[1]) if len(argv) > 1 else 0
        years = float(argv[2]) if len(argv) > 2 else None
        headless(seed=seed, years=years, logging="--log" in argv)
        return 0

    if mode == "report":
        if len(argv) < 2:
            print("report needs a seed or a log path, for example 7")
            return 2
        return _report(argv[1])

    if mode == "bots":
        seeds = int(argv[1]) if len(argv) > 1 else 20
        years = float(argv[2]) if len(argv) > 2 else 1
        return _bots(seeds, years)

    if mode == "replay":
        if len(argv) < 2:
            print("replay needs a log file, for example runs/run_7.jsonl")
            return 2
        return _replay(argv[1])

    if mode == "watch":
        rest = [a for a in argv[1:] if not a.startswith("--")]
        seed = int(rest[0]) if rest else 0
        years = float(rest[1]) if len(rest) > 1 else None
        watch(seed=seed, years=years, real="--real" in argv)
        return 0

    if mode == "server":
        from server import serve
        seed = int(argv[1]) if len(argv) > 1 else 0
        serve(seed=seed, resume="--fresh" not in argv)
        return 0

    if mode == "admin":
        url = argv[1] if len(argv) > 1 else None
        return admin(url=url)

    print("Unknown mode %r. Modes: headless, server, admin, watch, replay, "
          "report, bots." % (mode,))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
