"""
Owns: the bakery, the dairy and the batches they work on.

Processing turns raw goods into products worth more, in exchange for time,
the cost of the building and a farmer's visit. The rules the specification
sets, in order:

  1. Each building works one batch at a time and may hold up to 3.
  2. The farmer loads the inputs from the inventory, and collects the
     output later.
  3. Inputs are taken when the action is accepted. If any input is missing
     the action fails with a clear message and nothing is consumed.
  4. Finished goods stay inside the building and start ageing the moment
     they are made. The farmer must collect them.
  5. Products then follow the ordinary spoilage rules.

A building works on world ticks, not farmer ticks: bread bakes while the
farmer is at the market. That is what makes processing worth the trip.
"""

from engine.finance import money


class Batch(object):
    """One run of one recipe, waiting or working."""

    __slots__ = ("recipe", "ticks_left", "started_tick")

    def __init__(self, recipe, ticks):
        self.recipe = recipe
        self.ticks_left = int(ticks)
        self.started_tick = None

    def observe(self, total_ticks):
        return {
            "recipe": self.recipe,
            "ticks_left": self.ticks_left,
            "percent": int(100.0 * (total_ticks - self.ticks_left) / total_ticks)
            if total_ticks else 100,
            "working": self.started_tick is not None,
        }

    def __repr__(self):
        return "<Batch %s %d ticks left>" % (self.recipe, self.ticks_left)


