"""
Owns: plots and the crop life cycle.

A plot runs: locked, empty, growing, ready, overripe. Planting pays the seed
cost and takes 1 tick. Growth is measured in ticks so the growth bar is
smooth, while the rules stay in whole days.

A ready crop may wait for the configured grace period unharmed. After that it
loses a quarter of its yield for each further whole day, down to nothing, so a
late farmer is punished in proportion.

The season's crop yield multiplier is applied at harvest, using the month the
crop is harvested in. See DECISIONS.md, entry 8.
"""

LOCKED = "locked"
EMPTY = "empty"
GROWING = "growing"
READY = "ready"
OVERRIPE = "overripe"


class Plot(object):
    """One paddy square."""

    def __init__(self, plot_id, cfg, clock, unlocked):
        self.id = plot_id
        self.cfg = cfg
        self.clock = clock
        self.unlocked = unlocked
        self.paid = 0            # what was paid to unlock it, for the appraisal
        self.crop = None
        self.planted_tick = None
        self.ready_tick = None

    # ---------------------------------------------------------------- state

    @property
    def state(self):
        if not self.unlocked:
            return LOCKED
        if self.crop is None:
            return EMPTY
        if self.clock.tick < self.ready_tick:
            return GROWING
        if self.extra_days() > 0:
            return OVERRIPE
        return READY

    def growth_percent(self):
        """0 to 100 across the growth time."""
        if self.crop is None:
            return 0
        span = self.ready_tick - self.planted_tick
        if span <= 0:
            return 100
        done = self.clock.tick - self.planted_tick
        return int(max(0, min(100, round(100.0 * done / span))))

    def growth_stage(self):
        """Which growth sprite to draw: 1 to stages, then 'ripe' or 'overripe'."""
        if self.crop is None:
            return None
        if self.state == OVERRIPE:
            return "overripe"
        if self.state == READY:
            return "ripe"
        stages = self.cfg["crops"][self.crop]["growth_stages"]
        share = self.growth_percent() / 100.0
        return min(stages, int(share * stages) + 1)

    def ready_in_ticks(self):
        if self.crop is None:
            return None
        return max(0, self.ready_tick - self.clock.tick)

    def days_waiting(self):
        """Whole days the crop has stood ready."""
        if self.crop is None or self.clock.tick < self.ready_tick:
            return 0
        return (self.clock.tick - self.ready_tick) // self.clock.ticks_per_day

    def extra_days(self):
        """Days past the grace period, which is what costs yield."""
        grace = self.cfg["plots"]["overripe_grace_days"]
        return max(0, self.days_waiting() - grace)

    def overripe_multiplier(self):
        """The share of the yield still left after waiting too long."""
        loss = self.cfg["plots"]["overripe_loss_per_day"] * self.extra_days()
        return max(0.0, 1.0 - loss)

    # ------------------------------------------------------------- actions

    def plant(self, crop):
        """Start a crop. The caller has already taken the seed cost."""
        spec = self.cfg["crops"][crop]
        self.crop = crop
        self.planted_tick = self.clock.tick
        self.ready_tick = self.clock.tick + spec["growth_days"] * self.clock.ticks_per_day

    def expected_yield(self, season_multiplier=1.0):
        """What harvesting now would give, after season and overripe losses."""
        if self.crop is None:
            return 0
        base = self.cfg["crops"][self.crop]["yield_per_plot"]
        return int(base * season_multiplier * self.overripe_multiplier())

    def harvest(self, season_multiplier=1.0):
        """Clear the plot and return (crop, quantity)."""
        crop = self.crop
        amount = self.expected_yield(season_multiplier)
        self.crop = None
        self.planted_tick = None
        self.ready_tick = None
        return (crop, amount)

    # ------------------------------------------------------------- reading

    def observe(self):
        out = {
            "id": self.id,
            "state": self.state,
            "unlocked": self.unlocked,
            "crop": self.crop,
            "stage": self.growth_stage(),
        }
        if self.crop is not None:
            out.update({
                "percent": self.growth_percent(),
                "ready_in_ticks": self.ready_in_ticks(),
            })
            if self.state == OVERRIPE:
                out["overripe_days"] = self.extra_days()
        return out

    def inspect(self, season_multiplier=1.0):
        out = self.observe()
        if self.crop is not None:
            out.update({
                "planted_day": (self.planted_tick // self.clock.ticks_per_day) + 1,
                "days_until_ready": self.ready_in_ticks() // self.clock.ticks_per_day,
                "expected_yield": self.expected_yield(season_multiplier),
                "stage": self.growth_stage(),
            })
        return out

    def __repr__(self):
        return "<Plot %d %s%s>" % (
            self.id, self.state, " " + self.crop if self.crop else "",
        )


class Plots(object):
    """The paddies: every plot, and the price of unlocking the next one."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        total = cfg["plots"]["total"]
        unlocked = cfg["plots"]["unlocked_at_start"]
        self.plots = [
            Plot(i + 1, cfg, clock, unlocked=(i < unlocked)) for i in range(total)
        ]

    def __iter__(self):
        return iter(self.plots)

    def __len__(self):
        return len(self.plots)

    def get(self, plot_id):
        """A plot by its 1-based id, or None."""
        if 1 <= plot_id <= len(self.plots):
            return self.plots[plot_id - 1]
        return None

    @property
    def unlocked(self):
        return [p for p in self.plots if p.unlocked]

    def next_locked(self):
        for plot in self.plots:
            if not plot.unlocked:
                return plot
        return None

    def next_unlock_cost(self):
        """
        The price of the next plot, or None if all are unlocked.

        Plot 7 costs 80, and each further plot costs 40 more than the one
        before: 80, 120, 160, 200, 240, 280.
        """
        bought = sum(1 for p in self.plots if p.unlocked) - self.cfg["plots"]["unlocked_at_start"]
        if self.next_locked() is None:
            return None
        return (self.cfg["plots"]["first_extra_cost"]
                + self.cfg["plots"]["cost_increment"] * bought)

    def unlock_next(self, paid):
        """Unlock the next plot. The caller has already taken payment."""
        plot = self.next_locked()
        if plot is None:
            return None
        plot.unlocked = True
        plot.paid = paid
        return plot

    def paid_total(self):
        """What the farm paid for land, which the bank appraises at 70 percent."""
        return sum(p.paid for p in self.plots)

    def idle_count(self):
        return sum(1 for p in self.plots if p.state == EMPTY)

    def observe(self):
        """
        Every plot, locked ones included.

        The window draws the locked squares too, and the agent is better
        told that plot 9 exists and is locked than left to infer it from a
        gap in the numbering.
        """
        return [p.observe() for p in self.plots]
