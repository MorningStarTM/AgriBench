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

from engine.clock import Clock
from engine.crops import Plots
from engine.farmer import Farmer
from engine.finance import Finance, money
from engine.market import Market
from engine.storage import Storage


class World(object):
    """One farm, one run."""

    def __init__(self, seed=0, cfg=None):
        from engine.config import load_config

        self.seed = seed
        self.cfg = load_config() if cfg is None else cfg

        # The world's own generator. Never the global random module, so two
        # worlds in one process cannot disturb each other's sequence.
        self.rng = random.Random(seed)

        self.clock = Clock(self.cfg)
        self.finance = Finance(self.cfg, self.clock)
        self.farmer = Farmer(self.cfg, self.clock)
        self.plots = Plots(self.cfg, self.clock)
        self.storage = Storage(self.cfg, self.clock)
        self.market = Market(self.cfg, self.clock, self.rng)

        self.bankrupt = False
        self.ended = False
        self.day_stats = _blank_day_stats()
        self.day_records = []
        self.month_records = []

        # Day 1 opens like any other day, minus the overnight steps.
        self.market.record_history()

    # ------------------------------------------------------------ advancing

    def advance(self, ticks):
        """
        Move the world forward by this many ticks.

        Walks day boundaries one at a time so the start of day, end of day
        and end of month work always happens in the right order, however
        large the step.
        """
        if ticks < 0:
            raise ValueError("cannot advance by a negative number of ticks")
        remaining = int(ticks)
        while remaining > 0 and not self.ended:
            step = min(remaining, self.clock.ticks_left_in_day)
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

        Milestone 2 fills this in with walking and acting. Until then the
        farmer simply idles, which the run summary counts.
        """
        self.farmer.idle_ticks += ticks

    # ------------------------------------------------------- day boundaries

    def start_of_day(self):
        """The overnight steps, in the order the specification fixes."""
        self.day_stats = _blank_day_stats()

        # 1. Prices move.
        self.market.start_of_day()

        # 2. Stored goods age and spoil.
        lost = self.storage.spoil_all(self.clock.day_of_run)
        self.day_stats["spoiled"] = lost

        # 3. The animal death check.                      (milestone 4)
        # 4. Feed is eaten, eggs and milk are produced.    (milestone 4)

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
        self.day_records.append(self.day_record())

    def end_of_month(self):
        """Installments, late fees and the monthly report."""
        # Bank installments, late fees and seizure.        (milestone 6)
        self.month_records.append(self.month_report())

    # -------------------------------------------------------------- season

    def season(self):
        """This month's row of the risk calendar."""
        return self.cfg["seasonal_calendar"][self.clock.month]

    def crop_yield_multiplier(self):
        return self.season()["crop_yield"]

    # ------------------------------------------------------------ valuation

    def goods_value(self):
        """Stored goods plus what the farmer carries, at today's prices."""
        total = self.storage.goods_value(self.market.price_of)
        for item, qty in self.farmer.inventory.totals().items():
            total = money(total + qty * self.market.price_of(item))
        return total

    def asset_value(self):
        """Assets at purchase cost: land, buildings, animals, vehicle."""
        total = money(self.plots.paid_total())
        for building in self.storage.buildings.values():
            total = money(total + building.paid_total)
        total = money(total + self.farmer.paid_for_vehicle)
        # Animals and processing buildings join in milestones 4 and 5.
        return total

    def debt(self):
        """Loan balances plus overdue amounts. Loans arrive in milestone 6."""
        return money(self.finance.overdue)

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
            "farmer_idle_ticks": self.farmer.idle_ticks,
            "ledger_entries": len(self.finance.entries),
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
            "market": self.market.inspect() if admin else self.market.observe(),
            "season": {
                "month": self.clock.month,
                "crop_yield": self.crop_yield_multiplier(),
            },
            "last_results": [],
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
    return {"spoiled": {}, "deaths": {}, "overdue_added": 0}
