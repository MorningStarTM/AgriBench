"""
Owns: the real time loop and the virtual clock.

In real time mode it converts elapsed seconds into a tick count using
seconds_per_tick (default 7.5) and calls world.advance(n). In virtual clock
mode time moves only when a caller asks. The engine cannot tell the
difference and must give the same results either way.

A tick is never split. The leftover real time is carried into the next
step, so a minute at one speed gives the same number of ticks however the
steps happened to fall, and a slow frame never loses game time.
"""

import threading
import time

REAL = "real"
VIRTUAL = "virtual"


class Clockwork(object):
    """How real seconds become ticks, and whether they do at all."""

    def __init__(self, cfg):
        self.seconds_per_tick = float(cfg["time"]["seconds_per_tick"])
        self.mode = cfg["server"]["clock_mode"]
        self.batch_limit = cfg["server"]["tick_batch_limit"]
        self.paused = False
        self.carry = 0.0
        self.last_real = time.time()
        self.changes = []

    def ticks_for(self, real_seconds=None):
        """How many ticks this much real time is worth. Never splits a tick."""
        now = time.time()
        if real_seconds is None:
            real_seconds = now - self.last_real
        self.last_real = now

        if self.mode != REAL or self.paused:
            return 0
        if self.seconds_per_tick <= 0:
            return self.batch_limit
        self.carry += real_seconds
        ticks = int(self.carry / self.seconds_per_tick)
        self.carry -= ticks * self.seconds_per_tick
        return min(ticks, self.batch_limit)

    def set(self, paused=None, seconds_per_tick=None, mode=None):
        """The admin's clock controls. The caller logs the change."""
        if paused is not None:
            self.paused = bool(paused)
        if seconds_per_tick is not None:
            self.seconds_per_tick = max(0.0, float(seconds_per_tick))
            self.carry = 0.0
        if mode is not None:
            self.mode = mode
            self.carry = 0.0
        change = self.state()
        self.changes.append(change)
        return change

    def state(self):
        return {"paused": self.paused, "seconds_per_tick": self.seconds_per_tick,
                "mode": self.mode}


class Ticker(object):
    """The thread that keeps a real time server moving."""

    def __init__(self, farm, interval=0.05):
        self.farm = farm
        self.interval = interval
        self.thread = None
        self.running = False

    def start(self):
        self.running = True
        self.farm.clockwork.last_real = time.time()
        self.thread = threading.Thread(target=self._run)
        self.thread.daemon = True
        self.thread.start()
        return self

    def _run(self):
        while self.running:
            self.farm.step()
            time.sleep(self.interval)

    def stop(self):
        self.running = False
        if self.thread is not None:
            self.thread.join(timeout=2)
