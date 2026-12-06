"""
Owns: ticks and the calendar.

One tick is the smallest step. 240 ticks make a day, 6 days a month, 12
months a year. The clock converts a tick count into day, month name and
year, and reports when a day or a month has just ended.

It never reads the wall clock. The caller says how many ticks to advance,
so real time mode and virtual clock mode give identical results.
"""


class Clock:
    """The sim's calendar. Holds one integer: the tick count since the run began."""

    def __init__(self, cfg):
        time_cfg = cfg["time"]
        self.ticks_per_day = time_cfg["ticks_per_day"]
        self.seconds_per_tick = float(time_cfg["seconds_per_tick"])
        self.days_per_month = time_cfg["days_per_month"]
        self.months_per_year = time_cfg["months_per_year"]
        self.month_names = list(time_cfg["month_names"])
        self.ticks_per_month = self.ticks_per_day * self.days_per_month
        self.ticks_per_year = self.ticks_per_month * self.months_per_year

        # The run may start in any month. Offsetting the month index keeps
        # the tick count itself starting at zero, which keeps logs readable.
        start = time_cfg["start_month"]
        if start not in self.month_names:
            raise ValueError(
                "start_month %r is not one of the month names" % (start,)
            )
        self.start_month_index = self.month_names.index(start)

        self.tick = 0

    # ------------------------------------------------------------ advancing

    def advance(self, ticks):
        """
        Move the clock forward and report the boundaries crossed.

        Returns (days_ended, months_ended): how many day ends and month ends
        happened inside this step. The caller runs the start-of-day and
        end-of-month work that many times, in the spec's order.
        """
        if ticks < 0:
            raise ValueError("cannot advance by a negative number of ticks")

        before_day = self.total_days
        before_month = self.total_months
        self.tick += ticks
        return (self.total_days - before_day, self.total_months - before_month)

    # -------------------------------------------------------------- reading

    @property
    def total_days(self):
        """Whole days completed since the run began."""
        return self.tick // self.ticks_per_day

    @property
    def total_months(self):
        """Whole months completed since the run began."""
        return self.tick // self.ticks_per_month

    @property
    def day_of_run(self):
        """Day number counted from 1, which is what reports and logs show."""
        return self.total_days + 1

    @property
    def day_of_month(self):
        """Day within the month, counted from 1."""
        return (self.total_days % self.days_per_month) + 1

    @property
    def month_index(self):
        """Index into month_names, taking the configured start month into account."""
        return (self.start_month_index + self.total_months) % self.months_per_year

    @property
    def month(self):
        """The current month's name, so the owner can match it to real seasons."""
        return self.month_names[self.month_index]

    @property
    def year(self):
        """
        Year of the run, counted from 1, not the calendar year.

        Year 1 is the run's first 12 months whatever month it starts in, so a
        run of 3 years is always 36 months. With the default March start that
        means December and the January after it are both year 1. See
        DECISIONS.md, entry 4.
        """
        return (self.total_months // self.months_per_year) + 1

    @property
    def ticks_left_in_day(self):
        return self.ticks_per_day - (self.tick % self.ticks_per_day)

    @property
    def is_day_start(self):
        return self.tick % self.ticks_per_day == 0

    @property
    def is_month_end(self):
        """True on the tick a month has just completed."""
        return self.tick > 0 and self.tick % self.ticks_per_month == 0

    def ticks_for_years(self, years):
        """How many ticks a run of this many years lasts."""
        return int(years * self.ticks_per_year)

    def observe(self):
        """The time block the agent sees in every observation."""
        return {
            "tick": self.tick,
            "day": self.day_of_run,
            "day_of_month": self.day_of_month,
            "month": self.month,
            "year": self.year,
            "ticks_left_in_day": self.ticks_left_in_day,
            # What a game day is worth in real time. The agent needs this
            # to judge whether it can afford to be away: everything else
            # the engine reports is in days, and days mean nothing to
            # something deciding when to come back.
            "real_minutes_a_day": round(
                self.ticks_per_day * self.seconds_per_tick / 60.0, 2),
            "seconds_per_tick": self.seconds_per_tick,
        }

    def __repr__(self):
        return "<Clock tick=%d %s day %d of year %d>" % (
            self.tick, self.month, self.day_of_month, self.year,
        )