class Processor(object):
    """One processing building."""

    def __init__(self, name, cfg, clock, built=False):
        self.name = name
        self.cfg = cfg
        self.clock = clock
        self.spec = cfg["processing"]["buildings"][name]
        self.recipes = list(self.spec["recipes"])
        self.max_batches = cfg["processing"]["max_queued_batches"]
        self.built = built
        self.paid_total = money(0)

        self.batches = []        # the first one is the one being worked on
        self.finished = []       # [item, qty, made_day], ageing where it stands

    # ------------------------------------------------------------- building

    def build(self, paid):
        self.built = True
        self.paid_total = money(self.paid_total + paid)

    def build_cost(self):
        return dict(self.spec["cost"])

    # -------------------------------------------------------------- batches

    @property
    def free_slots(self):
        return self.max_batches - len(self.batches)

    def start(self, recipe, count):
        """
        Queue batches of a recipe. The caller has already taken the inputs.

        Returns (ok, message).
        """
        if not self.built:
            return (False, "The %s is not built yet" % _label(self.name))
        if recipe not in self.recipes:
            return (False, "The %s does not make %s. It makes: %s"
                    % (_label(self.name), recipe, ", ".join(self.recipes)))
        count = int(count)
        if count <= 0:
            return (False, "No batches to start")
        if count > self.free_slots:
            return (False, "The %s holds %d batches and %d are already in it"
                    % (_label(self.name), self.max_batches, len(self.batches)))

        ticks = self.cfg["processing"]["recipes"][recipe]["ticks"]
        for _ in range(count):
            self.batches.append(Batch(recipe, ticks))
        return (True, "")

    def advance(self, ticks):
        """
        Work the front batch for this many ticks.

        Returns {item: quantity} finished in this step. Only one batch is
        worked at a time, and a step long enough to finish several of them
        finishes them in order, so a big tick step gives the same answer as
        many small ones.
        """
        made = {}
        remaining = int(ticks)
        while remaining > 0 and self.batches:
            batch = self.batches[0]
            if batch.started_tick is None:
                batch.started_tick = self.clock.tick
            step = min(remaining, batch.ticks_left)
            batch.ticks_left -= step
            remaining -= step
            if batch.ticks_left > 0:
                break
            self.batches.pop(0)
            for item, qty in sorted(
                self.cfg["processing"]["recipes"][batch.recipe]["output"].items()
            ):
                made[item] = made.get(item, 0) + qty
                self._add_finished(item, qty)
        return made

    def _add_finished(self, item, qty):
        """Finished goods start ageing now, where they stand."""
        day = self.clock.day_of_run
        for entry in self.finished:
            if entry[0] == item and entry[2] == day:
                entry[1] += qty
                return
        self.finished.append([item, qty, day])

    def collect(self, room):
        """
        Hand over finished goods, oldest first, up to this many items.

        Returns (taken, oldest_day), where taken is {item: quantity} and
        oldest_day says which day the oldest of them was made, so the age
        survives the trip to storage.
        """
        taken = {}
        oldest = {}
        for entry in sorted(self.finished, key=lambda e: (e[2], e[0])):
            if room <= 0:
                break
            item, qty, day = entry
            moved = min(qty, room)
            if moved <= 0:
                continue
            taken[item] = taken.get(item, 0) + moved
            oldest[item] = min(oldest.get(item, day), day)
            entry[1] -= moved
            room -= moved
        self.finished = [e for e in self.finished if e[1] > 0]
        return (taken, oldest)

    def spoil(self, cfg, today):
        """
        Destroy finished goods left standing too long. Returns {item: lost}.

        A loaf cools on the bakery shelf, and a shelf is not a fridge. This
        is the same rule storage, the cart, the loading bay and the pens
        obey: without it the bakery would be the one place on the farm
        where bread keeps for ever, and the right play would be to bake
        early and collect never.
        """
        from engine.storage import shelf_life

        lost = {}
        kept = []
        for entry in self.finished:
            item, qty, day = entry
            life = shelf_life(cfg, item)
            if life is not None and today - day >= life:
                lost[item] = lost.get(item, 0) + qty
                continue
            kept.append(entry)
        self.finished = kept
        return lost

    def oldest_day(self, item):
        """The day the oldest waiting lot of an item was made, or None."""
        days = [e[2] for e in self.finished if e[0] == item]
        return min(days) if days else None

    def waiting(self):
        out = {}
        for item, qty, _ in self.finished:
            out[item] = out.get(item, 0) + qty
        return out

    # ------------------------------------------------------------- reading

    def inputs_for(self, recipe, count=1):
        spec = self.cfg["processing"]["recipes"].get(recipe)
        if spec is None:
            return None
        return dict((item, qty * count) for item, qty in spec["inputs"].items())

    def observe(self):
        recipes = self.cfg["processing"]["recipes"]
        return {
            "built": self.built,
            "recipes": list(self.recipes),
            "batches": [b.observe(recipes[b.recipe]["ticks"]) for b in self.batches],
            "queued": len(self.batches),
            "free_slots": self.free_slots,
            "waiting_to_collect": self.waiting(),
        }

    def __repr__(self):
        return "<Processor %s %d batches>" % (self.name, len(self.batches))


class Processing(object):
    """Every processing building on the farm."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.buildings = {}
        for name in sorted(cfg["processing"]["buildings"]):
            self.buildings[name] = Processor(name, cfg, clock, built=False)

    def __iter__(self):
        for name in sorted(self.buildings):
            yield self.buildings[name]

    def get(self, name):
        return self.buildings.get(name)

    def names(self):
        return sorted(self.buildings)

    def recipe_building(self, recipe):
        spec = self.cfg["processing"]["recipes"].get(recipe)
        return spec["building"] if spec else None

    def advance(self, ticks):
        """Work every building, in name order so a replay matches."""
        made = {}
        for building in self:
            for item, qty in building.advance(ticks).items():
                made[item] = made.get(item, 0) + qty
        return made

    def spoil_all(self, today):
        """Start of day spoilage in every building, in name order."""
        lost = {}
        for building in self:
            for item, qty in building.spoil(self.cfg, today).items():
                lost[item] = lost.get(item, 0) + qty
        return lost

    def value(self):
        return money(sum(b.paid_total for b in self))

    def observe(self):
        return dict((b.name, b.observe()) for b in self)


def _label(name):
    return str(name).replace("_", " ")
