"""
Owns: the top level World, and the one random generator a run may use.

The World holds the clock, the farmer, the plots, storage, the market and the
books, and advances them. advance(ticks) is the only way time moves. The
caller decides how many ticks to run, so the real time server and a test with
a virtual clock get identical results.

self.rng is the single source of randomness in the engine. It is seeded from
the run seed, and numbers are drawn in a fixed order, so the same seed and
the same actions always give the same run.

The order of events is fixed by the specification and must not be reordered,
because changing the order changes which random number each step receives:

  start of day   update prices, age and spoil stored goods, run the animal
                 death check, add feed and produce eggs and milk, then open
                 the day for the farmer
  end of day     pay the daily running costs, then record the day's money
  end of month   bank installments fall due, late fees apply, the monthly
                 report is written, the bank updates its view of the farm

Milestones 4 and 6 fill in the animal and bank steps. They are called in
place already so the order can never drift.
"""

import random

from engine import actions as action_handlers
from engine.animals import Pens
from engine.bank import Bank
from engine.clock import Clock
from engine.crops import Plots
from engine.dispatch import Dispatch
from engine.farmer import Farmer, Task
from engine.finance import Finance, money
from engine.gridmap import load_map
from engine.market import Market
from engine.pathfinding import find_path
from engine.processing import Processing
from engine.storage import Storage

# How many action results the observation carries back to the agent.
RESULT_HISTORY = 20


