"""
Owns: cash, the ledger, overdue amounts, net worth and the reports.

Every coin in or out is written to the ledger with the day, the tick, a
signed amount, a category and a short note. Nothing else in the engine may
change cash: that is what makes the money conserved test meaningful.

Three ways money moves:

  earn(...)   money in. Always succeeds.
  spend(...)  money out by choice. Fails and changes nothing if the cash is
              not there, because cash can never go below zero.
  charge(...) money out that is not a choice, such as the daily running cost
              or a loan installment. Pays what it can and returns the rest as
              overdue. Mandatory costs are never skipped.

Money is rounded to 2 decimal places on every entry, so a long run cannot
drift away from the sum of its own ledger. See DECISIONS.md, entry 5.
"""


def money(amount):
    """Round a coin amount the one way the whole engine agrees on."""
    return round(float(amount) + 0.0, 2)


class LedgerEntry(object):
    """One coin movement. Positive is money in, negative is money out."""

    __slots__ = ("tick", "day", "month", "amount", "category", "note")

    def __init__(self, tick, day, month, amount, category, note):
        self.tick = tick
        self.day = day
        self.month = month
        self.amount = amount
        self.category = category
        self.note = note

    def as_dict(self):
        return {
            "tick": self.tick,
            "day": self.day,
            "month": self.month,
            "amount": self.amount,
            "category": self.category,
            "note": self.note,
        }

    def __repr__(self):
        return "<%+.2f %s day %d: %s>" % (
            self.amount, self.category, self.day, self.note,
        )


class Finance(object):
    """
    The farm's books: cash on hand, the full ledger and what is overdue.

    The clock is passed in so every entry can be stamped with the tick it
    took effect, which is what lets a replay reproduce a run exactly.
    """

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.categories = set(cfg["finance"]["categories"])
        self.start_cash = money(cfg["finance"]["start_cash"])
        self.cash = self.start_cash
        self.entries = []
        self.overdue = money(0)       # mandatory costs the farm could not pay
        self.lowest_cash = self.cash  # for the run summary
        self.days_under_50 = 0

    # ------------------------------------------------------------- movement

    def earn(self, amount, category, note=""):
        """Money in. Returns the amount recorded."""
        amount = money(amount)
        if amount < 0:
            raise ValueError("earn needs a positive amount, got %r" % (amount,))
        if amount == 0:
            return money(0)
        self._record(amount, category, note)
        return amount

    def can_afford(self, amount):
        return self.cash + 1e-9 >= money(amount)

    def spend(self, amount, category, note=""):
        """
        Money out by choice.

        Returns (ok, message). On failure nothing is recorded and nothing is
        consumed, and the message names the shortfall so the agent can see
        its own error.
        """
        amount = money(amount)
        if amount < 0:
            raise ValueError("spend needs a positive amount, got %r" % (amount,))
        if amount == 0:
            return (True, "")
        if not self.can_afford(amount):
            return (False, "Not enough cash: need %s, have %s" % (
                _plain(amount), _plain(self.cash),
            ))
        self._record(-amount, category, note)
        return (True, "")

    def charge(self, amount, category, note=""):
        """
        Money out that is not a choice: the daily running cost, an installment.

        Pays as much as the cash allows, adds the rest to overdue and returns
        the overdue part. The cost is never silently skipped.
        """
        amount = money(amount)
        if amount <= 0:
            return money(0)
        paid = money(min(self.cash, amount))
        if paid > 0:
            self._record(-paid, category, note)
        short = money(amount - paid)
        if short > 0:
            self.overdue = money(self.overdue + short)
        return short

    def settle_overdue(self, category="running_cost", note="overdue caught up"):
        """Pay down overdue amounts with whatever cash is on hand."""
        if self.overdue <= 0 or self.cash <= 0:
            return money(0)
        paid = money(min(self.cash, self.overdue))
        self._record(-paid, category, note)
        self.overdue = money(self.overdue - paid)
        return paid

    def _record(self, signed_amount, category, note):
        if category not in self.categories:
            raise ValueError(
                "unknown ledger category %r. Add it to config finance.categories."
                % (category,)
            )
        self.cash = money(self.cash + signed_amount)
        if self.cash < 0:
            # Guarded by spend() and charge(); reaching here is a bug, not a
            # game state, so fail loudly rather than carry negative cash.
            raise AssertionError("cash went below zero: %r" % (self.cash,))
        self.entries.append(LedgerEntry(
            tick=self.clock.tick,
            day=self.clock.day_of_run,
            month=self.clock.month,
            amount=money(signed_amount),
            category=category,
            note=note,
        ))
        if self.cash < self.lowest_cash:
            self.lowest_cash = self.cash

    # -------------------------------------------------------------- reading

    def end_of_day(self):
        """Record the day's cash stress for the run summary."""
        if self.cash < 50:
            self.days_under_50 += 1

    def total_recorded(self):
        """The sum of every ledger entry. Must equal cash minus start_cash."""
        return money(sum(entry.amount for entry in self.entries))

    def by_category(self, first_day=None, last_day=None):
        """Totals per category, optionally for a day range, for the reports."""
        totals = {}
        for entry in self.entries:
            if first_day is not None and entry.day < first_day:
                continue
            if last_day is not None and entry.day > last_day:
                continue
            totals[entry.category] = money(
                totals.get(entry.category, 0) + entry.amount
            )
        return totals

    def net_cash_flow(self, first_day=None, last_day=None):
        return money(sum(self.by_category(first_day, last_day).values()))

    def recent(self, days=30):
        """The ledger for the last `days` days, for the admin inspector."""
        first = max(1, self.clock.day_of_run - days + 1)
        return [e.as_dict() for e in self.entries if e.day >= first]

    def net_worth(self, goods_value, asset_value, debt):
        """
        networth = cash + goods + assets - debt

        Goods at today's market price, assets at purchase cost with living
        animals only, debt including overdue amounts.
        """
        return money(self.cash + goods_value + asset_value - debt)

    def liquid_net_worth(self, goods_value, debt):
        """What the farm could pay today: cash plus goods minus debt."""
        return money(self.cash + goods_value - debt)

    def observe(self):
        """The money block the agent sees."""
        return {"cash": self.cash, "overdue": self.overdue}


def _plain(amount):
    """Format a coin amount for a message: 90 rather than 90.0."""
    rounded = money(amount)
    if abs(rounded - int(rounded)) < 1e-9:
        return str(int(rounded))
    return ("%.2f" % rounded).rstrip("0").rstrip(".")
