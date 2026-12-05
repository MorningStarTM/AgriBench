"""
Owns: storage buildings, stacks and spoilage.

Silo, barn and cold room. Capacity counts items, not weight, and each item
type has one correct building. Stock is kept as stacks carrying the day they
were made, so the oldest stack is always sold or used first.

Spoilage: at the start of each day, a stack whose age in days has reached the
item's shelf life is destroyed. The cold room triples the shelf life of the
items it holds. Broiler meat is sold on the day of the batch and is never
stored.

A full building refuses the whole unload rather than splitting it, so the
goods stay safe in the farmer's inventory. See DECISIONS.md, entries 6 and 7.
"""

from engine.finance import money


class Stack(object):
    """A quantity of one item with the day it entered storage."""

    __slots__ = ("item", "qty", "created_day")

    def __init__(self, item, qty, created_day):
        self.item = item
        self.qty = qty
        self.created_day = created_day

    def age_days(self, today):
        return today - self.created_day

    def as_dict(self, today, shelf_life):
        age = self.age_days(today)
        return {
            "item": self.item,
            "qty": self.qty,
            "age_days": age,
            "days_until_spoiled": None if shelf_life is None else max(0, shelf_life - age),
        }

    def __repr__(self):
        return "<Stack %s x%s day %d>" % (self.item, self.qty, self.created_day)


class StorageBuilding(object):
    """One storage building at one upgrade tier."""

    def __init__(self, name, cfg, clock):
        self.name = name
        self.clock = clock
        spec = cfg["storage"]["buildings"][name]
        self.tiers = spec["tiers"]
        self.owned = bool(spec.get("owned_at_start", False))
        # Tier 1 is index 0. A building that is not owned yet has no tier.
        self.tier = 1 if self.owned else 0
        self.shelf_life_multiplier = spec.get("shelf_life_multiplier", 1)
        self.stacks = []          # oldest first
        self.paid_total = money(0)  # what the bank appraises the building on

    # ----------------------------------------------------------- capacity

    @property
    def capacity(self):
        if self.tier < 1:
            return 0
        return self.tiers[self.tier - 1]["capacity"]

    @property
    def used(self):
        return sum(stack.qty for stack in self.stacks)

    @property
    def free(self):
        return self.capacity - self.used

    @property
    def max_tier(self):
        return len(self.tiers)

    def next_tier_cost(self):
        """The cost dict for the next tier, or None if there is none."""
        if self.tier >= self.max_tier:
            return None
        return self.tiers[self.tier]["cost"]

    def set_tier(self, tier, paid):
        """Record an unlock or upgrade. The caller has already taken payment."""
        self.tier = tier
        self.owned = tier >= 1
        self.paid_total = money(self.paid_total + paid)

    # -------------------------------------------------------------- stock

    def count(self, item):
        return sum(s.qty for s in self.stacks if s.item == item)

    def totals(self):
        out = {}
        for stack in self.stacks:
            out[stack.item] = out.get(stack.item, 0) + stack.qty
        return out

    def store(self, item, qty, day):
        """
        Put goods in. All or nothing.

        Returns (ok, message). A full building refuses the whole amount so the
        goods stay in the farmer's inventory and nothing is lost.
        """
        if not self.owned:
            return (False, "The %s is not built yet" % _label(self.name))
        if qty <= 0:
            return (False, "Nothing to store")
        if qty > self.free:
            return (False, "The %s is full: %d of %d used, %d free, tried to store %d" % (
                _label(self.name), self.used, self.capacity, self.free, qty,
            ))
        # Merge into today's stack so a day of harvesting is one stack, not many.
        for stack in self.stacks:
            if stack.item == item and stack.created_day == day:
                stack.qty += qty
                return (True, "")
        self.stacks.append(Stack(item, qty, day))
        return (True, "")

    def take(self, item, qty):
        """
        Take goods out, oldest stack first.

        Returns (taken, message). Takes nothing unless the full amount is
        there, so a half-finished recipe can never consume stock.
        """
        if qty <= 0:
            return (0, "Nothing to take")
        have = self.count(item)
        if have < qty:
            return (0, "Not enough %s in the %s: need %d, have %d" % (
                item, _label(self.name), qty, have,
            ))
        left = qty
        for stack in list(self.stacks):
            if stack.item != item:
                continue
            used = min(stack.qty, left)
            stack.qty -= used
            left -= used
            if stack.qty == 0:
                self.stacks.remove(stack)
            if left == 0:
                break
        return (qty, "")

    # ----------------------------------------------------------- spoilage

    def shelf_life(self, item, cfg):
        """Shelf life in days for an item here, or None if it never spoils."""
        if item in cfg["spoilage"]["never_spoils"]:
            return None
        base = cfg["spoilage"]["shelf_life_days"].get(item)
        if base is None:
            return None
        return base * self.shelf_life_multiplier

    def spoil(self, cfg, today):
        """
        Destroy stacks that have reached their shelf life.

        Runs at the start of a day. Returns {item: quantity lost}.
        """
        lost = {}
        for stack in list(self.stacks):
            life = self.shelf_life(stack.item, cfg)
            if life is None:
                continue
            if stack.age_days(today) >= life:
                lost[stack.item] = lost.get(stack.item, 0) + stack.qty
                self.stacks.remove(stack)
        return lost

    def observe(self):
        return {
            "owned": self.owned,
            "tier": self.tier,
            "used": self.used,
            "cap": self.capacity,
            "items": self.totals(),
        }

    def inspect(self, cfg):
        """The admin view: every stack with its age and days left."""
        today = self.clock.day_of_run
        return {
            "owned": self.owned,
            "tier": self.tier,
            "used": self.used,
            "cap": self.capacity,
            "next_tier_cost": self.next_tier_cost(),
            "stacks": [
                s.as_dict(today, self.shelf_life(s.item, cfg)) for s in self.stacks
            ],
        }

    def __repr__(self):
        return "<%s tier %d %d/%d>" % (self.name, self.tier, self.used, self.capacity)


