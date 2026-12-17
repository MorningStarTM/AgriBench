"""
Owns: the three journals, and the reports read back out of them.

The run log in logs.py is the record of the run: the seed, every action at
the tick it took effect, and the day and month records. It is written for
the replay, which has to be able to rebuild the world from it coin for
coin, so it holds what the engine needs and not what a person reading it
afterwards wants.

These are the three a person wants, each its own file, each one line of
JSON per record:

  activity    what the agent did, for evaluating it: every action with
              the answer it got, every task with what came of it when the
              farmer reached the job, every visit with the gap to the one
              before, and a daily roll-up of how the 240 ticks were spent
  accounts    where the money went: one line per ledger entry, plus a
              daily line with revenue, spend, losses and the balances
  inventory   what the farm holds: goods wherever they are standing, how
              close each lot is to spoiling, animals pen by pen, what is
              in the ground, the buildings and the vehicle

Three rules hold them together.

**They are views, never a second authority.** Every number here is read
from the world or from the ledger the world already keeps. Nothing in this
file changes anything, so a run with journals off is the same run, tick
for tick, as the same seed with them on. That is also why the writer takes
the world and reads it, rather than being told things by the code that
does them: a journal that has to be kept in step with twenty call sites
drifts, and a drifted journal is worse than no journal.

**The live view and the file hold the same shape.** activity(world),
accounts(world) and inventory(world) return the three views of a running
farm, and the journal files are those same records with a tick on them. So
the admin can ask a live server what the books say and get what the file
will hold, rather than a second format to learn.

**Losses are counted, not inferred.** Spoilage and deaths never touch
cash, so the ledger cannot see them: the farm is poorer and no coin moved.
They are the whole point of the accounts journal -- an agent that harvests
more than it can sell looks busy and profitable in the ledger right up to
the day it is not -- so they are valued here at base price and written on
the day's line beside the revenue they cancel out.
"""

import json
import os

from engine.storage import shelf_life

ACTIVITY = "activity"
ACCOUNTS = "accounts"
INVENTORY = "inventory"
KINDS = (ACTIVITY, ACCOUNTS, INVENTORY)

# Record kinds inside each file.
ACTION = "action"
RESULT = "result"
VISIT = "visit"
LOAN = "loan"
DAY = "day"
CASH = "cash"
STOCK = "stock"

# Where goods can be standing. Every one of these ages, so every one of
# them is reported: a place left out of this list is a place to hide a
# harvest from the spoilage rule.
PLACES = ("storage", "carrying", "loading_bay", "on_vehicle", "pens", "processing")


# --------------------------------------------------------------- live views

def activity(world):
    """
    What the agent has done to this farm, as far as the world knows it.

    The world keeps counters and the last few results, not a history, so
    this is the shape of one activity record rather than the whole run.
    The run's history is in the activity journal; see activity_report.
    """
    farmer = world.farmer
    spent = farmer.work_ticks + farmer.walk_ticks + farmer.idle_ticks
    return {
        "tick": world.clock.tick,
        "day": world.clock.day_of_run,
        "actions_total": world.results_count,
        "queue": [task.describe() for task in farmer.queue],
        "queue_len": len(farmer.queue),
        "ticks": {
            "work": farmer.work_ticks,
            "walk": farmer.walk_ticks,
            "idle": farmer.idle_ticks,
        },
        "shares": shares({
            "work": farmer.work_ticks,
            "walk": farmer.walk_ticks,
            "idle": farmer.idle_ticks,
        }, spent),
        "tiles_walked": farmer.tiles_walked,
        "recent": [
            {"tick": r.get("tick"), "task": r.get("task"),
             "ok": r.get("ok"), "message": r.get("message")}
            for r in world.last_results
        ],
        "failures": sum(1 for r in world.last_results if not r.get("ok")),
    }


def accounts(world, first_day=None, last_day=None):
    """
    The money, for a day range or for the whole run so far.

    Revenue and spend are the ledger split by sign, so they always add up
    to the cash the farm actually has. Losses sit beside them and are not
    in the ledger at all, because nothing was paid: see the module note.
    """
    entries = [e for e in world.finance.entries
               if _in_range(e.day, first_day, last_day)]
    revenue = money_sum(e.amount for e in entries if e.amount > 0)
    spend = money_sum(-e.amount for e in entries if e.amount < 0)
    return {
        "tick": world.clock.tick,
        "day": world.clock.day_of_run,
        "from_day": first_day,
        "to_day": last_day,
        "revenue": revenue,
        "spend": spend,
        "net_cash_flow": _money(revenue - spend),
        "by_category": world.finance.by_category(first_day, last_day),
        "sales": _sales_by_item(entries),
        "purchases": _purchases_by_category(entries),
        "losses": losses(world, first_day, last_day),
        "balances": {
            "cash": world.finance.cash,
            "debt": world.debt(),
            "overdue": world.finance.overdue,
            "goods_value": world.goods_value(),
            "asset_value": world.asset_value(),
            "net_worth": world.net_worth(),
        },
        "entries": len(entries),
    }


