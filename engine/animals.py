"""
Owns: pens, the animals in them, their care and the death model.

Every animal belongs to a pen, and a pen holds one kind. The pen keeps the
things that decide whether its animals live: how much feed is in the
feeder, how clean it is, whether it is vaccinated and how full it is.

The death model, from the specification:

    p = base * season * crowding * feed * hygiene * vaccine * age

capped, and with every factor 1 when conditions are normal. Each animal
rolls once a day against its own p. The admin may see the factors; the
agent sees counts and a health summary, never the formula.

Draw order is fixed: pens in name order, and animals in the order they
joined the pen. Nothing here reads the clock except through the clock
object it is given, and nothing draws from anywhere but the world's own
generator, so a run replays exactly.
"""

from engine.storage import Stack, spoil_stacks, take_from_stacks
from engine.finance import money


class Animal(object):
    """One animal, with the day it was born and what it cost."""

    __slots__ = ("born_day", "paid")

    def __init__(self, born_day, paid):
        self.born_day = born_day
        self.paid = money(paid)

    def age_days(self, today):
        return today - self.born_day

    def __repr__(self):
        return "<Animal born day %d>" % self.born_day


class Pen(object):
    """One pen, holding one kind of animal."""

    def __init__(self, kind, cfg, clock, built=True):
        self.kind = kind
        self.cfg = cfg
        self.clock = clock
        self.spec = cfg["animals"][kind]
        self.name = self.spec["pen"]
        self.capacity = self.spec["capacity"]
        self.batched = self.spec["batched"]
        self.built = built
        self.paid_build = money(0)     # what the shed cost, for the appraisal

        self.animals = []
        self.feed_units = 0.0
        self.cleanliness = float(cfg["feed"]["cleanliness_start"])
        self.vaccinated_batch = False      # broilers: for this batch
        self.vaccine_until_day = None      # others: until this day
        self.missed_streak = 0
        self.last_missed_day = None
        self.trough = 1                    # tier, 1 based; the rest are bought

        self.deaths_total = 0
        self.born_total = 0
        # Eggs and milk waiting to be collected, as dated stacks. They
        # age where they stand: a pen is not a cold room, and output
        # nobody comes for is a loss, which is the whole reason to come.
        self.waiting = []
        self.batch_started_day = None

        start = self.spec.get("owned_at_start", 0)
        if start:
            self.add(start, self.spec["cost"], born_day=1)

    # ---------------------------------------------------------- the herd

    @property
    def count(self):
        return len(self.animals)

    @property
    def free(self):
        return self.overfill_limit - self.count

    @property
    def overfill_limit(self):
        """Pens may be over filled, up to 150 percent, at a cost in risk."""
        return int(self.capacity * self.cfg["death_model"]["crowding_overfill_limit"])

    def add(self, count, unit_cost, born_day=None):
        """Put animals in. All or nothing. Returns (ok, message)."""
        count = int(count)
        if count <= 0:
            return (False, "No animals to add")
        if not self.built:
            return (False, "The %s has not been built" % _label(self.name))
        if count > self.free:
            return (False, "The %s holds %d of %d (over filling allowed to %d): "
                           "room for %d more, tried to add %d"
                    % (_label(self.name), self.count, self.capacity,
                       self.overfill_limit, self.free, count))
        day = self.clock.day_of_run if born_day is None else born_day
        for _ in range(count):
            self.animals.append(Animal(day, unit_cost))
        self.born_total += count
        return (True, "")

    def build(self, paid):
        self.built = True
        self.paid_build = money(self.paid_build + paid)

    def remove_all(self):
        """Take every animal out, as selling a broiler batch does."""
        gone = self.animals
        self.animals = []
        self.vaccinated_batch = False
        self.batch_started_day = None
        return gone

    def paid_total(self):
        """What the animals standing here cost, which is what a death loses."""
        return money(sum(animal.paid for animal in self.animals))

    # ------------------------------------------------------------- care

    # ---------------------------------------------------------- the trough

    @property
    def troughs(self):
        return self.cfg["feed"]["troughs"]

    @property
    def trough_days(self):
        """How long a full feeder lasts here, which the farm can buy up."""
        return self.troughs[min(self.trough, len(self.troughs)) - 1]["days"]

    def next_trough_cost(self):
        """Coins for the next tier, or None at the top."""
        if self.trough >= len(self.troughs):
            return None
        return money(self.troughs[self.trough]["cost"])

    def upgrade_trough(self):
        """Move up one tier. The caller has already settled the money."""
        self.trough += 1

    def full_feeder(self):
        """
        Feed units a full feeder holds: enough for the days it should last.

        A bigger trough therefore costs more feed to fill as well as coins
        to build, so the farm has to have the stock before it can buy
        itself a long absence.
        """
        return (self.spec["feed_per_day"] * max(self.count, 1)
                * self.trough_days)

    def feeder_days_left(self):
        need = self.spec["feed_per_day"] * self.count
        if need <= 0:
            return 0.0
        return self.feed_units / need

    def pour_feed(self, units):
        """Add feed units to the feeder, up to full. Returns units taken."""
        room = max(0.0, self.full_feeder() - self.feed_units)
        taken = min(float(units), room)
        self.feed_units += taken
        return taken

    def clean(self):
        self.cleanliness = float(self.cfg["feed"]["cleanliness_start"])

    def vaccinate(self):
        """Halve the risk, for one batch or for the configured number of days."""
        if self.batched:
            self.vaccinated_batch = True
        else:
            self.vaccine_until_day = (self.clock.day_of_run
                                      + self.cfg["feed"]["vaccine_days"])

    def vaccinated(self):
        if self.batched:
            return self.vaccinated_batch
        return (self.vaccine_until_day is not None
                and self.clock.day_of_run < self.vaccine_until_day)

    def vaccine_cost(self):
        return money(self.cfg["feed"]["vaccine_cost_per_animal"] * self.count)

    @property
    def pending(self):
        """What is waiting, as plain totals, for anything that only counts."""
        totals = {}
        for stack in self.waiting:
            totals[stack.item] = totals.get(stack.item, 0) + stack.qty
        return totals

    def oldest_day(self, item):
        """The day the oldest of this item here was produced, or None."""
        days = [s.created_day for s in self.waiting if s.item == item]
        return min(days) if days else None

    def take(self, item, qty):
        """Take this many out, oldest first. Returns (taken, oldest_day)."""
        return take_from_stacks(self.waiting, item, qty)

    def collect(self):
        """Hand over everything waiting here, oldest day per item included."""
        ready = {}
        for item, qty in sorted(self.pending.items()):
            ready[item] = (qty, self.oldest_day(item))
        self.waiting = []
        return ready

    def spoil(self, cfg, today):
        """
        Destroy what has sat here too long. Returns {item: lost}.

        Same rule and same shelf life as a storage building with no
        multiplier, because a pen keeps nothing cold.
        """
        return spoil_stacks(self.waiting, cfg, today)

    # ------------------------------------------------------ death factors

    def crowding_factor(self):
        if self.count <= self.capacity or self.capacity <= 0:
            return 1.0
        over = float(self.count - self.capacity) / self.capacity
        return 1.0 + self.cfg["death_model"]["crowding_factor_per_share"] * over

    def feed_factor(self, today):
        model = self.cfg["death_model"]
        if self.missed_streak >= 3:
            return model["feed_missed_3_days"]
        if self.last_missed_day is not None and today - self.last_missed_day <= 1:
            # A missed day counts that day and the next.
            return model["feed_missed_1_day"]
        return 1.0

    def hygiene_factor(self):
        dirt = max(0.0, 1.0 - self.cleanliness / 100.0)
        return 1.0 + self.cfg["death_model"]["hygiene_factor_per_dirt"] * dirt

    def vaccine_factor(self):
        return self.cfg["death_model"]["vaccine_factor"] if self.vaccinated() else 1.0

    def age_factor(self, animal, today):
        model = self.cfg["death_model"]
        age = animal.age_days(today)
        if age < model["chick_age_days"]:
            return model["chick_factor"]
        if age >= model["old_age_share"] * self.spec["lifespan_days"]:
            return model["old_age_factor"]
        return 1.0

    def risk_for(self, animal, season_factor, today):
        """The chance this animal dies today, as the specification spells it."""
        model = self.cfg["death_model"]
        risk = (self.spec["base_death_risk"]
                * season_factor
                * self.crowding_factor()
                * self.feed_factor(today)
                * self.hygiene_factor()
                * self.vaccine_factor()
                * self.age_factor(animal, today))
        return min(risk, model["cap"])

    def factors(self, season_factor, today):
        """Every factor, for the admin inspector only."""
        ages = [self.age_factor(a, today) for a in self.animals]
        return {
            "base": self.spec["base_death_risk"],
            "season": season_factor,
            "crowding": self.crowding_factor(),
            "feed": self.feed_factor(today),
            "hygiene": self.hygiene_factor(),
            "vaccine": self.vaccine_factor(),
            "age": max(ages) if ages else 1.0,
            "typical_risk": (max(self.risk_for(a, season_factor, today)
                                 for a in self.animals) if self.animals else 0.0),
        }

    # -------------------------------------------------------- the daily run

    def roll_deaths(self, rng, season_factor, today):
        """
        Each animal rolls once, in the order it joined the pen.

        Returns (number dead, value lost). The value is what the dead
        animals cost, because a death takes that off the books.
        """
        if not self.animals:
            return (0, money(0))
        survivors = []
        dead = 0
        lost = 0.0
        for animal in self.animals:
            if rng.random() < self.risk_for(animal, season_factor, today):
                dead += 1
                lost += animal.paid
            else:
                survivors.append(animal)
        self.animals = survivors
        self.deaths_total += dead
        return (dead, money(lost))

    def eat_and_produce(self, today):
        """
        Feed is eaten, the pen gets dirtier, and eggs or milk appear.

        Returns {item: quantity} produced, which waits in the pen until the
        farmer collects it.
        """
        self.cleanliness = max(
            0.0, self.cleanliness - self.cfg["feed"]["cleanliness_loss_per_day"]
        )
        if not self.animals:
            self.missed_streak = 0
            return {}

        need = self.spec["feed_per_day"] * self.count
        if self.feed_units + 1e-9 >= need:
            self.feed_units -= need
            self.missed_streak = 0
            fed = True
        else:
            self.feed_units = 0.0
            self.missed_streak += 1
            self.last_missed_day = today
            fed = False

        made = {}
        item = self.spec.get("output_item")
        # A hungry animal gives nothing that day.
        if item and fed:
            qty = self.spec["output_per_day"] * self.count
            made[item] = qty
            # Dated today, so it starts ageing where it was produced
            # rather than when somebody gets round to fetching it.
            self.waiting.append(Stack(item, qty, today))
        return made

    # ------------------------------------------------------------ batches

    def batch_days_done(self, today):
        if self.batch_started_day is None:
            return 0
        return today - self.batch_started_day

    def batch_ready(self, today):
        return (self.batched and self.animals
                and self.batch_days_done(today) >= self.spec["batch_days"])

    # ------------------------------------------------------------ reading

    def observe(self):
        """What the agent sees: counts and a health summary, not the formula."""
        return {
            "built": self.built,
            "animal": self.kind,
            "count": self.count,
            "capacity": self.capacity,
            "feeder_days_left": round(self.feeder_days_left(), 2),
            "trough": self.trough,
            "trough_days": self.trough_days,
            "trough_next_cost": self.next_trough_cost(),
            "cleanliness": int(self.cleanliness),
            "vaccinated": self.vaccinated(),
            "health": self.health(),
            "deaths_total": self.deaths_total,
            "waiting_to_collect": dict(self.pending),
            "waiting_oldest_day": dict(
                (item, self.oldest_day(item)) for item in self.pending),
            "batch_day": (self.batch_days_done(self.clock.day_of_run)
                          if self.batched and self.animals else None),
        }

    def inspect(self, season_factor):
        """Everything, including the factors, for the admin window."""
        today = self.clock.day_of_run
        out = self.observe()
        out["factors"] = self.factors(season_factor, today)
        out["ages"] = sorted(a.age_days(today) for a in self.animals)
        out["value"] = self.paid_total()
        return out

    def health(self):
        """A plain word, so the agent is told the state without the formula."""
        if not self.animals:
            return "empty"
        trouble = 0
        if self.feeder_days_left() < 1:
            trouble += 2
        if self.cleanliness < 50:
            trouble += 1
        if self.count > self.capacity:
            trouble += 1
        if trouble >= 3:
            return "poor"
        if trouble >= 1:
            return "fair"
        return "good"

    def __repr__(self):
        return "<Pen %s %d %s>" % (self.name, self.count, self.kind)


