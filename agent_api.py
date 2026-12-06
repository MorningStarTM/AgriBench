"""
Owns: observe() and act(). The only door the AI agent uses.

The same functions serve the in process case and the server. A test, a
baseline bot or an AI model all go through this file and nothing else, so
nothing in the engine knows or cares which is on the other side.

Two keys, two sets of calls. The agent may observe, act, say when it will
be back and read the summary. The admin may do all of that plus advance
the clock, decide loans and see the hidden detail: price drift and the
death risk behind each pen. The agent can never approve its own loan,
because the call that does it is not on this object.

Everything an agent does is written to the run log with the game tick it
took effect on, so a replay reproduces the run exactly even though the
real arrival times were different.
"""

from engine import actions as action_handlers
from engine.config import load_config
from engine.journals import Journals
from engine.logs import RunLog
from engine.world import World

# Actions that happen where the farmer stands and need no walk, so they
# run at once rather than joining the queue.
from engine.actions import INSTANT


class AgentAPI(object):
    """What the agent may do. Nothing here can reach an admin call."""

    def __init__(self, world, log=None):
        self.world = world
        self.log = log
        self.next_visit_hours = None
        self._visit_started = None
        self._visit_actions = 0

    # ------------------------------------------------------------ reading

    def observe(self):
        """The current state, as the agent sees it."""
        return self.world.observe(admin=False)

    def observe_text(self, limit_words=400):
        """
        The same state as a short plain text summary, for small models.

        Kept under the word limit by dropping the least useful lines from
        the bottom, so what survives is always the top of the list rather
        than a sentence cut in half.
        """
        lines = _summarise(self.world)
        while _words(lines) > limit_words and len(lines) > 6:
            lines.pop()
        return "\n".join(lines)

    def summary(self):
        """The run summary metrics."""
        return self.world.summary()

    # ------------------------------------------------------------- acting

    def act(self, action):
        """
        Add one task to the farmer's queue, or run an instant action.

        Returns the usual result shape, so the agent always reads its own
        errors. The observation the agent saw is logged with the action, so
        a replay can show what it was looking at when it decided.
        """
        if self._visit_started is None:
            self._visit_started = self.world.clock.tick

        seen = self.observe() if self.log is not None else None
        note = action.get("note") if isinstance(action, dict) else None

        if isinstance(action, dict) and action.get("a") in INSTANT:
            result = action_handlers.perform(self.world, action)
        else:
            result = self.world.enqueue(action)

        self._visit_actions += 1
        if self.log is not None:
            self.log.decision(self.world.clock.tick, seen, action, result, note)
        if self.world.journals is not None:
            self.world.journals.action(self.world, action, result, note)
        return result

    def act_all(self, actions):
        """Queue a list of actions, stopping at the first one refused."""
        results = []
        for action in actions:
            result = self.act(action)
            results.append(result)
            if not result["ok"]:
                break
        return results

    def next_visit(self, hours):
        """
        Say when the agent will be back, in game hours.

        It is shown to the admin and written to the log. It does not stop
        the world: the farmer keeps working the queue meanwhile.
        """
        self.next_visit_hours = float(hours)
        if self._visit_started is not None:
            if self.log is not None:
                self.log.visit(self._visit_started, self.world.clock.tick,
                               self._visit_actions, self.next_visit_hours)
            if self.world.journals is not None:
                self.world.journals.visit(
                    self.world, self._visit_started, self.world.clock.tick,
                    self._visit_actions, self.next_visit_hours)
        self._visit_started = None
        self._visit_actions = 0
        return {"ok": True, "next_visit_hours": self.next_visit_hours}


class AdminAPI(AgentAPI):
    """Everything the agent may do, plus the calls only the owner may make."""

    def observe(self, admin=True):
        return self.world.observe(admin=admin)

    def advance(self, ticks):
        """Move time forward. Virtual clock mode only."""
        self.world.advance(int(ticks))
        return {"ok": True, "tick": self.world.clock.tick}

    def loans(self):
        """Pending and past loan requests."""
        return [r.observe() for r in self.world.bank.requests]

    def decide(self, request_id, approve, amount=None, months=None, reason=""):
        """
        Approve, change or reject a loan request, with a reason.

        The formula's own answer is logged beside the decision, so the two
        can be compared later.
        """
        bank = self.world.bank
        request = None
        for candidate in bank.requests:
            if candidate.id == request_id:
                request = candidate
                break
        if request is None:
            return {"ok": False, "message": "There is no request %r" % (request_id,)}

        formula = request.formula_amount
        if approve:
            granted = request.asked if amount is None else amount
            done, message = bank.approve(self.world, request, granted, months, reason)
        else:
            done, message = bank.reject(request, reason)

        if self.log is not None:
            self.log.loan(self.world.clock.tick, request.observe(), formula,
                          request.status, request.reason, by="owner")
        if self.world.journals is not None:
            self.world.journals.loan(self.world, request.observe(), formula,
                                     request.status, request.reason, by="owner")
        return {"ok": done, "message": message, "request": request.observe()}


