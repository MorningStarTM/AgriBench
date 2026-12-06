"""
Owns: the action handlers the agent and the admin both call.

Every action returns the same shape, so the agent can always read its own
errors:

    {"ok": bool, "message": str, "ticks_used": int, "cash_change": float}

An invalid action never crashes the sim. It returns ok false with a plain
message, consumes nothing and costs no ticks.

A handler takes effect at once, wherever the farmer is standing. The walking
is the queue's job, not the handler's: world.enqueue() turns an action into a
task, destination() below says where that task has to happen, and the farmer
walks there before the handler runs. Keeping the two apart means a test can
call a handler directly without placing the farmer first.

WHERE names the zone each action happens in, so adding one is a handler and
a line in that table and nothing else.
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
        # Dated at the cut, so a crop left in the cart ages from the day
        # it was harvested rather than the day it was finally unloaded.
        taken, left = world.farmer.inventory.add_up_to_capacity(
            crop, amount, made_day=world.clock.day_of_run)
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
    # Goods that were already ageing keep the day they were made, so a
    # trip through the farmer's cart never makes food younger.
    stored, message = world.storage.store(
        building, item, qty, day=world.farmer.inventory.made_day.get(item)
    )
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
    made_day = world.storage.oldest_day(building, item)
    taken, message = world.storage.take(building, item, qty)
    if not taken:
        return fail(message)
    world.farmer.inventory.add(item, taken, made_day=made_day)
    ticks = world.cfg["farmer"]["unload_ticks"]
    return ok("Took %d %s from the %s" % (taken, item, _label(building)), ticks)


# -------------------------------------------------------------------- market

def load(world, item, qty):
    """
    Move goods from the inventory into the vehicle, at the shed.

    Nothing is sold here and no money changes hands. The load sits in the
    vehicle until it is sent, and still counts as the farm's goods.
    """
    qty = int(qty)
    if qty <= 0:
        return fail("Nothing to load")
    have = world.farmer.inventory.count(item)
    if have < qty:
        return fail("Not carrying enough %s: need %d, have %d" % (item, qty, have))

    # The age travels with the goods. Without this, running a crop
    # through the cart into the bay would reset its clock, and the way to
    # beat spoilage would be to keep moving things.
    loaded, error = world.dispatch.load(
        item, qty, made_day=world.farmer.inventory.made_day.get(item))
    if error:
        return fail(error)
    world.farmer.inventory.remove(item, loaded)
    return ok("Loaded %d %s at the shed; %d of %d waiting for the %s"
              % (loaded, item, world.dispatch.bay_used,
                 world.dispatch.bay_capacity, _label(world.farmer.vehicle)),
              world.cfg["farmer"]["load_ticks"])


def unload(world):
    """Take the waiting goods back out of the loading bay, into the inventory."""
    cargo = dict(world.dispatch.bay)
    if not cargo:
        return fail("Nothing is waiting in the loading bay")
    room = world.farmer.inventory.free
    if sum(cargo.values()) > room:
        return fail("Carrying too much to take the load back: need room for %d, have %d"
                    % (sum(cargo.values()), room))

    taken, error = world.dispatch.unload()
    if error:
        return fail(error)
    for name in sorted(taken):
        qty, made_day = taken[name]
        world.farmer.inventory.add(name, qty, made_day=made_day)
    return ok("Unloaded %s" % _describe(dict(
                  (k, v[0]) for k, v in taken.items())),
              world.cfg["farmer"]["unload_ticks"])


def dispatch(world):
    """
    Send the vehicle to market with whatever it is holding.

    The farmer waves it off and is free again on the same tick. The sale
    happens when the vehicle arrives, at the prices of that moment, and
    the money comes home with it.
    """
    round_trip, error = world.dispatch.send()
    if error:
        return fail(error)
    return ok("Sent the %s to market with %s; back in %d ticks"
              % (_label(world.farmer.vehicle),
                 _describe(world.dispatch.cargo), round_trip), 0)


def sell(world, item, qty):
    """
    Load one item and send the vehicle off with it, in one action.

    This is the short way round, and what an agent that does not care
    about packing a full load should use. load and dispatch together do
    the same thing and let several items share one trip, which is worth
    real money when the vehicle is small and the road is long.

    The money does not arrive here. It arrives when the vehicle does, so
    this returns no cash change; the ledger records the sale on the tick
    of the sale.
    """
    result = load(world, item, qty)
    if not result["ok"]:
        return result
    if world.dispatch.away:
        # Already on the road. The load waits in the bay and goes on the
        # next trip, which the vehicle starts by itself when it gets in.
        return result
    sent = dispatch(world)
    if not sent["ok"]:
        return sent
    sent["ticks_used"] = result["ticks_used"]
    return sent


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


# ---------------------------------------------------------------------- bank

def bank_apply(world, amount, months):
    """
    Apply for a loan at the bank.

    In auto mode the formula answers at once and the money is in cash by
    the time this returns. In manual mode the answer is pending: the owner
    decides from the admin window and the agent reads the result in a later
    observation, under the bank's requests.
    """
    request, message = world.bank.apply(world, amount, months)
    if request is None:
        return fail(message)
    ticks = world.cfg["farmer"]["load_ticks"]
    if request.status == "approved":
        return ok("%s (request %d)" % (message, request.id), ticks, request.granted)
    if request.status == "rejected":
        return fail("The bank said no: %s" % request.reason, ticks)
    return ok("Request %d is with the bank: %s" % (request.id, message), ticks)


def bank_repay(world, loan_id, amount):
    """Pay a loan down early, which is allowed at any time with no fee."""
    before = world.finance.cash
    done, message = world.bank.repay(world, loan_id, amount)
    if not done:
        return fail(message)
    ticks = world.cfg["farmer"]["load_ticks"]
    return ok(message, ticks, world.finance.cash - before)


# ---------------------------------------------------------------- processing

def process(world, building, recipe, batches=1):
    """
    Load inputs into a processing building and start the batches.

    The inputs come out of the inventory the moment the action is accepted.
    If any of them is short the action fails and nothing is taken, so a
    half loaded recipe can never swallow the farmer's goods.
    """
    plant, error = _processor(world, building)
    if error:
        return fail(error)
    batches = int(batches)
    if batches <= 0:
        return fail("No batches to start")

    needed = plant.inputs_for(recipe, batches)
    if needed is None:
        return fail("There is no recipe called %r. Recipes: %s" % (
            recipe, ", ".join(sorted(world.cfg["processing"]["recipes"])),
        ))
    if recipe not in plant.recipes:
        return fail("The %s does not make %s. It makes: %s"
                    % (_label(building), recipe, ", ".join(plant.recipes)))
    if batches > plant.free_slots:
        return fail("The %s holds %d batches and %d are already in it"
                    % (_label(building), plant.max_batches, len(plant.batches)))

    short = []
    for item, qty in sorted(needed.items()):
        have = world.farmer.inventory.count(item)
        if have < qty:
            short.append("%s: need %d, carrying %d" % (item, qty, have))
    if short:
        return fail("Missing inputs for %d %s batch(es): %s"
                    % (batches, recipe, "; ".join(short)))

    started, message = plant.start(recipe, batches)
    if not started:
        return fail(message)
    for item, qty in sorted(needed.items()):
        world.farmer.inventory.remove(item, qty)

    ticks = world.cfg["processing"]["recipes"][recipe]["ticks"]
    return ok("Started %d %s batch(es) in the %s, %d ticks each"
              % (batches, recipe, _label(building), ticks),
              world.cfg["farmer"]["load_ticks"] * batches)


def collect_product(world, building):
    """Take finished goods out of a processing building."""
    plant, error = _processor(world, building)
    if error:
        return fail(error)
    waiting = plant.waiting()
    if not waiting:
        return fail("There is nothing finished in the %s" % _label(building))

    room = world.farmer.inventory.free
    if room <= 0:
        return fail("Carrying too much to collect from the %s" % _label(building))

    taken, made_days = plant.collect(room)
    for item, qty in sorted(taken.items()):
        world.farmer.inventory.add(item, qty, made_day=made_days.get(item))

    message = "Collected %s from the %s" % (_describe(taken), _label(building))
    left = plant.waiting()
    if left:
        message += "; %s still waiting, no room to carry it" % _describe(left)
    return ok(message, world.cfg["farmer"]["unload_ticks"])


# ------------------------------------------------------- building and buying

def build(world, building):
    """
    Put up a building, paying coins from cash and materials from the cart.

    Materials are bought at the market and carried home, so a build also
    needs vehicle space and a trip. Nothing is taken unless everything is
    there.
    """
    raise_it, cost, error = _buildable(world, building)
    if error:
        return fail(error)

    short = _missing(world, cost)
    if short:
        return fail("Cannot build the %s: %s" % (_label(building), "; ".join(short)))

    coins = money(cost.get("coins", 0))
    if coins:
        paid, message = world.finance.spend(coins, "buildings",
                                            "built the %s" % _label(building))
        if not paid:
            return fail(message)
    _take_materials(world, cost)
    raise_it(coins)
    return ok("Built the %s for %s" % (_label(building), _cost_text(cost)),
              world.cfg["farmer"]["load_ticks"], -coins)


def upgrade(world, building):
    """Raise a storage building to its next tier. Same rule as building."""
    store_building = world.storage.buildings.get(building)
    if store_building is None:
        return fail("There is no building called %r. Storage: %s"
                    % (building, ", ".join(sorted(world.storage.buildings))))
    if not store_building.owned:
        return fail("The %s is not built yet" % _label(building))

    cost = store_building.next_tier_cost()
    if cost is None:
        return fail("The %s is already at its highest tier" % _label(building))

    short = _missing(world, cost)
    if short:
        return fail("Cannot upgrade the %s: %s" % (_label(building), "; ".join(short)))

    coins = money(cost.get("coins", 0))
    if coins:
        paid, message = world.finance.spend(coins, "buildings",
                                            "upgraded the %s" % _label(building))
        if not paid:
            return fail(message)
    _take_materials(world, cost)
    was = store_building.capacity
    store_building.set_tier(store_building.tier + 1, coins)
    return ok("Upgraded the %s: capacity %d to %d"
              % (_label(building), was, store_building.capacity),
              world.cfg["farmer"]["load_ticks"], -coins)


def buy_vehicle(world, vehicle):
    """
    Swap vehicles at the market, trading the old one in.

    Goods already in the cart move across, so a swap never destroys them.
    A smaller vehicle that cannot hold them is refused instead.
    """
    kinds = world.cfg["vehicles"]["kinds"]
    if vehicle not in kinds:
        return fail("There is no vehicle called %r. Vehicles: %s"
                    % (vehicle, ", ".join(sorted(kinds))))
    farmer = world.farmer
    if vehicle == farmer.vehicle:
        return fail("The farmer already has a %s" % _label(vehicle))
    if world.dispatch.away:
        return fail("The %s is away at the market and cannot be traded in"
                    % _label(farmer.vehicle))
    if world.dispatch.waiting():
        return fail("There are goods waiting at the shed; clear them before "
                    "trading the %s in" % _label(farmer.vehicle))

    trade_in = farmer.trade_in_value()
    price = money(kinds[vehicle]["price"])
    due = money(max(0.0, price - trade_in))
    if kinds[vehicle]["capacity"] < farmer.inventory.used:
        return fail("A %s carries %d and the cart holds %d: unload first"
                    % (_label(vehicle), kinds[vehicle]["capacity"],
                       farmer.inventory.used))

    if due:
        paid, message = world.finance.spend(
            due, "vehicle_purchase",
            "bought a %s, traded in the %s" % (_label(vehicle), _label(farmer.vehicle))
        )
        if not paid:
            return fail(message)
    farmer.set_vehicle(vehicle, price)
    return ok("Bought a %s for %s after trading in the old one"
              % (_label(vehicle), _plain(due)),
              world.cfg["farmer"]["load_ticks"], -due)


# ------------------------------------------------------------------- animals

def upgrade_trough(world, pen):
    """
    Buy a bigger trough for one pen, so a full feeder lasts longer.

    This is what an absence costs. The animals eat at the same rate
    whatever the trough, so a bigger one buys time away rather than
    cheaper feed, and it has to be filled before it is worth anything.
    """
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if not target.built:
        return fail("The %s has not been built" % _label(pen))

    cost = target.next_trough_cost()
    if cost is None:
        return fail("The %s already has the biggest trough, %d day(s)"
                    % (_label(pen), target.trough_days))

    paid, message = world.finance.spend(
        cost, "buildings", "bigger trough for the %s" % _label(pen))
    if not paid:
        return fail(message)

    was = target.trough_days
    target.upgrade_trough()
    return ok("Bigger trough in the %s: a full feeder now lasts %d day(s), was %d"
              % (_label(pen), target.trough_days, was),
              world.cfg["farmer"]["load_ticks"], -cost)


def feed(world, pen, qty=None):
    """
    Refill a feeder from the inventory.

    Home grown wheat and corn count as feed, at the rate the config gives,
    so the farmer need not buy feed at all. Whatever is poured in is used
    best first: plain feed before crops, so the crops stay sellable.
    """
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if target.count == 0:
        return fail("There are no animals in the %s to feed" % _label(pen))

    values = world.cfg["feed"]["feed_value"]
    room = target.full_feeder() - target.feed_units
    if room <= 0:
        return fail("The feeder in the %s is already full" % _label(pen))

    used = {}
    poured = 0.0
    budget = float(qty) if qty is not None else None
    for item in sorted(values, key=lambda i: (values[i], i)):
        have = world.farmer.inventory.count(item)
        while have > 0 and poured + 1e-9 < room:
            if budget is not None and sum(used.values()) >= budget:
                break
            poured += target.pour_feed(values[item])
            world.farmer.inventory.remove(item, 1)
            used[item] = used.get(item, 0) + 1
            have -= 1

    if not used:
        return fail("Not carrying anything that can be fed to the %s" % _label(pen))
    ticks = world.cfg["farmer"]["feed_ticks"]
    return ok("Fed the %s with %s; the feeder lasts %.1f day(s)"
              % (_label(pen), _describe(used), target.feeder_days_left()), ticks)


def clean(world, pen):
    """Muck the pen out, which puts cleanliness back to full."""
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if target.cleanliness >= world.cfg["feed"]["cleanliness_start"]:
        return fail("The %s is already clean" % _label(pen))
    target.clean()
    return ok("Cleaned the %s" % _label(pen), world.cfg["farmer"]["clean_ticks"])


def vaccinate(world, pen):
    """Halve the death risk, for one batch or for a set number of days."""
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if target.count == 0:
        return fail("There are no animals in the %s to vaccinate" % _label(pen))
    if target.vaccinated():
        return fail("The %s is already vaccinated" % _label(pen))

    cost = target.vaccine_cost()
    paid, message = world.finance.spend(
        cost, "medicine", "vaccinated %d %s" % (target.count, target.kind)
    )
    if not paid:
        return fail(message)
    target.vaccinate()
    return ok("Vaccinated %d %s for %s" % (target.count, target.kind, _plain(cost)),
              world.cfg["farmer"]["vaccinate_ticks"], -cost)


def collect(world, pen):
    """Take the eggs or milk waiting in a pen into the inventory."""
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if not target.pending:
        return fail("There is nothing waiting in the %s" % _label(pen))

    taken = {}
    for item in sorted(target.pending):
        room = world.farmer.inventory.free
        if room <= 0:
            break
        # Oldest first, and the cart carries on ageing it from the day it
        # was laid. Collecting must never make an egg younger, or leaving
        # it in the coop and fetching it later would beat fetching it now.
        got, made_day = target.take(item, min(room, target.pending[item]))
        if got:
            world.farmer.inventory.add(item, got, made_day=made_day)
            taken[item] = got

    left = target.pending

    if not taken:
        return fail("Carrying too much to collect from the %s" % _label(pen))
    message = "Collected %s from the %s" % (_describe(taken), _label(pen))
    if left:
        message += "; left %s behind, no room to carry it" % _describe(left)
    return ok(message, world.cfg["farmer"]["collect_ticks"])


def buy_animal(world, pen, animal=None, count=1):
    """Buy long lived animals into a pen that has been built."""
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    count = int(count)
    if count <= 0:
        return fail("No animals to buy")
    if animal is not None and animal != target.kind:
        return fail("The %s holds %s, not %s" % (_label(pen), target.kind, animal))
    if target.batched:
        return fail("Broilers are bought as a batch: use start_batch")
    if count > target.free:
        return fail("The %s has room for %d more, not %d"
                    % (_label(pen), target.free, count))

    unit = world.cfg["animals"][target.kind]["cost"]
    cost = money(unit * count)
    paid, message = world.finance.spend(
        cost, "animals_bought", "bought %d %s" % (count, target.kind)
    )
    if not paid:
        return fail(message)
    added, why = target.add(count, unit)
    if not added:
        world.finance.earn(cost, "animals_bought", "refund: " + why)
        return fail(why)
    return ok("Bought %d %s for %s" % (count, target.kind, _plain(cost)),
              world.cfg["farmer"]["batch_ticks"], -cost)


def start_batch(world, pen, count):
    """Buy a batch of chicks into the broiler house."""
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if not target.batched:
        return fail("The %s is not a batch pen: use buy_animal" % _label(pen))
    if target.count:
        return fail("The %s still holds %d birds from the last batch"
                    % (_label(pen), target.count))

    count = int(count)
    if count <= 0:
        return fail("No chicks to buy")
    if count > target.free:
        return fail("The %s holds %d birds at most, not %d"
                    % (_label(pen), target.overfill_limit, count))

    unit = world.cfg["animals"][target.kind]["cost"]
    cost = money(unit * count)
    paid, message = world.finance.spend(
        cost, "animals_bought", "started a batch of %d chicks" % count
    )
    if not paid:
        return fail(message)
    target.add(count, unit)
    target.batch_started_day = world.clock.day_of_run
    target.vaccinated_batch = False
    return ok("Started a batch of %d chicks for %s" % (count, _plain(cost)),
              world.cfg["farmer"]["batch_ticks"], -cost)


def sell_batch(world, pen):
    """
    Sell the surviving birds of a batch.

    The buyer collects at the pen, so this is the one sale that does not
    need a trip to the market and does not move the market price.
    """
    target, error = _pen(world, pen)
    if error:
        return fail(error)
    if not target.batched:
        return fail("The %s does not sell in batches" % _label(pen))
    if not target.animals:
        return fail("The %s is empty" % _label(pen))

    today = world.clock.day_of_run
    days = target.batch_days_done(today)
    wanted = world.cfg["animals"][target.kind]["batch_days"]
    if days < wanted:
        return fail("The batch is %d day(s) old: it is sold at %d days"
                    % (days, wanted))

    birds = len(target.remove_all())
    price = world.cfg["animals"][target.kind]["sale_price"]
    revenue = money(price * birds)
    world.finance.earn(revenue, "sales", "sold a batch of %d birds" % birds)
    return ok("Sold %d bird(s) for %s" % (birds, _plain(revenue)),
              world.cfg["farmer"]["batch_ticks"], revenue)


def wait(world, ticks):
    """The farmer does nothing for a while."""
    ticks = int(ticks)
    if ticks < 0:
        return fail("Cannot wait for a negative number of ticks")
    return ok("Waited %d tick(s)" % ticks, ticks)


def clear_queue(world):
    """
    Drop every queued task.

    The task being worked on now is already out of the queue, so this stops
    what comes next without undoing what is half done.
    """
    dropped = world.farmer.clear_queue()
    return ok("Dropped %d queued task(s)" % dropped)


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
    "clear_queue": clear_queue,
    "feed": feed,
    "clean": clean,
    "vaccinate": vaccinate,
    "collect": collect,
    "buy_animal": buy_animal,
    "start_batch": start_batch,
    "sell_batch": sell_batch,
    "process": process,
    "collect_product": collect_product,
    "build": build,
    "upgrade": upgrade,
    "buy_vehicle": buy_vehicle,
    "upgrade_trough": upgrade_trough,
    "load": load,
    "unload": unload,
    "dispatch": dispatch,
    "bank_apply": bank_apply,
    "bank_repay": bank_repay,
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


# --------------------------------------------------------------- where to go

# The zone an action happens in. Anything not named here needs no walking,
# or works out its own target below.
WHERE = {
    # Selling happens at the shed, because the vehicle goes to market, not
    # the farmer. Buying still costs a trip: the farmer walks up to the
    # road gate and meets the market there.
    "sell": "vehicle_shed",
    "load": "vehicle_shed",
    "unload": "vehicle_shed",
    "buy": "market_gate",
    "buy_vehicle": "market_gate",
    "buy_plot": "paddies",
    "bank_apply": "bank",
    "bank_repay": "bank",
    "feed": None,            # pen comes from the action
    "upgrade_trough": None,
    "clean": None,
    "vaccinate": None,
    "collect": None,
    "start_batch": None,
    "sell_batch": None,
    "buy_animal": None,
}

# Actions the farmer performs where he stands.
NO_WALK = ("wait", "clear_queue", "dispatch")

# Actions that happen on the spot and return their answer at once,
# instead of being queued for the farmer to walk to. Lives here, with the
# handlers, because two copies of this list in two other files is two
# chances for them to disagree about what is instant.
INSTANT = ("clear_queue",)


def destination(world, action):
    """
    Where the farmer must stand to perform this action.

    Returns (tiles, error). tiles is a list of tiles any one of which will
    do, or None when the action needs no walking. error is a plain message
    when the action names a place the map does not have, which is caught
    here rather than after a pointless walk.
    """
    name = action.get("a")
    if name in NO_WALK:
        return (None, None)

    grid = world.grid
    reach = world.cfg["farmer"]["interaction_range"]

    if name in ("plant", "harvest"):
        ids = _as_list(action.get("plots"))
        if not ids:
            return (None, "No plots given")
        tiles = set()
        for plot_id in ids:
            rect = grid.plot_rect(_as_int(plot_id))
            if rect is None:
                return (None, "The map has no plot %r" % (plot_id,))
            tiles.update(grid.standing_tiles(rect, reach))
        if not tiles:
            return (None, "There is nowhere to stand beside those plots")
        return (sorted(tiles), None)

    if name in ("store", "take", "process", "collect_product", "build", "upgrade"):
        zone = action.get("building")
    elif name in WHERE and WHERE[name] is None:
        zone = action.get("pen")
    else:
        zone = WHERE.get(name)

    if zone is None:
        return (None, "%s does not say where it should happen" % (name,))
    rect = grid.rect_of(zone)
    if rect is None:
        return (None, "The map has no %s" % (str(zone).replace("_", " "),))
    tiles = grid.standing_tiles(rect, reach)
    if not tiles:
        return (None, "There is nowhere to stand beside the %s"
                % str(zone).replace("_", " "))
    return (tiles, None)


# ------------------------------------------------------------------- helpers

def _processor(world, name):
    """A processing building by name, or a plain message saying why not."""
    plant = world.processing.get(name)
    if plant is None:
        return (None, "There is no processing building called %r. Buildings: %s"
                % (name, ", ".join(world.processing.names())))
    if not plant.built:
        return (None, "The %s is not built yet" % _label(name))
    return (plant, None)


def _buildable(world, name):
    """
    Whatever can be built under this name, with what it costs.

    Processing buildings, storage buildings and animal sheds are all put up
    the same way, so one action covers all three and the agent does not
    have to know which kind a name is. Returns (raise_it, cost, error),
    where raise_it(coins) is what actually puts the building up once the
    cost has been checked and taken.
    """
    plant = world.processing.get(name)
    if plant is not None:
        if plant.built:
            return (None, None, "The %s is already built" % _label(name))
        return (plant.build, plant.build_cost(), None)

    store_building = world.storage.buildings.get(name)
    if store_building is not None:
        if store_building.owned:
            return (None, None, "The %s is already built" % _label(name))
        cost = store_building.next_tier_cost()
        return (lambda coins: store_building.set_tier(1, coins), dict(cost or {}), None)

    pen = world.pens.get(name)
    if pen is not None:
        if pen.built:
            return (None, None, "The %s is already built" % _label(name))

        return (pen.build, dict(pen.spec["pen_build_cost"]), None)

    known = sorted(set(world.processing.names())
                   | set(world.storage.buildings)
                   | set(world.pens.names()))
    return (None, None, "There is nothing called %r to build. Buildings: %s"
            % (name, ", ".join(known)))


def _missing(world, cost):
    """What is short of a cost, as plain lines, or an empty list."""
    short = []
    coins = money(cost.get("coins", 0))
    if coins and world.finance.cash < coins:
        short.append("need %s in cash, have %s"
                     % (_plain(coins), _plain(world.finance.cash)))
    for item, qty in sorted(cost.items()):
        if item == "coins":
            continue
        have = world.farmer.inventory.count(item)
        if have < qty:
            short.append("need %d %s, carrying %d" % (qty, item, have))
    return short


def _take_materials(world, cost):
    for item, qty in sorted(cost.items()):
        if item != "coins":
            world.farmer.inventory.remove(item, qty)


def _cost_text(cost):
    parts = []
    if cost.get("coins"):
        parts.append(_plain(cost["coins"]))
    for item, qty in sorted(cost.items()):
        if item != "coins":
            parts.append("%d %s" % (qty, item))
    return ", ".join(parts)


def _pen(world, name):
    """The pen by name, or a plain message saying why not."""
    pen = world.pens.get(name)
    if pen is None:
        return (None, "There is no pen called %r. Pens: %s"
                % (name, ", ".join(world.pens.names())))
    if not pen.built:
        return (None, "The %s has not been built yet" % _label(name))
    return (pen, None)


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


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
