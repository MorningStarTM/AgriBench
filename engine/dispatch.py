"""
Owns: the loading bay, the vehicle's trip to market, and the goods on it.

The market is not on the farm. It is somewhere down the road, and the
farmer never goes there to sell. He carries goods to the vehicle shed and
stacks them in the loading bay; the vehicle takes what it can hold,
drives out, sells it at the prices of the moment it arrives, and comes
back with the money. If the bay still has goods waiting when it gets
home, it loads up and goes again on its own.

That one change moves selling off the farmer's clock. Before, a sale cost
a walk to the market and a walk home and the farmer stood idle for both.
Now the only time a sale costs him is the walk to the shed, so the
pressure moves from his legs to the vehicle: how much it holds, how fast
it drives, and the fact that it can only be in one place at a time.

The bay is what makes that pressure a slope instead of a wall. Without
it, dropping goods off while the vehicle happened to be out simply
failed, so whether a sale worked at all depended on where in the round
trip the farmer arrived -- which is not difficulty, it is a coin toss,
and it punished whoever produced most. With the bay, goods are never
stranded: out-produce the vehicle and the pile at the shed grows, which
is a visible, readable signal that the answer is a bigger vehicle. That
is the thing a better vehicle is actually for.

Three more things are worth knowing.

The trip is measured in ticks worked out from the vehicle's speed, not in
tiles walked, because there is no road on the map to walk. The distance
is one config number and every vehicle divides into it.

Goods in the bay and on the vehicle are still the farm's. They are
counted in net worth and the bank can see them, because a loaded cart in
the yard has not sold anything yet.

The sale happens on arrival, at the prices of that tick. Send a big load
when the price is high and it may have fallen by the time the vehicle
gets there, which is the risk the agent is taking.
"""

from engine.finance import money
from engine.storage import Stack, spoil_stacks, take_from_stacks

IDLE = "idle"
OUTBOUND = "outbound"
RETURNING = "returning"