def new_run(seed=0, cfg=None, log_path=None, logging=True, overrides=None,
            journals=None):
    """
    Start a world, its log, its three journals and both doors onto it.

    Returns (agent, admin, world). The agent and the admin share one world,
    which is the point: the owner watches the same run the agent is
    playing.

    The journals follow the log unless asked otherwise, because they are
    read alongside it: a run worth logging is a run worth being able to
    account for. Tests pass logging=False and get neither, so they write
    nothing to disk.
    """
    cfg = load_config(overrides=overrides) if cfg is None else cfg
    world = World(seed=seed, cfg=cfg)
    log = RunLog(path=log_path, seed=seed, cfg=None, enabled=logging)
    world.log = log
    world.journals = Journals(
        log_path=log.path, seed=seed,
        enabled=logging if journals is None else journals,
    )
    return (AgentAPI(world, log), AdminAPI(world, log), world)


# ------------------------------------------------------------ text summary

def _words(lines):
    return sum(len(line.split()) for line in lines)


def _summarise(world):
    """The state in plain sentences, most useful first."""
    clock = world.clock
    money_now = world.finance
    farmer = world.farmer
    season = world.season()

    lines = [
        "Day %d, %s %d of year %d. %d ticks left today."
        % (clock.day_of_run, clock.month, clock.day_of_month, clock.year,
           clock.ticks_left_in_day),
        "Cash %.2f, debt %.2f, net worth %.2f."
        % (money_now.cash, world.debt(), world.net_worth()),
        "This month crops yield x%.2f and animals die x%.2f as often."
        % (season["crop_yield"], season["death_factor"]),
        "Farmer at %d,%d with a %s carrying %d of %d: %s."
        % (farmer.pos[0], farmer.pos[1], farmer.vehicle.replace("_", " "),
           farmer.inventory.used, farmer.inventory.capacity,
           _items(farmer.inventory.totals())),
        "Queue: %s." % (", ".join(t.describe() for t in farmer.queue[:5])
                        or "empty"),
    ]

    states = {}
    for plot in world.plots:
        if plot.unlocked:
            key = plot.state if not plot.crop else "%s %s" % (plot.crop, plot.state)
            states.setdefault(key, []).append(plot.id)
    lines.append("Plots: " + "; ".join(
        "%s %s" % (key, _runs(ids)) for key, ids in sorted(states.items())
    ) + ".")

    prices = world.market.observe()["sell_prices"]
    lines.append("Market pays " + ", ".join(
        "%s %.2f" % (item, price) for item, price in sorted(prices.items())
    ) + ".")

    for building in sorted(world.storage.buildings):
        shed = world.storage.buildings[building]
        if shed.owned:
            lines.append("%s %d of %d: %s."
                         % (building.replace("_", " "), shed.used, shed.capacity,
                            _items(shed.totals())))

    for pen in world.pens:
        if pen.built and pen.count:
            lines.append("%s: %d %s, health %s, feeder %.1f days, clean %d%s."
                         % (pen.name.replace("_", " "), pen.count, pen.kind,
                            pen.health(), pen.feeder_days_left(),
                            int(pen.cleanliness),
                            ", vaccinated" if pen.vaccinated() else ""))

    bank = world.bank.observe(world)
    lines.append("Bank: %d loan(s), owes %.2f, would lend %.2f (%s rule)."
                 % (len(bank["loans"]), bank["debt"], bank["borrow_limit"],
                    bank["limited_by"]))

    failures = [r for r in world.last_results[-5:] if not r["ok"]]
    if failures:
        lines.append("Last errors: " + "; ".join(r["message"] for r in failures))

    return lines


def _items(totals):
    if not totals:
        return "nothing"
    return ", ".join("%d %s" % (qty, item) for item, qty in sorted(totals.items()))


def _runs(ids):
    """Turn [1,2,3,7] into "1-3,7", so a long plot list stays short."""
    ids = sorted(ids)
    parts = []
    start = previous = ids[0]
    for current in ids[1:]:
        if current == previous + 1:
            previous = current
            continue
        parts.append(_span(start, previous))
        start = previous = current
    parts.append(_span(start, previous))
    return ",".join(parts)


def _span(start, end):
    return str(start) if start == end else "%d-%d" % (start, end)