class World(object):
    """One farm, one run."""

    def __init__(self, seed=0, cfg=None):
        from engine.config import load_config

        self.seed = seed
        self.cfg = load_config() if cfg is None else cfg

        # The world's own generator. Never the global random module, so two
        # worlds in one process cannot disturb each other's sequence.
        self.rng = random.Random(seed)

        self.grid = load_map(self.cfg)
        self.clock = Clock(self.cfg)
        self.finance = Finance(self.cfg, self.clock)
        self.farmer = Farmer(self.cfg, self.clock, start=self.grid.start)
        self.plots = Plots(self.cfg, self.clock)
        self.pens = Pens(self.cfg, self.clock)
        self.processing = Processing(self.cfg, self.clock)
        self.bank = Bank(self.cfg, self.clock)
        self.storage = Storage(self.cfg, self.clock)
        self.market = Market(self.cfg, self.clock, self.rng)
        # Last, because it reads the farmer, the market and the finances.
        self.dispatch = Dispatch(self)

        self.bankrupt = False
        self.ended = False
        self.last_results = []
        self.results_count = 0     # every result ever, not just the kept ones
        self.losses = money(0)     # value of animals lost, for the report
        self._tick_offset = 0
        self.day_stats = _blank_day_stats()
        self.day_records = []
        self.month_records = []
        self.month_stats = {}
        # Set by agent_api.new_run when a run is being logged. None means
        # the engine writes nothing, which is what tests want.
        self.log = None
        # The three journals in engine/journals.py: activity, accounts and
        # inventory. Also None unless a run asked for them. They only ever
        # read this world, so a run with them on is the same run.
        self.journals = None

        # Day 1 opens like any other day, minus the overnight steps.
        self.market.record_history()

    # ------------------------------------------------------------ advancing

    def advance(self, ticks):
        """
        Move the world forward by this many ticks.

        Walks day boundaries one at a time so the start of day, end of day
        and end of month work always happens in the right order, however
        large the step.

        A step is a day-chunk, not a tick. One jump of many days is
        therefore not identical to the same days taken a tick at a time:
        the ovens and the vehicle run once per chunk, and an action
        performed inside a chunk is stamped with the tick the chunk
        began on. Catching up after a gap uses this same path, so a day
        caught up is a day as the replay plays it, which is the point --
        it is the server's own tick loop, running at a finer grain, that
        is the odd one out. See DECISIONS.md, entry 63.
        """
        if ticks < 0:
            raise ValueError("cannot advance by a negative number of ticks")
        remaining = int(ticks)
        while remaining > 0 and not self.ended:
            step = min(remaining, self.clock.ticks_left_in_day)
            # Buildings work on world ticks, not farmer ticks: bread bakes
            # while the farmer is at the market.
            self.processing.advance(step)
            # The vehicle drives on world ticks too, and always after the
            # ovens, so a loaf that finishes on the same tick the vehicle
            # arrives was not on it. Fixed order, so a replay agrees.
            self.dispatch.advance(step)
            self.work_ticks(step)
            self.clock.advance(step)
            remaining -= step
            if self.clock.is_day_start:
                self.end_of_day()
                if self.clock.is_month_end:
                    self.end_of_month()
                if not self.ended:
                    self.start_of_day()

    def work_ticks(self, ticks):
        """
        Let the farmer work the task queue for this many ticks.

        One tick is spent on exactly one of three things: finishing an
        action already under way, walking one step of a route, or idling
        because the queue is empty. The loop never leaves a tick unspent,
        so the three counters always add up to the length of the run.

        A task is routed when it reaches the front of the queue, because by
        then the farmer is wherever the task before it left him. A task
        whose place cannot be reached fails there and then, with a message
        the agent reads in the next observation, and the queue moves on
        rather than jamming.
        """
        farmer = self.farmer
        remaining = int(ticks)
        # Results are stamped with the tick they happened on, which is not
        # the clock's tick: the clock only moves once this call returns.
        self._tick_offset = 0

        while remaining > 0:
            # 1. Finish what is already being done.
            if farmer.busy_ticks > 0:
                spent = min(remaining, farmer.busy_ticks)
                farmer.busy_ticks -= spent
                farmer.work_ticks += spent
                remaining -= spent
                self._tick_offset += spent
                continue

            # 2. Nothing queued: the rest of the time is wasted.
            if not farmer.queue:
                farmer.idle_ticks += remaining
                self._tick_offset += remaining
                return

            task = farmer.queue[0]

            # 3. Work out the route the first time the task comes up.
            if task.route is None:
                goals, error = action_handlers.destination(self, task.action)
                if error is not None:
                    self._finish(task, action_handlers.fail(error))
                    continue
                if goals is None:
                    task.route = []
                else:
                    task.goals = goals
                    route = find_path(self.grid, farmer.pos, goals)
                    if route is None:
                        self._finish(task, action_handlers.fail(
                            "No route from %s to %s" % (list(farmer.pos), task.describe())
                        ))
                        continue
                    task.route = route

            # 4. Walk one tick's worth of the route.
            if task.route:
                step = min(len(task.route), farmer.speed)
                farmer.facing = _facing(farmer.pos, task.route[0])
                farmer.pos = task.route[step - 1]
                task.route = task.route[step:]
                task.walked += step
                farmer.tiles_walked += step
                farmer.walk_ticks += 1
                remaining -= 1
                self._tick_offset += 1
                continue

            # 5. Standing in the right place: do it.
            result = action_handlers.perform(self, task.action)
            farmer.busy_ticks = result["ticks_used"]
            self._finish(task, result)

    def _finish(self, task, result):
        """Take a task off the queue and keep its result for the agent."""
        self.farmer.queue.pop(0)
        result = dict(result)
        result["task"] = task.describe()
        result["tick"] = self.clock.tick + self._tick_offset
        self.last_results.append(result)
        self.results_count += 1
        if len(self.last_results) > RESULT_HISTORY:
            del self.last_results[:-RESULT_HISTORY]
        # The agent only sees the last twenty of these in its observation.
        # The activity journal keeps them all, because a task that failed
        # an hour after it was queued is exactly what an evaluation is
        # looking for and exactly what scrolls off that list.
        if self.journals is not None:
            self.journals.result(self, result)

    # ------------------------------------------------------------ the queue

    def enqueue(self, action):
        """
        Put one action on the farmer's queue.

        The action is checked now, before it is queued, so a typo comes back
        at once instead of a tick later. What is not checked now is whether
        the action will still make sense when its turn comes: the agent is
        allowed to plan ahead, and a plan that goes stale fails then, with a
        message.
        """
        if not isinstance(action, dict):
            return action_handlers.fail("An action must be a dict with an 'a' key")
        name = action.get("a")
        if name not in action_handlers.HANDLERS:
            return action_handlers.fail(
                "There is no action called %r. Known actions: %s"
                % (name, ", ".join(sorted(action_handlers.HANDLERS)))
            )

        # clear_queue is about the queue itself, so it happens at once
        # rather than waiting behind the tasks it is meant to drop.
        if name == "clear_queue":
            return action_handlers.perform(self, action)

        _, error = action_handlers.destination(self, action)
        if error is not None:
            return action_handlers.fail(error)

        queued, message = self.farmer.queue_task(Task(action))
        if not queued:
            return action_handlers.fail(message)
        return action_handlers.ok("Queued %s" % self.farmer.queue[-1].describe())

    def enqueue_all(self, actions):
        """Queue a list of actions, stopping at the first one refused."""
        results = []
        for action in actions:
            result = self.enqueue(action)
            results.append(result)
            if not result["ok"]:
                break
        return results

    # ------------------------------------------------------- day boundaries

    def start_of_day(self):
        """The overnight steps, in the order the specification fixes."""
        self.day_stats = _blank_day_stats()

        # 1. Prices move.
        self.market.start_of_day()

        # 2. Goods age and spoil, wherever they are. Not only in storage:
        #    output left in a pen, bread cooling in the bakery, goods
        #    carried in the cart and goods stacked in the loading bay all
        #    age too. If any one of them
        #    did not, it would be the place to park everything, and
        #    deciding what to do with a harvest before it goes off would
        #    stop being a decision.
        today = self.clock.day_of_run
        lost = self.storage.spoil_all(today)
        for source in (self.pens.spoil_all(today),
                       self.processing.spoil_all(today),
                       self.farmer.inventory.spoil(self.cfg, today),
                       self.dispatch.spoil(self.cfg, today)):
            for item, qty in source.items():
                lost[item] = lost.get(item, 0) + qty
        self.day_stats["spoiled"] = lost

        # 3. The animal death check. A death takes the animal's purchase
        #    cost off the books. That is a fall in net worth, not a payment,
        #    so it is counted here and not in the ledger, which holds cash
        #    movements only and has to keep matching the cash it explains.
        deaths, lost = self.pens.roll_deaths(self.rng, self.season()["death_factor"])
        self.day_stats["deaths"] = deaths
        self.day_stats["deaths_value"] = lost
        self.losses = money(self.losses + lost)

        # 4. Feed is eaten, eggs and milk are produced.
        self.day_stats["produced"] = self.pens.eat_and_produce()

        # 5. The day is open for the farmer.

    def end_of_day(self):
        """Daily running costs, then the day's record."""
        base = self.cfg["finance"]["daily_running_cost"]
        short = self.finance.charge(base, "running_cost", "daily farm running cost")
        vehicle = self.farmer.running_cost
        if vehicle > 0:
            short += self.finance.charge(
                vehicle, "vehicle_running", "running cost for the %s" % self.farmer.vehicle
            )
        self.day_stats["overdue_added"] = money(short)
        self.finance.end_of_day()
        record = self.day_record()
        self.day_records.append(record)
        if self.log is not None:
            self.log.day(record)
        # After the day record, so the journals close the day on the same
        # balances the log did and the two can never disagree.
        if self.journals is not None:
            self.journals.end_of_day(self)

    def end_of_month(self):
        """Installments, late fees, seizure, then the monthly report."""
        self.month_stats = self.bank.month_end(self)
        record = self.month_report()
        self.month_records.append(record)
        if self.log is not None:
            self.log.month(record)
        if self.bank.is_bankrupt(self):
            self.bankrupt = True
            self.ended = True

    # -------------------------------------------------------------- season

    def season(self):
        """This month's row of the risk calendar."""
        return self.cfg["seasonal_calendar"][self.clock.month]

    def crop_yield_multiplier(self):
        return self.season()["crop_yield"]

    # ------------------------------------------------------------ valuation

    def goods_value(self):
        """
        Stored goods, what the farmer carries, and what is on the vehicle.

        A cart standing in the yard loaded with wheat has not sold it yet,
        and neither has one halfway down the road, so both still count.
        """
        total = self.storage.goods_value(self.market.price_of)
        for item, qty in self.farmer.inventory.totals().items():
            total = money(total + qty * self.market.price_of(item))
        return money(total + self.dispatch.value())

    def asset_value(self):
        """Assets at purchase cost: land, buildings, animals, vehicle."""
        total = money(self.plots.paid_total())
        total = money(total + self.buildings_cost())
        total = money(total + self.farmer.paid_for_vehicle)
        total = money(total + self.pens.value())
        return total

    def debt(self):
        """Loan balances plus overdue amounts."""
        return self.bank.debt()

    def buildings_cost(self):
        """What every building standing on the farm cost, upgrades included."""
        total = money(0)
        for building in self.storage.buildings.values():
            total = money(total + building.paid_total)
        for plant in self.processing:
            total = money(total + plant.paid_total)
        for pen in self.pens:
            total = money(total + pen.paid_build)
        return total

    def stored_goods_base_value(self):
        """Stored goods at base price, which is what the bank values them at."""
        total = money(0)
        for item, qty in self.storage.totals().items():
            base = self.cfg["market"]["sell_base_price"].get(item)
            if base:
                total = money(total + qty * base)
        return money(total + self.dispatch.base_value())

    def seizable_assets(self):
        """
        What the bank could take, each with its value and how to take it.

        Cash and goods are not here: the bank seizes property, and the
        specification names a plot, an animal group or a building.
        """
        share = self.cfg["bank"]["appraisal_share"]
        found = []

        for plot in self.plots:
            if plot.unlocked and plot.paid > 0:
                found.append({
                    "name": "plot %d" % plot.id,
                    "value": money(plot.paid * share["plots"]),
                    "take": _seize_plot(plot),
                })

        for pen in self.pens:
            if pen.count:
                found.append({
                    "name": "the %s herd" % pen.name.replace("_", " "),
                    "value": money(pen.paid_total() * share["animals"]),
                    "take": _seize_herd(pen),
                })

        for plant in self.processing:
            if plant.built and plant.paid_total > 0:
                found.append({
                    "name": "the %s" % plant.name.replace("_", " "),
                    "value": money(plant.paid_total * share["buildings"]),
                    "take": _seize_processor(plant),
                })

        return found

    def net_worth(self):
        return self.finance.net_worth(self.goods_value(), self.asset_value(), self.debt())

    def liquid_net_worth(self):
        return self.finance.liquid_net_worth(self.goods_value(), self.debt())

    # ------------------------------------------------------------- records

    def day_record(self):
        """The daily log line."""
        return {
            "tick": self.clock.tick,
            "day": self.clock.day_of_run,
            "month": self.clock.month,
            "year": self.clock.year,
            "cash": self.finance.cash,
            "debt": self.debt(),
            "net_worth": self.net_worth(),
            "stock": self.storage.totals(),
            "carrying": self.farmer.inventory.totals(),
            "spoiled": dict(self.day_stats["spoiled"]),
            "deaths": dict(self.day_stats["deaths"]),
            # What the dead were worth. A record that says four hens died
            # and not what that cost cannot be added up into a loss, and
            # the loss is the reason the line is there.
            "deaths_value": self.day_stats["deaths_value"],
            "animals": self.pens.total_animals(),
            "plots_idle": self.plots.idle_count(),
        }

    def month_report(self):
        """The month end report: by category, plus the state of the farm."""
        first_day = self.clock.day_of_run - self.cfg["time"]["days_per_month"]
        last_day = self.clock.day_of_run - 1
        return {
            "tick": self.clock.tick,
            "month": self.clock.month_names[
                (self.clock.month_index - 1) % self.clock.months_per_year
            ],
            "year": self.clock.year,
            "by_category": self.finance.by_category(first_day, last_day),
            "net_cash_flow": self.finance.net_cash_flow(first_day, last_day),
            "ending_cash": self.finance.cash,
            "debt": self.debt(),
            "overdue": self.finance.overdue,
            "net_worth": self.net_worth(),
            "plots_idle": self.plots.idle_count(),
            "bank": dict(self.month_stats),
            "animals": self.pens.total_animals(),
            "animals_lost_value": self.losses,
        }

    def summary(self):
        """The run summary. Final net worth is the main score."""
        return {
            "seed": self.seed,
            "ticks": self.clock.tick,
            "days": self.clock.day_of_run - 1,
            "final_net_worth": self.net_worth(),
            "final_cash": self.finance.cash,
            "bankrupt": self.bankrupt,
            "lowest_cash": self.finance.lowest_cash,
            "days_under_50": self.finance.days_under_50,
            "overdue": self.finance.overdue,
            "loans_taken": len(self.bank.loans),
            "seizures": len(self.bank.seizures),
            "farmer_idle_ticks": self.farmer.idle_ticks,
            "farmer_walk_ticks": self.farmer.walk_ticks,
            "farmer_work_ticks": self.farmer.work_ticks,
            "farmer_tiles_walked": self.farmer.tiles_walked,
            "ledger_entries": len(self.finance.entries),
            "animals_lost_value": self.losses,
        }

    # ------------------------------------------------------------- observe

    def observe(self, admin=False):
        """
        The state the agent reads. With admin=True the hidden detail is
        included as well: price drift, pressure and, later, death risk.
        """
        out = {
            "time": self.clock.observe(),
            "money": {
                "cash": self.finance.cash,
                "debt": self.debt(),
                "net_worth": self.net_worth(),
                "overdue": self.finance.overdue,
            },
            "farmer": self.farmer.observe(),
            "plots": self.plots.observe(),
            "storage": self.storage.observe(),
            "pens": (self.pens.inspect(self.season()["death_factor"]) if admin
                     else self.pens.observe()),
            "processing": self.processing.observe(),
            "bank": (self.bank.inspect(self) if admin else self.bank.observe(self)),
            "market": self.market.inspect() if admin else self.market.observe(),
            "dispatch": self.dispatch.observe(),
            # Shelf lives, so the agent can work out what it must deal
            # with first. Goods age in the pen, the cart, the bay and
            # storage alike, so this is not a detail of one building.
            "spoilage": dict(self.cfg["spoilage"]["shelf_life_days"]),
            "season": dict(self.season(), month=self.clock.month),
            "plots_next_unlock_cost": self.plots.next_unlock_cost(),
            "last_results": list(self.last_results),
        }
        if admin or self.cfg["agent_api"]["reveal_calendar"]:
            out["risk_calendar"] = self.cfg["seasonal_calendar"]
        return out

    def __repr__(self):
        return "<World seed=%d tick=%d %s day %d of year %d cash=%s>" % (
            self.seed, self.clock.tick, self.clock.month,
            self.clock.day_of_month, self.clock.year, self.finance.cash,
        )


def _blank_day_stats():
    return {"spoiled": {}, "deaths": {}, "deaths_value": 0,
            "produced": {}, "overdue_added": 0}



def _facing(here, step):
    """Which way the farmer turns to take this step."""
    if step[0] > here[0]:
        return "right"
    if step[0] < here[0]:
        return "left"
    if step[1] < here[1]:
        return "up"
    return "down"


def _seize_plot(plot):
    def take():
        value = plot.paid
        plot.unlocked = False
        plot.paid = money(0)
        plot.crop = None
        return value
    return take


def _seize_herd(pen):
    def take():
        value = pen.paid_total()
        pen.remove_all()
        return value
    return take


def _seize_processor(plant):
    def take():
        value = plant.paid_total
        plant.built = False
        plant.paid_total = money(0)
        plant.batches = []
        plant.finished = []
        return value
    return take