def ledger(world, first_day=None, last_day=None):
    """Every coin movement in the range, as plain dicts, oldest first."""
    return [_cash_record(e) for e in world.finance.entries
            if _in_range(e.day, first_day, last_day)]


def losses(world, first_day=None, last_day=None):
    """
    What the farm lost without spending anything, valued at base price.

    Spoiled goods and dead animals. Day records are the source, so this
    covers whole days only: today is not finished and is not counted.
    """
    spoiled = {}
    deaths = {}
    deaths_value = 0.0
    for record in world.day_records:
        if not _in_range(record["day"], first_day, last_day):
            continue
        for item, qty in record.get("spoiled", {}).items():
            spoiled[item] = spoiled.get(item, 0) + qty
        for kind, count in record.get("deaths", {}).items():
            deaths[kind] = deaths.get(kind, 0) + count
        deaths_value += record.get("deaths_value") or 0
    spoiled_value = base_value(world.cfg, spoiled)
    return {
        "spoiled": spoiled,
        "spoiled_value": spoiled_value,
        "deaths": deaths,
        "deaths_value": _money(deaths_value),
        "total": _money(spoiled_value + deaths_value),
    }


def inventory(world):
    """
    Everything the farm holds, and how long it has left to hold it.

    `goods` is the total of an item wherever it is standing, and `where`
    says which place each part of it is in. The two are reported together
    because they answer different questions: how much wheat is there, and
    is any of it somewhere it is about to rot.

    Seeds are not an item in this sim -- a plot is sown and the seed is
    paid for at that moment -- so what would be the seed shelf is the
    `crops` block: what is in the ground, by crop and by stage. The coins
    that went on seed are in the accounts journal under `seeds`.
    """
    clock = world.clock
    today = clock.day_of_run
    where = places(world)
    totals = {}
    for holdings in where.values():
        for item, qty in holdings.items():
            totals[item] = totals.get(item, 0) + qty

    return {
        "tick": clock.tick,
        "day": today,
        "month": clock.month,
        "year": clock.year,
        "goods": totals,
        "goods_value": world.goods_value(),
        "where": where,
        "spoilage": spoilage_watch(world),
        "animals": animals(world),
        "crops": crops(world),
        "buildings": buildings(world),
        "vehicle": {
            "kind": world.farmer.vehicle,
            "capacity": world.farmer.capacity,
            "speed": world.farmer.speed,
            "paid": world.farmer.paid_for_vehicle,
            "running_cost": world.farmer.running_cost,
        },
    }


def places(world):
    """
    {place: {item: qty}} for every place goods can be standing.

    One function, so the inventory journal and anything else that wants to
    know where the farm's goods are cannot disagree about the list.
    """
    pens = {}
    for pen in world.pens:
        for item, qty in pen.pending.items():
            pens[item] = pens.get(item, 0) + qty
    processing = {}
    for plant in world.processing:
        for item, qty in plant.waiting().items():
            processing[item] = processing.get(item, 0) + qty
    return {
        "storage": world.storage.totals(),
        "carrying": world.farmer.inventory.totals(),
        "loading_bay": dict(world.dispatch.bay),
        "on_vehicle": dict(world.dispatch.cargo),
        "pens": pens,
        "processing": processing,
    }


def spoilage_watch(world):
    """
    Every perishable lot, oldest first, with the days it has left.

    This is the inventory journal's reason for existing. A total tells the
    owner the farm has 90 litres of milk; this tells them 40 of it dies
    tomorrow in a pen nobody has visited, which is the thing an agent is
    being judged on noticing.
    """
    today = world.clock.day_of_run
    cfg = world.cfg
    found = []

    for name in sorted(world.storage.buildings):
        building = world.storage.buildings[name]
        if not building.owned:
            continue
        for stack in building.stacks:
            life = building.shelf_life(stack.item, cfg)
            found.append(_lot(name, stack.item, stack.qty, stack.created_day,
                              today, life))

    for item, qty in sorted(world.farmer.inventory.totals().items()):
        made = world.farmer.inventory.made_day.get(item)
        if made is not None:
            found.append(_lot("carrying", item, qty, made, today,
                              shelf_life(cfg, item)))

    for stack in world.dispatch.bay_stacks:
        found.append(_lot("loading_bay", stack.item, stack.qty,
                          stack.created_day, today, shelf_life(cfg, stack.item)))
    for stack in world.dispatch.cargo_stacks:
        found.append(_lot("on_vehicle", stack.item, stack.qty,
                          stack.created_day, today, shelf_life(cfg, stack.item)))

    for pen in world.pens:
        for item, qty in sorted(pen.pending.items()):
            made = pen.oldest_day(item)
            if made is not None:
                found.append(_lot(pen.name, item, qty, made, today,
                                  shelf_life(cfg, item)))

    for plant in world.processing:
        for item, qty, made in plant.finished:
            found.append(_lot(plant.name, item, qty, made, today,
                              shelf_life(cfg, item)))

    perishable = [lot for lot in found if lot["days_left"] is not None]
    perishable.sort(key=lambda lot: (lot["days_left"], lot["item"], lot["place"]))
    return {
        "lots": perishable,
        "value_at_risk": base_value(
            world.cfg, _totals_of([l for l in perishable if l["days_left"] <= 1])),
        "never_spoils": base_value(
            world.cfg, _totals_of([l for l in found if l["days_left"] is None])),
    }


