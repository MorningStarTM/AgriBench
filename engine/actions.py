"""
Owns: the action handlers the agent and the admin both call.

Every action returns the same shape, so the agent can always read its own
errors:

    {"ok": bool, "message": str, "ticks_used": int, "cash_change": float}

An invalid action never crashes the sim. It returns ok false with a plain
message, consumes nothing and costs no ticks.

Milestone 1 holds the crop, storage and market actions, and they take effect
at once. Milestone 2 adds the farmer walking to the right place first, the
task queue, and the walking ticks; the handlers themselves do not change,
which is why the money path lives here from the start.

Arriving later: feed, clean, vaccinate, collect, start_batch, sell_batch,
buy_animal (milestone 4), process, collect_product, build, upgrade,
buy_vehicle (milestone 5), bank_apply, bank_repay (milestone 6).
"""

from engine.crops import EMPTY, OVERRIPE, READY
from engine.finance import money

# Which ledger category a purchase at the market belongs to.
BUY_CATEGORY = {
    "feed": "feed",
    "wheat_seed": "seeds",
    "corn_seed": "seeds",
    "pumpkin_seed": "seeds",
    "broiler_chick": "animals_bought",
    "hen": "animals_bought",
    "goat": "animals_bought",
    "cow": "animals_bought",
    "vaccine": "medicine",
    "plank": "materials",
    "brick": "materials",
}


def ok(message="", ticks=0, cash_change=0):
    return {
        "ok": True,
        "message": message,
        "ticks_used": int(ticks),
        "cash_change": money(cash_change),
    }


def fail(message, ticks=0):
    return {
        "ok": False,
        "message": message,
        "ticks_used": int(ticks),
        "cash_change": money(0),
    }


# --------------------------------------------------------------------- crops

def plant(world, crop, plots):
    """
    Plant a crop in one or more plots, paying the seed cost from cash.

    Nothing is planted unless every named plot is ready for it and the cash
    covers them all, so a part-finished action can never leave the farm in a
    state the agent did not ask for.
    """
    if crop not in world.cfg["crops"]:
        return fail("There is no crop called %r" % (crop,))
    ids = _as_list(plots)
    if not ids:
        return fail("No plots given")

    targets = []
    for plot_id in ids:
        plot = world.plots.get(plot_id)
        if plot is None:
            return fail("There is no plot %r" % (plot_id,))
        if not plot.unlocked:
            return fail("Plot %d is not unlocked yet" % plot_id)
        if plot.state != EMPTY:
            return fail("Plot %d is not empty: it is %s" % (plot_id, plot.state))
        targets.append(plot)

    cost = money(world.cfg["crops"][crop]["seed_cost"] * len(targets))
    paid, message = world.finance.spend(
        cost, "seeds", "%s seed for %d plot(s)" % (crop, len(targets))
    )
    if not paid:
        return fail(message)

    for plot in targets:
        plot.plant(crop)
    ticks = world.cfg["farmer"]["plant_ticks_per_plot"] * len(targets)
    return ok("Planted %s in %d plot(s)" % (crop, len(targets)), ticks, -cost)


def harvest(world, plots):
    """
    Harvest ready plots into the farmer's inventory.

    A yield that does not fit is left behind rather than refusing the
    harvest, because the crop is already cut. The message says how much.
    """
    ids = _as_list(plots)
    if not ids:
        return fail("No plots given")

    ready = []
    for plot_id in ids:
        plot = world.plots.get(plot_id)
        if plot is None:
            return fail("There is no plot %r" % (plot_id,))
        if plot.state not in (READY, OVERRIPE):
            return fail("Plot %d is not ready: it is %s" % (plot_id, plot.state))
        ready.append(plot)

    season = world.crop_yield_multiplier()
    gathered = {}
    dropped = {}
    for plot in ready:
        crop, amount = plot.harvest(season)
        taken, left = world.farmer.inventory.add_up_to_capacity(crop, amount)
        if taken:
            gathered[crop] = gathered.get(crop, 0) + taken
        if left:
            dropped[crop] = dropped.get(crop, 0) + left

    ticks = world.cfg["farmer"]["harvest_ticks_per_plot"] * len(ready)
    message = "Harvested " + _describe(gathered) if gathered else "Harvested nothing"
    if dropped:
        message += "; left behind %s, no room to carry it" % _describe(dropped)
    return ok(message, ticks)