class Pens(object):
    """Every pen on the farm, keyed by the zone it stands in."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.pens = {}
        for kind in sorted(cfg["animals"]):
            spec = cfg["animals"][kind]
            built = spec["pen_built_at_start"]
            self.pens[spec["pen"]] = Pen(kind, cfg, clock, built=built)

    def __iter__(self):
        """Always in pen name order, so random draws come in a fixed order."""
        for name in sorted(self.pens):
            yield self.pens[name]

    def get(self, name):
        return self.pens.get(name)

    def names(self):
        return sorted(self.pens)

    # -------------------------------------------------------- the daily run

    def spoil_all(self, today):
        """
        Start of day spoilage across every pen. Returns {item: lost}.

        Output ages where it was produced, so a coop nobody visits does
        not quietly bank a week of eggs. Pen by pen in name order, so a
        replay loses the same things in the same order.
        """
        lost = {}
        for pen in self:
            for item, qty in pen.spoil(self.cfg, today).items():
                lost[item] = lost.get(item, 0) + qty
        return lost

    def roll_deaths(self, rng, season_factor):
        """The daily death check, pen by pen in name order."""
        today = self.clock.day_of_run
        deaths = {}
        lost = 0.0
        for pen in self:
            dead, value = pen.roll_deaths(rng, season_factor, today)
            if dead:
                deaths[pen.kind] = dead
                lost += value
        return (deaths, money(lost))

    def eat_and_produce(self):
        today = self.clock.day_of_run
        made = {}
        for pen in self:
            for item, qty in pen.eat_and_produce(today).items():
                made[item] = made.get(item, 0) + qty
        return made

    # ------------------------------------------------------------ reading

    def value(self):
        return money(sum(pen.paid_total() for pen in self))

    def total_animals(self):
        return sum(pen.count for pen in self)

    def observe(self):
        return dict((pen.name, pen.observe()) for pen in self)

    def inspect(self, season_factor):
        return dict((pen.name, pen.inspect(season_factor)) for pen in self)

    def __repr__(self):
        return "<Pens %d animals>" % self.total_animals()


def _label(name):
    return str(name).replace("_", " ")