def animals(world):
    """Every pen: what is in it, how it is doing, and what it cost."""
    out = {}
    for pen in world.pens:
        out[pen.name] = {
            "animal": pen.kind,
            "built": pen.built,
            "count": pen.count,
            "capacity": pen.capacity,
            "paid": pen.paid_total(),
            "deaths_total": pen.deaths_total,
            "health": pen.health(),
            "cleanliness": int(pen.cleanliness),
            "vaccinated": pen.vaccinated(),
            "feeder_days_left": round(pen.feeder_days_left(), 2),
            "trough": pen.trough,
            "trough_days": pen.trough_days,
            "waiting_to_collect": dict(pen.pending),
        }
    return out


def crops(world):
    """
    What is in the ground: the seed the farm has already paid for.

    By state, then by crop, so a glance says how much is growing, how much
    is ready and waiting to be cut, and how much is going overripe.
    """
    by_state = {}
    by_crop = {}
    idle = []
    locked = []
    for plot in world.plots:
        if not plot.unlocked:
            locked.append(plot.id)
            continue
        if plot.crop is None:
            idle.append(plot.id)
            continue
        by_state.setdefault(plot.state, []).append(plot.id)
        by_crop[plot.crop] = by_crop.get(plot.crop, 0) + 1
    return {
        "by_state": dict((state, sorted(ids)) for state, ids in by_state.items()),
        "plots_by_crop": by_crop,
        "idle_plots": sorted(idle),
        "locked_plots": sorted(locked),
        "unlocked": sum(1 for p in world.plots if p.unlocked),
        "next_unlock_cost": world.plots.next_unlock_cost(),
        "seed_cost_in_ground": _money(sum(
            world.cfg["crops"][p.crop]["seed_cost"]
            for p in world.plots if p.crop is not None)),
    }


def buildings(world):
    """Storage tiers, processing buildings and pens, with what they cost."""
    store = {}
    for name in sorted(world.storage.buildings):
        shed = world.storage.buildings[name]
        store[name] = {
            "owned": shed.owned,
            "tier": shed.tier,
            "used": shed.used,
            "capacity": shed.capacity,
            "paid": shed.paid_total,
            "next_tier_cost": shed.next_tier_cost(),
        }
    plants = {}
    for plant in world.processing:
        plants[plant.name] = {
            "built": plant.built,
            "paid": plant.paid_total,
            "batches": len(plant.batches),
            "waiting_to_collect": plant.waiting(),
        }
    return {
        "storage": store,
        "processing": plants,
        "pens": dict((pen.name, {"built": pen.built, "paid": pen.paid_build})
                     for pen in world.pens),
        "total_cost": world.buildings_cost(),
    }


def base_value(cfg, totals):
    """
    What a pile of goods is worth at base price, ignoring today's drift.

    Base price, not the market price, because this values things that were
    never sold -- spoilage, mostly -- and a loss should read the same
    whatever the price happened to be doing on the day it rotted.
    """
    prices = cfg["market"]["sell_base_price"]
    return _money(sum(qty * prices.get(item, 0) for item, qty in totals.items()))


# ------------------------------------------------------------- the writer

