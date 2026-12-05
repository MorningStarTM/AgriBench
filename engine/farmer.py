"""
Owns: the farmer, the inventory and the vehicle.

Milestone 1 holds the parts a scripted run needs: what the farmer is
carrying, and the capacity and speed the vehicle sets. Position,
pathfinding, walking and the task queue arrive in milestone 2, which is why
the position fields are here but unused.

The inventory counts items, not weight, and the limit comes from the
vehicle. Harvesting, collecting and buying fill it; storing and selling
empty it.
"""

from engine.finance import money


class Inventory(object):
    """What the farmer is carrying, with a capacity counted in items."""

    def __init__(self, capacity):
        self.capacity = capacity
        self.items = {}

    @property
    def used(self):
        return sum(self.items.values())

    @property
    def free(self):
        return self.capacity - self.used

    def count(self, item):
        return self.items.get(item, 0)

    def add(self, item, qty):
        """
        Put goods in. All or nothing, like unloading into a full building.

        Returns (ok, message).
        """
        if qty <= 0:
            return (False, "Nothing to add")
        if qty > self.free:
            return (False, "Carrying too much: %d of %d used, %d free, tried to add %d" % (
                self.used, self.capacity, self.free, qty,
            ))
        self.items[item] = self.items.get(item, 0) + qty
        return (True, "")

    def add_up_to_capacity(self, item, qty):
        """
        Put in as much as fits and report the rest.

        Harvesting cannot be undone, so the yield that does not fit is left
        behind rather than refused. Returns (taken, left_behind).
        """
        if qty <= 0:
            return (0, 0)
        taken = min(qty, self.free)
        if taken > 0:
            self.items[item] = self.items.get(item, 0) + taken
        return (taken, qty - taken)

    def remove(self, item, qty):
        """Take goods out. All or nothing. Returns (ok, message)."""
        if qty <= 0:
            return (False, "Nothing to remove")
        have = self.count(item)
        if have < qty:
            return (False, "Not carrying enough %s: need %d, have %d" % (item, qty, have))
        self.items[item] = have - qty
        if self.items[item] == 0:
            del self.items[item]
        return (True, "")

    def clear(self):
        self.items = {}

    def totals(self):
        return dict(self.items)

    def __repr__(self):
        return "<Inventory %d/%d %s>" % (self.used, self.capacity, self.items)


class Farmer(object):
    """The farmer: one vehicle, one inventory, one task queue."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.vehicle = cfg["vehicles"]["start"]
        self.vehicles_cfg = cfg["vehicles"]["kinds"]
        self.inventory = Inventory(self.capacity)
        self.paid_for_vehicle = money(self.vehicles_cfg[self.vehicle]["price"])

        # Milestone 2: position, route and the task queue.
        self.pos = (0, 0)
        self.queue = []
        self.busy_ticks = 0
        self.idle_ticks = 0

    @property
    def capacity(self):
        return self.vehicles_cfg[self.vehicle]["capacity"]

    @property
    def speed(self):
        """Tiles per tick."""
        return self.vehicles_cfg[self.vehicle]["speed"]

    @property
    def running_cost(self):
        """Charged every day whether or not the farmer drives."""
        return money(self.vehicles_cfg[self.vehicle]["running_cost"])

    def trade_in_value(self):
        """Half the price of the current vehicle, taken off a new one."""
        share = self.cfg["vehicles"]["trade_in_share"]
        return money(self.vehicles_cfg[self.vehicle]["price"] * share)

    def set_vehicle(self, kind, paid):
        """Swap vehicles. The caller has already settled the money."""
        self.vehicle = kind
        self.inventory.capacity = self.capacity
        self.paid_for_vehicle = money(paid)

    def appraisal_value(self):
        """The bank counts the vehicle at half its price."""
        share = self.cfg["bank"]["appraisal_share"]["vehicle"]
        return money(self.vehicles_cfg[self.vehicle]["price"] * share)

    def observe(self):
        return {
            "pos": list(self.pos),
            "vehicle": self.vehicle,
            "capacity": self.capacity,
            "carrying": self.inventory.totals(),
            "queue": list(self.queue),
            "idle": not self.queue and self.busy_ticks == 0,
        }

    def __repr__(self):
        return "<Farmer %s %s>" % (self.vehicle, self.inventory)
