"""
Owns: market prices, selling and buying.

  price = base * drift * pressure

Drift is a slow daily wander around 1, kept inside its band. Pressure falls
half a percent with every unit sold and recovers 30 percent of the gap back
to 1 each new day, so dumping a harvest in one visit pays badly while
spreading sales over days pays well. Goods spoil and cash is needed in the
meantime: that trade off is the point.

There are no random shock events. The only randomness is the drift step, and
it is drawn from the world's generator in a fixed order over sorted good
names so a replay matches exactly.

Feed, seeds, animals, materials, vaccines and vehicles have fixed prices.
Only the goods the market buys drift. The season's feed price multiplier is
applied on top of the fixed feed price.
"""

from engine.finance import money


class Good(object):
    """One sellable good's own drift, pressure and price history."""

    __slots__ = ("name", "base", "drift", "pressure", "history")

    def __init__(self, name, base, drift_start, pressure_start):
        self.name = name
        self.base = base
        self.drift = drift_start
        self.pressure = pressure_start
        self.history = []

    def price(self):
        return self.base * self.drift * self.pressure


class Market(object):
    """The market: what it pays, what it charges, and how prices move."""

    def __init__(self, cfg, clock, rng):
        self.cfg = cfg
        self.clock = clock
        self.rng = rng
        market = cfg["market"]
        self.drift_cfg = market["drift"]
        self.pressure_cfg = market["pressure"]
        self.history_days = market["history_days"]
        self.fixed_buy = dict(market["buy_price"])
        # Sorted so the daily drift draws always happen in the same order.
        self.goods = {}
        for name in sorted(market["sell_base_price"]):
            self.goods[name] = Good(
                name,
                market["sell_base_price"][name],
                self.drift_cfg["start"],
                self.pressure_cfg["start"],
            )
        self.record_history()

    # ---------------------------------------------------------- daily move

    def start_of_day(self):
        """
        Update prices for the new day.

        Drift wanders, pressure recovers, then the day's opening price is
        recorded for the 30 day history line.
        """
        pull = self.drift_cfg["pull_to_centre"]
        step = self.drift_cfg["step"]
        low = self.drift_cfg["min"]
        high = self.drift_cfg["max"]
        recovery = self.pressure_cfg["daily_recovery"]

        for name in sorted(self.goods):          # fixed draw order
            good = self.goods[name]
            wander = self.rng.uniform(-step, step)
            drift = good.drift + pull * (1.0 - good.drift) + wander
            good.drift = max(low, min(high, drift))
            good.pressure = good.pressure + recovery * (1.0 - good.pressure)
        self.record_history()

    def record_history(self):
        for good in self.goods.values():
            good.history.append(money(good.price()))
            if len(good.history) > self.history_days:
                del good.history[0]

    # -------------------------------------------------------------- prices

    def sell_price(self, item):
        """What one unit fetches right now, at the current drift and pressure."""
        good = self.goods.get(item)
        if good is None:
            return None
        return money(good.price())

    def base_price(self, item):
        """The undrifted base, which the bank uses to appraise stored goods."""
        good = self.goods.get(item)
        return money(good.base) if good else money(0)

    def buy_price(self, item):
        """A fixed price. Feed moves with the season's feed price multiplier."""
        if item not in self.fixed_buy:
            return None
        price = self.fixed_buy[item]
        if item == "feed":
            price = price * self.season_feed_multiplier()
        return money(price)

    def season_feed_multiplier(self):
        return self.cfg["seasonal_calendar"][self.clock.month]["feed_price"]

    def cost_to_buy(self, item, qty):
        """Total cost of a purchase, or None if the market does not sell it."""
        unit = self.buy_price(item)
        if unit is None:
            return None
        return money(unit * qty)

    # --------------------------------------------------------------- trade

    def revenue_for(self, item, qty):
        """
        What selling `qty` units would earn, without actually selling.

        The farmer is paid unit by unit at the falling price, so this walks
        the units the same way sell() does.
        """
        good = self.goods.get(item)
        if good is None or qty <= 0:
            return money(0)
        per_unit = self.pressure_cfg["per_unit"]
        pressure = good.pressure
        total = 0.0
        for _ in range(int(qty)):
            total += good.base * good.drift * pressure
            pressure *= per_unit
        return money(total)

    def sell(self, item, qty):
        """
        Sell units, paid one at a time at the falling price.

        Returns (revenue, message). Pushes this good's pressure down, which
        recovers over the following days.
        """
        good = self.goods.get(item)
        if good is None:
            return (money(0), "The market does not buy %s" % (item,))
        if qty <= 0:
            return (money(0), "Nothing to sell")
        per_unit = self.pressure_cfg["per_unit"]
        total = 0.0
        for _ in range(int(qty)):
            total += good.base * good.drift * good.pressure
            good.pressure *= per_unit
        return (money(total), "")

    # ------------------------------------------------------------- reading

    def price_of(self, item):
        """Today's value of one unit, for valuing goods in net worth."""
        price = self.sell_price(item)
        return price if price is not None else money(0)

    def observe(self):
        """What the agent sees: prices only, no drift and no pressure."""
        return {
            "sell_prices": dict(
                (name, self.sell_price(name)) for name in sorted(self.goods)
            ),
            "buy_prices": dict(
                (name, self.buy_price(name)) for name in sorted(self.fixed_buy)
            ),
        }

    def inspect(self):
        """The admin view: drift, pressure and the history line as well."""
        return {
            "goods": dict(
                (name, {
                    "base": good.base,
                    "price": money(good.price()),
                    "drift": round(good.drift, 4),
                    "pressure": round(good.pressure, 4),
                    "history": list(good.history),
                })
                for name, good in sorted(self.goods.items())
            ),
            "buy_prices": dict(
                (name, self.buy_price(name)) for name in sorted(self.fixed_buy)
            ),
            "feed_multiplier": self.season_feed_multiplier(),
        }