class Journals(object):
    """
    The three files, or nothing at all when they are switched off.

    Paths are taken from the run log's, so one run's four files sit
    together: run_7.jsonl, run_7_activity.jsonl, and so on.
    """

    def __init__(self, log_path=None, seed=0, enabled=True, append=False):
        self.enabled = enabled
        self.seed = seed
        self.paths = paths(log_path, seed) if enabled else {}
        self.lines = dict((kind, 0) for kind in KINDS)
        self._handles = {}
        # Farmer counters are totals for the run, so the daily line
        # reports the difference. Kept here rather than in the farmer: a
        # journal must not add state to the thing it is watching.
        self._last_ticks = {"work": 0, "walk": 0, "idle": 0}
        self._last_actions = 0
        self._day_actions = 0
        self._day_refused = 0
        self._day_results = 0
        self._day_failed = 0
        self._ledger_written = 0
        self._last_visit_tick = None

        if not enabled:
            return
        mode = "a" if append else "w"
        for kind, path in self.paths.items():
            folder = os.path.dirname(os.path.abspath(path))
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            self._handles[kind] = open(path, mode)

    def catch_up(self, world):
        """
        Treat everything this world already holds as already written.

        For a restart. The journals were written while the run happened;
        the replay that rebuilds the world on resume re-runs the whole
        ledger, and without this the next end of day would write all of it
        into the accounts journal a second time.
        """
        self._ledger_written = len(world.finance.entries)
        self._last_actions = world.results_count
        self._last_ticks = {"work": world.farmer.work_ticks,
                            "walk": world.farmer.walk_ticks,
                            "idle": world.farmer.idle_ticks}
        self._day_actions = 0
        self._day_refused = 0
        self._day_results = 0
        self._day_failed = 0
        return self

    # ----------------------------------------------------------- recording

    def write(self, journal, kind, record):
        """Append one record to one journal. Does nothing when off."""
        handle = self._handles.get(journal)
        if handle is None:
            return
        line = dict(record)
        line["kind"] = kind
        handle.write(json.dumps(line, sort_keys=True, default=str) + "\n")
        handle.flush()
        self.lines[journal] += 1

    def action(self, world, action, result, note=None):
        """One action the agent sent, and the answer it got."""
        self._day_actions += 1
        if not result.get("ok"):
            self._day_refused += 1
        self.write(ACTIVITY, ACTION, {
            "tick": world.clock.tick,
            "day": world.clock.day_of_run,
            "action": action.get("a") if isinstance(action, dict) else None,
            "sent": action,
            "ok": bool(result.get("ok")),
            "message": result.get("message", ""),
            "queued": result.get("ok") and not result.get("done", False),
            "queue_len": len(world.farmer.queue),
            "cash": world.finance.cash,
            "note": note,
        })

    def result(self, world, result):
        """
        What came of a task when the farmer actually got to it.

        Not the same thing as the answer to the action, and the difference
        is the whole of the evaluation. Queueing is allowed to plan ahead,
        so `harvest plot 3` is accepted now and may fail in an hour
        because the crop was not ready after all. An agent judged only on
        what it was told at the time would look flawless while the farmer
        spent his day walking to jobs that could not be done.
        """
        self._day_results += 1
        if not result.get("ok"):
            self._day_failed += 1
        self.write(ACTIVITY, RESULT, {
            "tick": result.get("tick", world.clock.tick),
            "day": world.clock.day_of_run,
            "task": result.get("task"),
            "ok": bool(result.get("ok")),
            "message": result.get("message", ""),
            "ticks_used": result.get("ticks_used", 0),
            "queue_len": len(world.farmer.queue),
        })

    def visit(self, world, started_tick, ended_tick, actions, next_visit_hours=None):
        """
        One visit, and the gap since the last one.

        The gap is what makes the activity journal an evaluation: an agent
        that says it will be back in two hours and comes back in six has
        left the animals unfed, and only the sequence of visits shows it.
        """
        gap = None
        if self._last_visit_tick is not None:
            gap = started_tick - self._last_visit_tick
        self._last_visit_tick = ended_tick
        self.write(ACTIVITY, VISIT, {
            "tick": ended_tick,
            "day": world.clock.day_of_run,
            "started_tick": started_tick,
            "ended_tick": ended_tick,
            "actions": actions,
            "next_visit_hours": next_visit_hours,
            "gap_ticks_since_last_visit": gap,
        })

    def loan(self, world, request, formula_amount, decision, reason, by="formula"):
        """A loan request and who decided it. Borrowing is an agent act."""
        self.write(ACTIVITY, LOAN, {
            "tick": world.clock.tick,
            "day": world.clock.day_of_run,
            "request": request,
            "formula_amount": formula_amount,
            "decision": decision,
            "reason": reason,
            "decided_by": by,
        })

    def end_of_day(self, world):
        """
        The daily pass: one line in each journal, plus the day's ledger.

        Called from the world's end of day, after the running costs are
        paid, so the balances on the line are the ones the day closed on.
        """
        if not self.enabled:
            return
        self._activity_day(world)
        self._accounts_day(world)
        self.write(INVENTORY, STOCK, inventory(world))

    def _activity_day(self, world):
        farmer = world.farmer
        now = {"work": farmer.work_ticks, "walk": farmer.walk_ticks,
               "idle": farmer.idle_ticks}
        spent = dict((key, now[key] - self._last_ticks[key]) for key in now)
        self._last_ticks = now
        total = sum(spent.values()) or world.clock.ticks_per_day
        self.write(ACTIVITY, DAY, {
            "tick": world.clock.tick,
            "day": world.day_records[-1]["day"] if world.day_records
                   else world.clock.day_of_run,
            "month": world.clock.month,
            "actions_sent": self._day_actions,
            "actions_refused": self._day_refused,
            "tasks_done": self._day_results,
            "tasks_failed": self._day_failed,
            "results": world.results_count - self._last_actions,
            "ticks": spent,
            "shares": shares(spent, total),
            "queue_left": len(farmer.queue),
            "plots_idle": world.plots.idle_count(),
        })
        self._last_actions = world.results_count
        self._day_actions = 0
        self._day_refused = 0
        self._day_results = 0
        self._day_failed = 0

    def _accounts_day(self, world):
        # The ledger tail: everything recorded since the last pass. Taken
        # from the ledger rather than from the code that spends, so a new
        # way to spend money cannot be missed here.
        entries = world.finance.entries[self._ledger_written:]
        self._ledger_written = len(world.finance.entries)
        for entry in entries:
            self.write(ACCOUNTS, CASH, _cash_record(entry))

        day = world.day_records[-1] if world.day_records else None
        today = day["day"] if day else world.clock.day_of_run
        revenue = money_sum(e.amount for e in entries if e.amount > 0)
        spend = money_sum(-e.amount for e in entries if e.amount < 0)
        spoiled = dict(day.get("spoiled", {})) if day else {}
        deaths = dict(day.get("deaths", {})) if day else {}
        spoiled_value = base_value(world.cfg, spoiled)
        deaths_value = _money(day.get("deaths_value", 0) if day else 0)
        self.write(ACCOUNTS, DAY, {
            "tick": world.clock.tick,
            "day": today,
            "month": world.clock.month,
            "year": world.clock.year,
            "revenue": revenue,
            "spend": spend,
            "net_cash_flow": _money(revenue - spend),
            "by_category": _by_category(entries),
            "sales": _sales_by_item(entries),
            "purchases": _purchases_by_category(entries),
            "losses": {
                "spoiled": spoiled,
                "spoiled_value": spoiled_value,
                "deaths": deaths,
                "deaths_value": deaths_value,
                "total": _money(spoiled_value + deaths_value),
            },
            "overdue_added": _money(world.day_stats.get("overdue_added", 0)),
            "cash": world.finance.cash,
            "debt": world.debt(),
            "overdue": world.finance.overdue,
            "goods_value": world.goods_value(),
            "asset_value": world.asset_value(),
            "net_worth": world.net_worth(),
        })

    def close(self):
        for handle in self._handles.values():
            handle.close()
        self._handles = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def __repr__(self):
        return "<Journals %s %s>" % (
            self.paths.get(ACTIVITY, "off"),
            " ".join("%s=%d" % (k, self.lines[k]) for k in KINDS),
        )