def buy_plot(world):
    """Unlock the next paddy plot."""
    cost = world.plots.next_unlock_cost()
    if cost is None:
        return fail("Every plot is already unlocked")
    paid, message = world.finance.spend(cost, "plots", "unlocked a new plot")
    if not paid:
        return fail(message)
    plot = world.plots.unlock_next(cost)
    return ok("Unlocked plot %d for %s" % (plot.id, _plain(cost)), 0, -cost)


# ------------------------------------------------------------------- storage

def store(world, building, item, qty):
    """Unload from the inventory into a storage building."""
    qty = int(qty)
    have = world.farmer.inventory.count(item)
    if have < qty:
        return fail("Not carrying enough %s: need %d, have %d" % (item, qty, have))
    stored, message = world.storage.store(building, item, qty)
    if not stored:
        return fail(message)
    world.farmer.inventory.remove(item, qty)
    ticks = world.cfg["farmer"]["unload_ticks"]
    return ok("Stored %d %s in the %s" % (qty, item, _label(building)), ticks)


def take(world, building, item, qty):
    """Load from a storage building into the inventory."""
    qty = int(qty)
    if qty > world.farmer.inventory.free:
        return fail("Carrying too much: only room for %d more" % world.farmer.inventory.free)
    taken, message = world.storage.take(building, item, qty)
    if not taken:
        return fail(message)
    world.farmer.inventory.add(item, taken)
    ticks = world.cfg["farmer"]["unload_ticks"]
    return ok("Took %d %s from the %s" % (taken, item, _label(building)), ticks)


# -------------------------------------------------------------------- market

def sell(world, item, qty):
    """
    Sell from the inventory at the market.

    The farmer is paid unit by unit at the falling price, so selling a lot in
    one visit earns less per unit than spreading it out.
    """
    qty = int(qty)
    # Check what the market will take before what the farmer is carrying, so
    # an unsellable item says so instead of blaming the inventory.
    if world.market.sell_price(item) is None:
        return fail("The market does not buy %s" % (item,))
    have = world.farmer.inventory.count(item)
    if have < qty:
        return fail("Not carrying enough %s: need %d, have %d" % (item, qty, have))

    revenue, message = world.market.sell(item, qty)
    if message:
        return fail(message)
    world.farmer.inventory.remove(item, qty)
    world.finance.earn(revenue, "sales", "sold %d %s" % (qty, item))
    return ok("Sold %d %s for %s" % (qty, item, _plain(revenue)), 0, revenue)


def buy(world, item, qty):
    """Buy supplies at the market, into the inventory."""
    qty = int(qty)
    if qty <= 0:
        return fail("Nothing to buy")
    cost = world.market.cost_to_buy(item, qty)
    if cost is None:
        return fail("The market does not sell %s" % (item,))
    if qty > world.farmer.inventory.free:
        return fail("Carrying too much: only room for %d more" % world.farmer.inventory.free)

    category = BUY_CATEGORY.get(item, "materials")
    paid, message = world.finance.spend(cost, category, "bought %d %s" % (qty, item))
    if not paid:
        return fail(message)
    world.farmer.inventory.add(item, qty)
    return ok("Bought %d %s for %s" % (qty, item, _plain(cost)), 0, -cost)


def wait(world, ticks):
    """The farmer does nothing for a while."""
    ticks = int(ticks)
    if ticks < 0:
        return fail("Cannot wait for a negative number of ticks")
    return ok("Waited %d tick(s)" % ticks, ticks)


# ------------------------------------------------------------------ dispatch

HANDLERS = {
    "plant": plant,
    "harvest": harvest,
    "buy_plot": buy_plot,
    "store": store,
    "take": take,
    "sell": sell,
    "buy": buy,
    "wait": wait,
}


def perform(world, action):
    """
    Run one action given as a dict with an "a" key, as the agent sends it.

    Unknown actions and bad arguments come back as ok false with a message,
    never as an exception.
    """
    if not isinstance(action, dict):
        return fail("An action must be a dict with an 'a' key")
    name = action.get("a")
    handler = HANDLERS.get(name)
    if handler is None:
        return fail("There is no action called %r. Known actions: %s" % (
            name, ", ".join(sorted(HANDLERS)),
        ))
    args = dict((k, v) for k, v in action.items() if k not in ("a", "note"))
    try:
        return handler(world, **args)
    except TypeError as error:
        return fail("Wrong arguments for %s: %s" % (name, error))


# ------------------------------------------------------------------- helpers

def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _describe(totals):
    return ", ".join("%d %s" % (qty, item) for item, qty in sorted(totals.items()))


def _label(name):
    return str(name).replace("_", " ")


def _plain(amount):
    from engine.finance import _plain as plain
    return plain(amount)
