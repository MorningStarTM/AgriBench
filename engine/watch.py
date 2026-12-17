"""
Owns: the two views written for the owner rather than the agent.

The agent's observation answers "what is true right now", which is what
something deciding its next move needs. The owner is asking two different
questions, and neither is answered well by a wall of state:

  attention(world)   what needs doing, worst first, and what it will
                     cost to ignore. The thing you would otherwise get
                     by opening the window and looking at it.
  progress(world)    how the run is going. Where the farm started, where
                     it is, what it owns, and whether the line is going
                     up or down.

Both are read-only views, like everything in journals.py: nothing here
changes the world, so asking what is happening never changes what
happens. They live in their own module because they are opinionated in a
way the journals are not. A journal records; these two judge. "The hen
coop runs dry tomorrow" is a claim about what matters, and the threshold
that makes it a claim is a number somebody chose.

Those numbers are at the top of this file, not scattered through it, so
an owner who disagrees can change them in one place.
"""

from engine import journals
from engine.crops import EMPTY, OVERRIPE, READY
from engine.finance import money

# What counts as worth saying. Days, except where noted.
URGENT_SPOIL_DAYS = 1       # a lot with this long left is going today
SOON_SPOIL_DAYS = 3
URGENT_FEEDER_DAYS = 1      # a feeder with less than this starves the pen
SOON_FEEDER_DAYS = 2
DIRTY_BELOW = 40            # cleanliness, 0 to 100
LOW_CASH = 50               # the figure the run summary already tracks
BAY_FULL_SHARE = 0.8        # of the loading bay's capacity
STORE_FULL_SHARE = 0.9      # of a storage building's capacity

URGENT = "urgent"
SOON = "soon"
NOTE = "note"
ORDER = {URGENT: 0, SOON: 1, NOTE: 2}