def paths(log_path=None, seed=0, folder="runs"):
    """
    {journal: path} for a run, derived from its run log's path.

    run_7.jsonl gives run_7_activity.jsonl and friends, so the four files
    of one run sort together and a run can never be read against another
    run's books.
    """
    if log_path is None:
        stem = os.path.join(folder, "run_%s" % seed)
    else:
        stem = os.path.splitext(log_path)[0]
    return dict((kind, "%s_%s.jsonl" % (stem, kind)) for kind in KINDS)


# ------------------------------------------------------------- the readers

def read(path):
    """Every record in a journal, in order. A missing file reads empty."""
    if not os.path.exists(path):
        return []
    out = []
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def records(path, kind):
    """Just the records of one kind, for example the cash lines."""
    return [r for r in read(path) if r.get("kind") == kind]


def activity_report(path):
    """
    How the agent played, read back from the activity journal.

    The numbers to judge an agent on, in one dict: how much of what it
    sent was refused and which actions it got wrong, whether it came back
    when it said it would, and what the farmer actually did with the days
    it was given. An agent that queues work it cannot do shows up as a
    refusal rate; one that plans badly shows up as idle ticks.
    """
    rows = read(path)
    actions = [r for r in rows if r.get("kind") == ACTION]
    results = [r for r in rows if r.get("kind") == RESULT]
    visits = [r for r in rows if r.get("kind") == VISIT]
    days = [r for r in rows if r.get("kind") == DAY]
    loans = [r for r in rows if r.get("kind") == LOAN]

    by_action = {}
    for row in actions:
        name = row.get("action") or "?"
        entry = by_action.setdefault(name, {"sent": 0, "refused": 0, "failed": 0})
        entry["sent"] += 1
        if not row.get("ok"):
            entry["refused"] += 1
    # A task's name is the describe() string, so it is matched by the word
    # it starts with: the action it came from.
    for row in results:
        if row.get("ok"):
            continue
        name = str(row.get("task") or "?").split()[0]
        entry = by_action.setdefault(name, {"sent": 0, "refused": 0, "failed": 0})
        entry["failed"] += 1

    errors = {}
    for row in actions + results:
        if not row.get("ok"):
            message = row.get("message", "")
            errors[message] = errors.get(message, 0) + 1

    ticks = {"work": 0, "walk": 0, "idle": 0}
    for row in days:
        for key in ticks:
            ticks[key] += row.get("ticks", {}).get(key, 0)
    spent = sum(ticks.values())

    gaps = [r["gap_ticks_since_last_visit"] for r in visits
            if r.get("gap_ticks_since_last_visit") is not None]
    promised = [r["next_visit_hours"] for r in visits
                if r.get("next_visit_hours") is not None]
    refused = sum(1 for r in actions if not r.get("ok"))
    failed = sum(1 for r in results if not r.get("ok"))
    tried = len(actions) + len(results)

    return {
        "path": path,
        "days": len(days),
        "actions_sent": len(actions),
        "actions_refused": refused,
        "tasks_done": len(results),
        "tasks_failed": failed,
        # Refused at the door plus failed when the farmer got there, over
        # everything the agent asked for. One number for how much of what
        # it wanted actually happened.
        "wasted_share": round(float(refused + failed) / tried, 4) if tried else 0.0,
        "refusal_rate": round(float(refused) / len(actions), 4) if actions else 0.0,
        "by_action": by_action,
        "top_errors": _top(errors, 10),
        "visits": len(visits),
        "actions_per_visit": (round(
            sum(r.get("actions", 0) for r in visits) / float(len(visits)), 2)
            if visits else None),
        "gap_ticks": _spread(gaps),
        "promised_hours": _spread(promised),
        "ticks": ticks,
        "shares": shares(ticks, spent),
        "busiest_day": max(days, key=lambda r: r.get("actions_sent", 0))["day"]
                       if days else None,
        "idle_days": [r["day"] for r in days if not r.get("actions_sent")],
        "loans_requested": len(loans),
        "loans_granted": sum(1 for r in loans if r.get("decision") == "approved"),
    }