class Dispatch(object):
    """The bay, the vehicle, and where on the road to market it is."""

    def __init__(self, world):
        self.world = world
        self.cfg = world.cfg["dispatch"]
        # Both are dated stacks, not plain totals. Goods wait here as
        # long as the agent leaves them, so if they did not age the bay
        # would be the one place on the farm where food keeps for ever,
        # and the right play would be to park everything in it.
        self.bay_stacks = []            # waiting at the shed
        self.cargo_stacks = []          # on the vehicle
        self.state = IDLE
        self.ticks_left = 0
        self.leg_ticks = 0              # how long the leg under way is
        self.trips = 0
        self.stranded = 0               # loads refused for want of bay room
        self.last_sale = None           # what the last trip came home with

    # ------------------------------------------------------------- the trip

    @property
    def leg(self):
        """
        Ticks for one leg of the trip, at the current vehicle's speed.

        Rounded up, because arriving takes a whole tick, and floored at a
        minimum so even the fastest truck is not teleporting.
        """
        speed = max(1, self.world.farmer.speed)
        distance = int(self.cfg["market_distance"])
        ticks = -(-distance // speed)           # ceiling division
        return max(int(self.cfg["min_leg_ticks"]), ticks)

    @property
    def away(self):
        return self.state != IDLE

    @property
    def bay(self):
        return _totals(self.bay_stacks)

    @property
    def cargo(self):
        return _totals(self.cargo_stacks)

    @property
    def bay_used(self):
        return sum(s.qty for s in self.bay_stacks)

    @property
    def bay_capacity(self):
        """
        How much can wait at the shed, as a multiple of what the vehicle
        holds. A bigger vehicle therefore also buys a bigger pile, which
        is right: the bay is the shed's floor beside it.
        """
        return int(self.world.farmer.capacity * self.cfg["bay_multiple"])

    @property
    def bay_free(self):
        return max(0, self.bay_capacity - self.bay_used)

    @property
    def load_used(self):
        return sum(s.qty for s in self.cargo_stacks)

    def progress(self):
        """
        How far through the current leg, 0 to 1. Idle is 0.

        The window draws a bar from this, so it has to be honest about
        both legs: 0.4 outbound and 0.4 on the way home are different
        places, and the state says which.
        """
        if not self.away or self.leg_ticks <= 0:
            return 0.0
        done = self.leg_ticks - self.ticks_left
        return max(0.0, min(1.0, float(done) / self.leg_ticks))

    # -------------------------------------------------------------- loading

    def load(self, item, qty, made_day=None):
        """
        Stack goods in the bay. Returns (loaded, error).

        This works whether or not the vehicle is in. Goods in the bay go
        on the next trip, so dropping a load off never depends on the
        vehicle's timing.
        """
        qty = int(qty)
        if qty <= 0:
            return (0, "Nothing to load")
        if self.world.market.sell_price(item) is None:
            return (0, "The market does not buy %s" % (item,))
        if self.bay_free <= 0:
            self.stranded += 1
            return (0, "The loading bay is full: %d of %d waiting"
                       % (self.bay_used, self.bay_capacity))
        if qty > self.bay_free:
            self.stranded += 1
            return (0, "The loading bay has room for %d more, not %d"
                       % (self.bay_free, qty))

        # Never undated: a stack with no day would sort first, never
        # age, and quietly become the farm's way of keeping milk for ever.
        if made_day is None:
            made_day = self.world.clock.day_of_run
        self.bay_stacks.append(Stack(item, qty, made_day))
        return (qty, None)

    def unload(self):
        """Take the waiting goods back out of the bay."""
        if not self.bay_stacks:
            return (None, "Nothing is waiting in the loading bay")
        taken = {}
        for item, qty in sorted(self.bay.items()):
            taken[item] = (qty, self.oldest_day(item))
        self.bay_stacks = []
        return (taken, None)

    def send(self):
        """
        Fill the vehicle from the bay and send it. Returns (round trip, error).

        Items go on in name order, so two runs of the same farm load the
        same way and sell in the same order.
        """
        if self.away:
            return (0, "The %s is already away, back in %d ticks"
                       % (self._label(), self.ticks_left))
        if not self.bay_stacks:
            return (0, "Nothing is waiting in the loading bay")

        self._fill()
        fee = money(self.cfg["trip_fee"])
        if fee > 0:
            paid, message = self.world.finance.spend(
                fee, "vehicle_running", "fuel for a market trip")
            if not paid:
                # The fuel was refused, so the load stays in the bay.
                self._empty_into_bay()
                return (0, message)

        self.leg_ticks = self.leg
        self.ticks_left = self.leg_ticks
        self.state = OUTBOUND
        return (self.leg_ticks * 2, None)

    def _fill(self):
        """Move as much of the bay onto the vehicle as it will hold."""
        room = self.world.farmer.capacity - self.load_used
        # Oldest first, so the thing nearest to spoiling is the thing that
        # goes to market, which is what any sane farmer would load.
        for stack in sorted(self.bay_stacks, key=lambda s: s.created_day):
            if room <= 0:
                break
            take = min(room, stack.qty)
            self.cargo_stacks.append(Stack(stack.item, take, stack.created_day))
            stack.qty -= take
            room -= take
            if stack.qty == 0:
                self.bay_stacks.remove(stack)

    def _empty_into_bay(self):
        self.bay_stacks.extend(self.cargo_stacks)
        self.cargo_stacks = []

    # ------------------------------------------------------------- the clock

    def advance(self, ticks):
        """
        Move the vehicle along. Handles a step that crosses the market.

        The world may advance by more ticks than the leg has left, so this
        loops: arrive, sell, turn round, come home, and set off again if
        the bay has filled up while it was out.
        """
        remaining = int(ticks)
        while remaining > 0 and self.away:
            spent = min(remaining, self.ticks_left)
            self.ticks_left -= spent
            remaining -= spent
            if self.ticks_left > 0:
                return
            if self.state == OUTBOUND:
                self._arrive()
            else:
                self._come_home()

    def _arrive(self):
        """Sell the load at today's prices, then turn for home."""
        earned = money(0)
        sold = {}
        for item in sorted(self.cargo):
            qty = self.cargo[item]
            revenue, message = self.world.market.sell(item, qty)
            if message:
                continue                # it stopped buying: the load rides home
            sold[item] = qty
            earned = money(earned + revenue)

        for item in sold:
            take_from_stacks(self.cargo_stacks, item, sold[item])
        if earned > 0:
            self.world.finance.earn(
                earned, "sales",
                "the %s sold %s at the market"
                % (self._label(), _describe(sold)))

        self.last_sale = {"sold": sold, "earned": earned,
                          "tick": self.world.clock.tick}
        self.state = RETURNING
        self.leg_ticks = self.leg
        self.ticks_left = self.leg_ticks

    def _come_home(self):
        """
        Back at the shed. Anything the market would not buy comes off, and
        if the bay filled up while the vehicle was out it goes straight
        back out: a farm that keeps producing keeps the vehicle shuttling
        without the agent having to ask every time.
        """
        self.state = IDLE
        self.ticks_left = 0
        self.leg_ticks = 0
        self.trips += 1
        self._empty_into_bay()
        if self.bay_stacks and self.cfg["auto_repeat"]:
            self.send()

    # ----------------------------------------------------------- the numbers

    def waiting(self):
        """Everything not yet sold: the bay and the load together."""
        total = dict(self.bay)
        for item, qty in self.cargo.items():
            total[item] = total.get(item, 0) + qty
        return total

    def value(self):
        """What is still unsold, at today's prices, for net worth."""
        total = money(0)
        for item, qty in self.waiting().items():
            price = self.world.market.sell_price(item)
            if price:
                total = money(total + price * qty)
        return total

    def base_value(self):
        """The same at base price, which is what the bank values it at."""
        total = money(0)
        base = self.world.cfg["market"]["sell_base_price"]
        for item, qty in self.waiting().items():
            if base.get(item):
                total = money(total + base[item] * qty)
        return total

    def oldest_day(self, item):
        """The day the oldest of this item waiting here was made."""
        days = [s.created_day for s in self.bay_stacks if s.item == item]
        return min(days) if days else None

    def spoil(self, cfg, today):
        """
        Destroy what has waited at the shed too long. Returns {item: lost}.

        The bay is a yard, not a cold room. Goods stacked here for the
        next trip age exactly as they would anywhere else, so a farm that
        out-produces its vehicle does not merely pile up, it starts
        throwing away, and the pile is the warning it gets first.
        """
        lost = spoil_stacks(self.bay_stacks, cfg, today)
        for item, qty in spoil_stacks(self.cargo_stacks, cfg, today).items():
            lost[item] = lost.get(item, 0) + qty
        return lost

    def _label(self):
        return self.world.farmer.vehicle.replace("_", " ")

    def observe(self):
        return {
            "vehicle": self.world.farmer.vehicle,
            "state": self.state,
            "bay": dict(self.bay),
            "bay_used": self.bay_used,
            "bay_free": self.bay_free,
            "bay_capacity": self.bay_capacity,
            "cargo": dict(self.cargo),
            "load_used": self.load_used,
            "capacity": self.world.farmer.capacity,
            "leg_ticks": self.leg_ticks,
            "ticks_left": self.ticks_left,
            "ticks_to_home": self._ticks_to_home(),
            "progress": round(self.progress(), 3),
            "trips": self.trips,
            "last_sale": self.last_sale,
        }

    def _ticks_to_home(self):
        """Ticks until the vehicle is in the shed again."""
        if self.state == IDLE:
            return 0
        if self.state == OUTBOUND:
            return self.ticks_left + self.leg
        return self.ticks_left

    def __repr__(self):
        return "<Dispatch %s bay=%s on=%s>" % (self.state, self.bay, self.cargo)


def _totals(stacks):
    """Dated stacks as plain totals, for anything that only counts."""
    out = {}
    for stack in stacks:
        out[stack.item] = out.get(stack.item, 0) + stack.qty
    return out


def _describe(counts):
    """"12 wheat and 3 bread", in name order."""
    parts = ["%d %s" % (counts[item], item) for item in sorted(counts)]
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else "nothing"