class Storage(object):
    """All the farm's storage buildings, and the item to building mapping."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.item_building = dict(cfg["storage"]["item_building"])
        self.buildings = dict(
            (name, StorageBuilding(name, cfg, clock))
            for name in cfg["storage"]["buildings"]
        )

    def __getitem__(self, name):
        return self.buildings[name]

    def building_for(self, item):
        """The one correct building for an item, or None if it is not stored."""
        name = self.item_building.get(item)
        return self.buildings.get(name) if name else None

    def store(self, name, item, qty, day=None):
        """Store into a named building, refusing items that belong elsewhere."""
        if name not in self.buildings:
            return (False, "There is no building called %r" % (name,))
        correct = self.item_building.get(item)
        if correct is None:
            return (False, "%s cannot be stored" % (item,))
        if correct != name:
            return (False, "%s goes in the %s, not the %s" % (
                item, _label(correct), _label(name),
            ))
        day = self.clock.day_of_run if day is None else day
        return self.buildings[name].store(item, qty, day)

    def take(self, name, item, qty):
        if name not in self.buildings:
            return (0, "There is no building called %r" % (name,))
        return self.buildings[name].take(item, qty)

    def count(self, item):
        """How much of an item is in storage anywhere."""
        return sum(b.count(item) for b in self.buildings.values())

    def totals(self):
        out = {}
        for building in self.buildings.values():
            for item, qty in building.totals().items():
                out[item] = out.get(item, 0) + qty
        return out

    def spoil_all(self, today):
        """Start of day spoilage across every building. Returns {item: lost}."""
        lost = {}
        for name in sorted(self.buildings):      # fixed order keeps runs reproducible
            for item, qty in self.buildings[name].spoil(self.cfg, today).items():
                lost[item] = lost.get(item, 0) + qty
        return lost

    def goods_value(self, price_of):
        """Today's market value of everything stored, for net worth."""
        total = money(0)
        for item, qty in self.totals().items():
            total = money(total + qty * price_of(item))
        return total

    def observe(self):
        return dict(
            (name, b.observe()) for name, b in self.buildings.items() if b.owned
        )


def _label(name):
    return name.replace("_", " ")