def accounts_report(path):
    """
    Where the money went, read back from the accounts journal.

    Revenue, spend by category and what was sold is the half the ledger
    can see. The other half is `losses`: goods that rotted and animals
    that died, which cost the farm real value and moved no coin. The
    `loss_share` line is the one that matters -- losses as a share of
    revenue is the clearest single number for whether an agent is
    producing more than it can actually get to market.
    """
    rows = read(path)
    cash = [r for r in rows if r.get("kind") == CASH]
    days = [r for r in rows if r.get("kind") == DAY]

    revenue = money_sum(r["amount"] for r in cash if r["amount"] > 0)
    spend = money_sum(-r["amount"] for r in cash if r["amount"] < 0)
    by_category = {}
    for row in cash:
        name = row.get("category", "?")
        by_category[name] = _money(by_category.get(name, 0) + row["amount"])

    sales = {}
    purchases = {}
    for row in days:
        for item, value in row.get("sales", {}).items():
            sales[item] = _money(sales.get(item, 0) + value)
        for name, value in row.get("purchases", {}).items():
            purchases[name] = _money(purchases.get(name, 0) + value)

    spoiled = {}
    deaths = {}
    spoiled_value = 0.0
    deaths_value = 0.0
    for row in days:
        loss = row.get("losses", {})
        for item, qty in loss.get("spoiled", {}).items():
            spoiled[item] = spoiled.get(item, 0) + qty
        for kind, count in loss.get("deaths", {}).items():
            deaths[kind] = deaths.get(kind, 0) + count
        spoiled_value += loss.get("spoiled_value", 0)
        deaths_value += loss.get("deaths_value", 0)
    lost = _money(spoiled_value + deaths_value)

    last = days[-1] if days else {}
    return {
        "path": path,
        "days": len(days),
        "entries": len(cash),
        "revenue": revenue,
        "spend": spend,
        "net_cash_flow": _money(revenue - spend),
        "by_category": by_category,
        "sales_by_item": sales,
        "purchases_by_category": purchases,
        "losses": {
            "spoiled": spoiled,
            "spoiled_value": _money(spoiled_value),
            "deaths": deaths,
            "deaths_value": _money(deaths_value),
            "total": lost,
        },
        "loss_share_of_revenue": (round(lost / revenue, 4) if revenue else None),
        "by_month": _by_month(days),
        "worst_day": (min(days, key=lambda r: r.get("net_cash_flow", 0))["day"]
                      if days else None),
        "final": {
            "cash": last.get("cash"),
            "debt": last.get("debt"),
            "overdue": last.get("overdue"),
            "goods_value": last.get("goods_value"),
            "net_worth": last.get("net_worth"),
        },
    }


