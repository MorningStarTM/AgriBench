"""
Owns: the farmer, the inventory and the vehicle.

The farmer stands on one tile, walks in four directions at the vehicle's
speed, and works a queue of tasks in order. A task is one action plus the
place it has to happen; the farmer walks there, then performs it. The queue
keeps running while the agent is away, and the farmer idles when it empties.

The inventory counts items, not weight, and the limit comes from the
vehicle. Harvesting, collecting and buying fill it; storing and selling
empty it.

It also remembers the day each kind of good was made, when it was made
somewhere that ages it, so bread carried home from the bakery is stored
with the age it already has rather than starting again at nought. Goods
with no such day are dated when they reach storage, as before.
"""

from engine.finance import money


class Inventory(object):
    """What the farmer is carrying, with a capacity counted in items."""

    def __init__(self, capacity):
        self.capacity = capacity
        self.items = {}
        self.made_day = {}      # item -> the day the oldest of it was made

    @property
    def used(self):
        return sum(self.items.values())

    @property
    def free(self):
        return self.capacity - self.used

    def count(self, item):
        return self.items.get(item, 0)

    def add(self, item, qty, made_day=None):
        """
        Put goods in. All or nothing, like unloading into a full building.

        made_day dates goods that were already ageing before they were
        picked up. Mixing an older batch with a newer one keeps the older
        day, so the farmer can never make food younger by carrying it.

        Returns (ok, message).
        """
        if qty <= 0:
            return (False, "Nothing to add")
        if qty > self.free:
            return (False, "Carrying too much: %d of %d used, %d free, tried to add %d" % (
                self.used, self.capacity, self.free, qty,
            ))
        self.items[item] = self.items.get(item, 0) + qty
        self._date(item, made_day)
        return (True, "")

    def _date(self, item, made_day):
        if made_day is None:
            return
        current = self.made_day.get(item)
        self.made_day[item] = made_day if current is None else min(current, made_day)

    def add_up_to_capacity(self, item, qty, made_day=None):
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
            self._date(item, made_day)
        return (taken, qty - taken)

    def spoil(self, cfg, today):
        """
        Destroy what the farmer has carried for too long. Returns {item: lost}.

        The cart is one basket, not a shelf of dated deliveries: mixing a
        new batch into an old one keeps the older day, so the whole of an
        item goes at once. That is harsher than a storage building and it
        is meant to be, because the cart is for moving goods, not keeping
        them. The answer is to unload.
        """
        from engine.storage import shelf_life

        lost = {}
        for item in sorted(list(self.items)):
            made = self.made_day.get(item)
            if made is None:
                continue
            life = shelf_life(cfg, item)
            if life is None or today - made < life:
                continue
            lost[item] = self.items[item]
            del self.items[item]
            del self.made_day[item]
        return lost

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
            self.made_day.pop(item, None)
        return (True, "")

    def clear(self):
        self.items = {}
        self.made_day = {}

    def totals(self):
        return dict(self.items)

    def __repr__(self):
        return "<Inventory %d/%d %s>" % (self.used, self.capacity, self.items)


class Farmer(object):
    """The farmer: one vehicle, one inventory, one task queue."""

    def __init__(self, cfg, clock, start=None):
        self.cfg = cfg
        self.clock = clock
        self.vehicle = cfg["vehicles"]["start"]
        self.vehicles_cfg = cfg["vehicles"]["kinds"]
        self.inventory = Inventory(self.capacity)
        self.paid_for_vehicle = money(self.vehicles_cfg[self.vehicle]["price"])

        self.max_queue = cfg["farmer"]["max_queue"]
        self.reach = cfg["farmer"]["interaction_range"]

        self.pos = tuple(start) if start is not None else (0, 0)
        self.facing = "down"    # kept so the window can draw him standing still
        self.queue = []
        self.busy_ticks = 0     # ticks still owed to the action being done
        self.idle_ticks = 0     # ticks with nothing queued, the waste measure
        self.walk_ticks = 0     # ticks spent walking
        self.work_ticks = 0     # ticks spent acting
        self.tiles_walked = 0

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

    # ---------------------------------------------------------- the queue

    def queue_task(self, task):
        """Add a task to the back of the queue. Returns (ok, message)."""
        if len(self.queue) >= self.max_queue:
            return (False, "The task queue is full: it holds %d tasks" % self.max_queue)
        self.queue.append(task)
        return (True, "")

    def clear_queue(self):
        """Drop every queued task. Work already under way is not undone."""
        dropped = len(self.queue)
        self.queue = []
        return dropped

    @property
    def current(self):
        return self.queue[0] if self.queue else None

    @property
    def idle(self):
        return not self.queue and self.busy_ticks == 0

    def observe(self):
        current = self.current
        return {
            "pos": list(self.pos),
            "facing": self.facing,
            "vehicle": self.vehicle,
            "capacity": self.capacity,
            "speed": self.speed,
            "carrying": self.inventory.totals(),
            "queue": [task.describe() for task in self.queue],
            "current": current.describe() if current else None,
            "route": [list(tile) for tile in (current.route or [])] if current else [],
            "busy_ticks": self.busy_ticks,
            "idle": self.idle,
            "walk_ticks": self.walk_ticks,
            "work_ticks": self.work_ticks,
            "idle_ticks": self.idle_ticks,
            "tiles_walked": self.tiles_walked,
        }

    def __repr__(self):
        return "<Farmer %s %s>" % (self.vehicle, self.inventory)


class Task(object):
    """
    One queued action, with the place it has to happen.

    The route is worked out when the task reaches the front of the queue,
    not when it is queued, because by then the farmer is somewhere else.
    """

    __slots__ = ("action", "route", "goals", "walked")

    def __init__(self, action):
        self.action = dict(action)
        self.route = None       # None until the route has been worked out
        self.goals = None
        self.walked = 0

    @property
    def name(self):
        return self.action.get("a")

    def describe(self):
        """A short line for the observation and the admin strip."""
        parts = []
        for key in sorted(self.action):
            if key == "a":
                continue
            parts.append("%s=%s" % (key, self.action[key]))
        text = self.name or "?"
        if parts:
            text += " " + " ".join(parts)
        return text

    def __repr__(self):
        return "<Task %s>" % self.describe()