def attention(world):
    """
    What needs doing, worst first.

    Each item says what it is, how bad it is, and where. `cost` is what
    ignoring it is worth in coins where that can be worked out, because
    "40 litres of milk spoil tomorrow" is a different sentence from "2
    eggs spoil tomorrow" and the number is the difference.
    """
    found = []
    today = world.clock.day_of_run
    cfg = world.cfg

    # ---------------------------------------------------- about to be lost
    for lot in journals.spoilage_watch(world)["lots"]:
        left = lot["days_left"]
        if left > SOON_SPOIL_DAYS:
            continue
        value = journals.base_value(cfg, {lot["item"]: lot["qty"]})
        found.append(_item(
            URGENT if left <= URGENT_SPOIL_DAYS else SOON,
            "spoilage",
            "%d %s in the %s %s" % (
                lot["qty"], lot["item"], lot["place"].replace("_", " "),
                "spoils today" if left <= 0 else
                "has %d day%s left" % (left, "" if left == 1 else "s")),
            where=lot["place"], cost=value))

    # ------------------------------------------------------------- animals
    for pen in world.pens:
        if not pen.built or not pen.count:
            continue
        days = pen.feeder_days_left()
        if days < SOON_FEEDER_DAYS:
            found.append(_item(
                URGENT if days < URGENT_FEEDER_DAYS else SOON,
                "feed",
                "the %s feeder has %.1f days of feed for %d %s"
                % (pen.name.replace("_", " "), days, pen.count, pen.kind),
                where=pen.name,
                cost=pen.paid_total()))
        if pen.cleanliness < DIRTY_BELOW:
            found.append(_item(
                SOON, "hygiene",
                "the %s is %d%% clean, which raises the death risk"
                % (pen.name.replace("_", " "), int(pen.cleanliness)),
                where=pen.name))
        if pen.pending:
            found.append(_item(
                NOTE, "collect",
                "%s waiting in the %s"
                % (journals.describe_items(dict(pen.pending)),
                   pen.name.replace("_", " ")),
                where=pen.name,
                cost=journals.base_value(cfg, dict(pen.pending))))
        if pen.batch_ready(today):
            found.append(_item(
                SOON, "batch",
                "the %s batch is ready to sell: %d birds"
                % (pen.name.replace("_", " "), pen.count),
                where=pen.name,
                cost=pen.count * cfg["market"]["sell_base_price"].get("broiler", 0)))

    # --------------------------------------------------------------- crops
    ready = [p.id for p in world.plots if p.state == READY]
    overripe = [(p.id, p.extra_days()) for p in world.plots
                if p.state == OVERRIPE]
    idle = [p.id for p in world.plots if p.unlocked and p.state == EMPTY]
    if overripe:
        grace = cfg["plots"]["overripe_grace_days"]
        worst = max(days for _, days in overripe)
        found.append(_item(
            URGENT if worst >= grace else SOON,
            "harvest",
            "%d plot(s) overripe, the worst by %d day(s) of %d before the "
            "yield starts going" % (len(overripe), worst, grace),
            where="plots %s" % ", ".join(str(i) for i, _ in overripe)))
    if ready:
        found.append(_item(
            SOON, "harvest", "%d plot(s) ready to harvest" % len(ready),
            where="plots %s" % ", ".join(str(i) for i in ready)))
    if idle:
        found.append(_item(
            NOTE, "plant", "%d unlocked plot(s) sitting empty" % len(idle),
            where="plots %s" % ", ".join(str(i) for i in idle)))

    # ---------------------------------------------------------- processing
    for plant in world.processing:
        if not plant.built:
            continue
        waiting = plant.waiting()
        if waiting:
            found.append(_item(
                NOTE, "collect",
                "%s waiting in the %s"
                % (journals.describe_items(waiting), plant.name.replace("_", " ")),
                where=plant.name,
                cost=journals.base_value(cfg, waiting)))

    # -------------------------------------------------------------- moving
    dispatch = world.dispatch
    if dispatch.bay_capacity and \
            dispatch.bay_used >= dispatch.bay_capacity * BAY_FULL_SHARE:
        found.append(_item(
            SOON, "vehicle",
            "the loading bay is %d of %d full: the %s cannot keep up"
            % (dispatch.bay_used, dispatch.bay_capacity,
               world.farmer.vehicle.replace("_", " ")),
            where="vehicle_shed"))
    if dispatch.stranded:
        found.append(_item(
            SOON, "vehicle",
            "%d load(s) have been refused for want of bay room"
            % dispatch.stranded,
            where="vehicle_shed"))

    # ------------------------------------------------------------- storage
    for name in sorted(world.storage.buildings):
        shed = world.storage.buildings[name]
        if shed.owned and shed.capacity and \
                shed.used >= shed.capacity * STORE_FULL_SHARE:
            found.append(_item(
                SOON, "storage",
                "the %s is %d of %d full"
                % (name.replace("_", " "), shed.used, shed.capacity),
                where=name))

    # --------------------------------------------------------------- money
    if world.finance.overdue > 0:
        found.append(_item(
            URGENT, "money",
            "%.2f is overdue, which the bank charges a late fee on"
            % world.finance.overdue,
            cost=world.finance.overdue))
    if world.finance.cash < LOW_CASH:
        found.append(_item(
            SOON, "money", "cash is down to %.2f" % world.finance.cash))
    pending = [r for r in world.bank.requests if r.status == "pending"]
    for request in pending:
        found.append(_item(
            URGENT, "loan",
            "loan request %d for %.2f over %d months is waiting for your "
            "decision" % (request.id, request.asked, request.months),
            where="bank"))

    # ------------------------------------------------------------- the farmer
    if not world.farmer.queue and world.farmer.busy_ticks == 0:
        found.append(_item(
            NOTE, "idle",
            "the farmer has nothing queued and is standing still"))

    found.sort(key=lambda row: (ORDER[row["level"]], -(row["cost"] or 0),
                                row["kind"], row["what"]))
    return {
        "day": today,
        "items": found,
        "urgent": sum(1 for row in found if row["level"] == URGENT),
        "soon": sum(1 for row in found if row["level"] == SOON),
        "at_risk": money(
            sum(row["cost"] or 0 for row in found if row["level"] == URGENT)),
    }