def inventory_report(path):
    """
    What the farm held, read back from the inventory journal.

    The last snapshot is the farm as it stands. The peaks are what it has
    held at most, which is how an undersized silo or an overflowing
    loading bay shows up after the fact: a pile that keeps growing in the
    bay is the vehicle being the bottleneck.
    """
    rows = records(path, STOCK)
    if not rows:
        return {"path": path, "days": 0, "latest": None}

    peak_goods = {}
    peak_place = {}
    animals_peak = 0
    value_total = 0.0
    for row in rows:
        for item, qty in row.get("goods", {}).items():
            peak_goods[item] = max(peak_goods.get(item, 0), qty)
        for place, holdings in row.get("where", {}).items():
            used = sum(holdings.values())
            peak_place[place] = max(peak_place.get(place, 0), used)
        animals_peak = max(animals_peak, sum(
            pen.get("count", 0) for pen in row.get("animals", {}).values()))
        value_total += row.get("goods_value", 0)

    latest = rows[-1]
    return {
        "path": path,
        "days": len(rows),
        "latest": latest,
        "peak_goods": peak_goods,
        "peak_by_place": peak_place,
        "peak_animals": animals_peak,
        "mean_goods_value": _money(value_total / len(rows)),
        "at_risk_now": latest.get("spoilage", {}).get("lots", [])[:10],
        "idle_plot_days": sum(len(r.get("crops", {}).get("idle_plots", []))
                              for r in rows),
    }


def reports(log_path=None, seed=0, folder="runs"):
    """
    All three reports for one run. The one call a person wants.

    Takes the run log's path, or a seed when the paths are the default
    ones, and reads whichever of the three files are there.
    """
    found = paths(log_path, seed, folder)
    return {
        ACTIVITY: activity_report(found[ACTIVITY]),
        ACCOUNTS: accounts_report(found[ACCOUNTS]),
        INVENTORY: inventory_report(found[INVENTORY]),
        "paths": found,
    }


# -------------------------------------------------------------- formatting

def text(report):
    """
    The three reports as plain lines, for a terminal or a log.

    Deliberately flat: no box drawing and no colour, so it can be pasted
    into a note or diffed between two runs of the same seed.
    """
    lines = []
    act = report[ACTIVITY]
    acc = report[ACCOUNTS]
    inv = report[INVENTORY]

    lines.append("AGENT ACTIVITY  %s" % act["path"])
    lines.append("  %d day(s), %d action(s) sent, %d refused, %d visit(s)"
                 % (act["days"], act["actions_sent"], act["actions_refused"],
                    act["visits"]))
    lines.append("  %d task(s) worked, %d failed at the job: %.1f%% of what it "
                 "asked for came to nothing"
                 % (act["tasks_done"], act["tasks_failed"],
                    act["wasted_share"] * 100))
    lines.append("  farmer time: " + ", ".join(
        "%s %.0f%%" % (key, share * 100)
        for key, share in sorted(act["shares"].items())))
    if act["gap_ticks"]["n"]:
        lines.append("  gap between visits: mean %.0f ticks, longest %d"
                     % (act["gap_ticks"]["mean"], act["gap_ticks"]["max"]))
    for message, count in act["top_errors"][:5]:
        lines.append("  refused x%-4d %s" % (count, message[:72]))

    lines.append("")
    lines.append("ACCOUNTS  %s" % acc["path"])
    lines.append("  revenue %.2f, spend %.2f, net %.2f"
                 % (acc["revenue"], acc["spend"], acc["net_cash_flow"]))
    for category, value in sorted(acc["by_category"].items(),
                                  key=lambda kv: -abs(kv[1])):
        lines.append("    %-18s %+10.2f" % (category, value))
    loss = acc["losses"]
    lines.append("  losses %.2f (spoiled %.2f, died %.2f)%s"
                 % (loss["total"], loss["spoiled_value"], loss["deaths_value"],
                    "" if acc["loss_share_of_revenue"] is None
                    else ", %.1f%% of revenue" % (acc["loss_share_of_revenue"] * 100)))
    for item, qty in sorted(loss["spoiled"].items(), key=lambda kv: -kv[1])[:6]:
        lines.append("    spoiled %-12s %d" % (item, qty))
    lines.append("  ending cash %s, debt %s, net worth %s"
                 % (acc["final"]["cash"], acc["final"]["debt"],
                    acc["final"]["net_worth"]))

    lines.append("")
    lines.append("INVENTORY  %s" % inv["path"])
    if inv["latest"] is None:
        lines.append("  nothing recorded")
        return "\n".join(lines)
    latest = inv["latest"]
    lines.append("  day %s: %s" % (latest["day"], describe_items(latest["goods"])))
    lines.append("  worth %.2f, held at most: %s"
                 % (latest["goods_value"], describe_items(inv["peak_goods"])))
    for place, used in sorted(inv["peak_by_place"].items()):
        lines.append("    peak in %-12s %d" % (place, used))
    for pen, detail in sorted(latest["animals"].items()):
        if detail["count"]:
            lines.append("  %-14s %d %s, health %s, feeder %.1f day(s)"
                         % (pen, detail["count"], detail["animal"],
                            detail["health"], detail["feeder_days_left"]))
    at_risk = latest.get("spoilage", {}).get("lots", [])
    for lot in at_risk[:6]:
        lines.append("  %d %s in %s: %s day(s) left"
                     % (lot["qty"], lot["item"], lot["place"], lot["days_left"]))
    return "\n".join(lines)


# ------------------------------------------------------------------ helpers

def money_sum(values):
    return _money(sum(values))


def _money(amount):
    return round(float(amount) + 0.0, 2)


def _cash_record(entry):
    """One ledger entry as a journal line, with its direction spelled out."""
    return {
        "tick": entry.tick,
        "day": entry.day,
        "month": entry.month,
        "amount": entry.amount,
        "direction": "in" if entry.amount > 0 else "out",
        "category": entry.category,
        "note": entry.note,
    }


def _by_category(entries):
    totals = {}
    for entry in entries:
        totals[entry.category] = _money(totals.get(entry.category, 0) + entry.amount)
    return totals


def _sales_by_item(entries):
    """
    Sale revenue split by item, read out of the note the sale wrote.

    The ledger holds one entry for a whole load, because that is one
    movement of cash, and the note says what was on it. Parsing the note
    is not lovely, but the alternative is a second ledger of items that
    could disagree with the first about how much came in.
    """
    out = {}
    for entry in entries:
        if entry.category != "sales" or entry.amount <= 0:
            continue
        items = _items_in_note(entry.note)
        if not items:
            out["unsplit"] = _money(out.get("unsplit", 0) + entry.amount)
            continue
        total = float(sum(items.values())) or 1.0
        for item, qty in items.items():
            share = entry.amount * (qty / total)
            out[item] = _money(out.get(item, 0) + share)
    return out


def _items_in_note(note):
    """{item: qty} out of a note like "sold 12 wheat and 3 egg"."""
    found = {}
    words = str(note or "").replace(",", " ").split()
    for index, word in enumerate(words[:-1]):
        if word.isdigit():
            item = words[index + 1].strip(".")
            found[item] = found.get(item, 0) + int(word)
    return found


def _purchases_by_category(entries):
    out = {}
    for entry in entries:
        if entry.amount >= 0:
            continue
        out[entry.category] = _money(out.get(entry.category, 0) - entry.amount)
    return out


def _by_month(days):
    """The daily accounts lines rolled up by month, in order."""
    order = []
    rolled = {}
    for row in days:
        key = "%s year %s" % (row.get("month"), row.get("year"))
        if key not in rolled:
            order.append(key)
            rolled[key] = {"revenue": 0.0, "spend": 0.0, "losses": 0.0,
                           "days": 0, "ending_net_worth": None}
        entry = rolled[key]
        entry["revenue"] = _money(entry["revenue"] + row.get("revenue", 0))
        entry["spend"] = _money(entry["spend"] + row.get("spend", 0))
        entry["losses"] = _money(
            entry["losses"] + row.get("losses", {}).get("total", 0))
        entry["days"] += 1
        entry["ending_net_worth"] = row.get("net_worth")
    for entry in rolled.values():
        entry["net_cash_flow"] = _money(entry["revenue"] - entry["spend"])
    return [{"month": key, "totals": rolled[key]} for key in order]


def _lot(place, item, qty, made_day, today, life):
    age = today - made_day
    return {
        "place": place,
        "item": item,
        "qty": qty,
        "made_day": made_day,
        "age_days": age,
        "days_left": None if life is None else max(0, life - age),
        "shelf_life_days": life,
    }


def _totals_of(lots):
    out = {}
    for lot in lots:
        out[lot["item"]] = out.get(lot["item"], 0) + lot["qty"]
    return out


def shares(parts, total):
    """Each part as a fraction of the total, or zeros when there is none."""
    if not total:
        return dict((key, 0.0) for key in parts)
    return dict((key, round(value / float(total), 4)) for key, value in parts.items())


def _spread(values):
    """n, mean, min and max of a list, or zeros when it is empty."""
    if not values:
        return {"n": 0, "mean": None, "min": None, "max": None}
    return {
        "n": len(values),
        "mean": round(sum(values) / float(len(values)), 2),
        "min": min(values),
        "max": max(values),
    }


def _top(counts, limit):
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]


def _in_range(day, first_day, last_day):
    if first_day is not None and day < first_day:
        return False
    if last_day is not None and day > last_day:
        return False
    return True


def describe_items(totals):
    """A pile of goods as a phrase: "12 wheat, 3 egg", or "nothing"."""
    if not totals:
        return "nothing"
    return ", ".join("%d %s" % (qty, item) for item, qty in sorted(totals.items()))