def progress(world):
    """
    How the run is going, in the terms an owner thinks in.

    Net worth is the score, so the shape of it over the months is the
    answer. Everything else here is context for why it has that shape:
    what the farm owns, what it has earned and what it has lost without
    earning anything.
    """
    start_cash = world.finance.start_cash
    now = world.net_worth()
    months = [{
        "month": "%s year %s" % (record["month"], record["year"]),
        "net_worth": record["net_worth"],
        "cash": record["ending_cash"],
        "debt": record["debt"],
        "net_cash_flow": record["net_cash_flow"],
    } for record in world.month_records]

    losses = journals.losses(world)
    books = journals.accounts(world)
    pens = dict((pen.kind, pen.count) for pen in world.pens if pen.count)

    return {
        "day": world.clock.day_of_run,
        "date": "%s %d, year %d" % (world.clock.month,
                                    world.clock.day_of_month,
                                    world.clock.year),
        "real_hours_played": round(
            world.clock.tick * world.clock.seconds_per_tick / 3600.0, 2),
        "score": {
            "net_worth": now,
            "started_with": start_cash,
            "change": money(now - start_cash),
            "multiple": (round(now / start_cash, 2) if start_cash else None),
            "cash": world.finance.cash,
            "debt": world.debt(),
            "overdue": world.finance.overdue,
            "bankrupt": world.bankrupt,
        },
        "by_month": months,
        "best_month": (max(months, key=lambda m: m["net_cash_flow"])
                       if months else None),
        "worst_month": (min(months, key=lambda m: m["net_cash_flow"])
                        if months else None),
        "earned": books["revenue"],
        "spent": books["spend"],
        "lost_without_spending": losses,
        "owns": {
            "plots_unlocked": sum(1 for p in world.plots if p.unlocked),
            "plots_total": len(world.plots),
            "animals": pens,
            "vehicle": world.farmer.vehicle,
            "buildings": sorted(
                [name for name, shed in world.storage.buildings.items()
                 if shed.owned]
                + [plant.name for plant in world.processing if plant.built]
                + [pen.name for pen in world.pens if pen.built]),
            "goods_value": world.goods_value(),
            "asset_value": world.asset_value(),
        },
        "farmer": {
            "work_ticks": world.farmer.work_ticks,
            "walk_ticks": world.farmer.walk_ticks,
            "idle_ticks": world.farmer.idle_ticks,
            "shares": journals.shares(
                {"work": world.farmer.work_ticks,
                 "walk": world.farmer.walk_ticks,
                 "idle": world.farmer.idle_ticks},
                world.farmer.work_ticks + world.farmer.walk_ticks
                + world.farmer.idle_ticks),
            "actions_total": world.results_count,
        },
        "trend": _trend(months),
    }


def text(view):
    """
    An attention view as plain lines, worst first.

    Written to be read aloud rather than parsed: the owner asked what is
    happening, and a list of sentences answers that better than a table.
    """
    items = view.get("items", [])
    if not items:
        return "Day %s: nothing needs attention." % view.get("day")
    lines = ["Day %s: %d urgent, %d soon, %d note(s)."
             % (view.get("day"), view.get("urgent", 0), view.get("soon", 0),
                len(items) - view.get("urgent", 0) - view.get("soon", 0))]
    if view.get("at_risk"):
        lines.append("About %.2f coins turn on the urgent ones."
                     % view["at_risk"])
    last = None
    for row in items:
        if row["level"] != last:
            lines.append("")
            lines.append(row["level"].upper())
            last = row["level"]
        cost = "" if not row.get("cost") else "  (%.2f)" % row["cost"]
        lines.append("  - %s%s" % (row["what"], cost))
    return "\n".join(lines)


def _item(level, kind, what, where=None, cost=None):
    return {"level": level, "kind": kind, "what": what,
            "where": where, "cost": money(cost) if cost else None}


def _trend(months):
    """Up, down or flat, from the last three months of net worth."""
    if len(months) < 2:
        return "too early to say"
    recent = [m["net_worth"] for m in months[-3:]]
    change = recent[-1] - recent[0]
    size = abs(recent[0]) or 1
    if change > size * 0.05:
        return "rising"
    if change < -size * 0.05:
        return "falling"
    return "flat"
