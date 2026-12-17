"""
Owns: the web application and route registration.

Builds the app, holds the single live world, and mounts the agent routes
and the admin routes. The engine is advanced only by loop.py or by an
admin advance call.

The wire is the standard library's own HTTP server rather than a web
framework, so the project needs nothing beyond pygame, which is what the
specification asks for. Routing is a function that takes a method, a path
and a body, which means every call can be tested without a socket; the
network tests then prove the socket layer on top of it.
"""

import json
import os
import threading
import time

try:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import urlparse
except ImportError:                                     # pragma: no cover
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from urlparse import urlparse

import agent_api
from engine.config import load_config
from engine.logs import default_path
from server import auth, persistence, routes_admin, routes_agent
from server.loop import Clockwork, Ticker


class FarmServer(object):
    """The world, its clock and the rules about who may do what."""

    def __init__(self, seed=0, cfg=None, log_path=None, resume=False):
        self.cfg = load_config() if cfg is None else cfg
        self.terms = self.cfg["server"]
        self.seed = seed
        self.log_path = log_path or default_path(seed)
        self.clockwork = Clockwork(self.cfg)
        self.lock = threading.RLock()
        self.running = False
        self._saved_tick = 0
        self.caught_up = None
        self._stopping = False

        state = persistence.saved_state(self.terms["state_file"]) if resume else None
        if state:
            self.seed = state["seed"]
            self.log_path = state["log_path"]
            (self.agent, self.admin, self.world,
             self.caught_up) = persistence.resume(self.cfg, state)
            # A farm that catches up comes back running. pause_on_stop
            # paused it so a clean stop lost no ticks; with catch-up the
            # ticks are not lost, they are owed and have just been paid,
            # and coming back to a frozen farm would only mean the next
            # gap was not counted either.
            # Two different pauses. The owner's, which survives a
            # restart and stops the clock owing anything; and the one a
            # clean stop applies, which only exists so a farm that does
            # not catch up loses nothing while it is shut.
            paused = bool(state.get("paused"))
            if not self.terms.get("catch_up_on_resume"):
                paused = paused or (state.get("stopped_cleanly")
                                    and self.terms["pause_on_stop"])
            self.clockwork.set(paused, state.get("seconds_per_tick"),
                               state.get("mode"))
            self._saved_tick = self.world.clock.tick
        else:
            self._fresh()

    def _fresh(self):
        self.agent, self.admin, self.world = agent_api.new_run(
            seed=self.seed, cfg=self.cfg, log_path=self.log_path
        )

    def door(self, role):
        return self.admin if role == auth.ADMIN else self.agent

    # -------------------------------------------------------------- clock

    def step(self, real_seconds=None):
        """Turn real time into ticks. Does nothing in virtual clock mode."""
        with self.lock:
            if self.world.ended:
                return 0
            ticks = self.clockwork.ticks_for(real_seconds)
            if ticks:
                self.world.advance(ticks)
                self._maybe_save()
            return ticks

    def set_clock(self, paused=None, seconds_per_tick=None, mode=None):
        """The admin's clock controls. Every change is written to the log."""
        with self.lock:
            change = self.clockwork.set(paused, seconds_per_tick, mode)
            change = dict(change)
            change["tick"] = self.world.clock.tick
            if self.world.log is not None:
                self.world.log.write("clock", change)
            return change

    def advance(self, ticks):
        """Move time forward by hand. Virtual clock mode only."""
        with self.lock:
            if self.clockwork.mode != "virtual":
                return {"ok": False,
                        "message": "advance works in virtual clock mode only"}
            self.world.advance(int(ticks))
            self._maybe_save()
            return {"ok": True, "tick": self.world.clock.tick}

    def state(self):
        out = self.clockwork.state()
        out["tick"] = self.world.clock.tick
        out["ended"] = self.world.ended
        out["seed"] = self.seed
        return out

    def away(self):
        """
        What the last gap cost: an owner route, not an agent one.

        /state is the agent's, and the agent is told the tick and the day
        but never a real-world duration, because nothing else in the
        engine gives it one. The gap is the owner's business.
        """
        with self.lock:
            return {"caught_up": self.caught_up, "tick": self.world.clock.tick,
                    "day": self.world.clock.day_of_run}

    # ------------------------------------------------------------- saving

    def save(self):
        with self.lock:
            state = persistence.save(self)
            self._saved_tick = self.world.clock.tick
            return state

    def _maybe_save(self):
        every = self.terms["autosave_every_ticks"]
        if every and self.world.clock.tick - self._saved_tick >= every:
            self.save()

    def reset(self, seed=None, log_path=None):
        with self.lock:
            self.seed = int(self.seed if seed is None else seed)
            self.log_path = log_path or default_path(self.seed)
            self._fresh()
            self._saved_tick = 0
            return {"ok": True, "seed": self.seed, "tick": 0}

    def stop(self):
        """
        Stop serving. A stopped server pauses rather than losing ticks.

        The run is saved first, so the next start resumes from here and no
        game time passes while nobody is playing. An outage must never
        punish the agent for being away.
        """
        with self.lock:
            self.running = False
            # Saved before the stop pauses it, so the file records whether
            # the owner had paused the farm or merely closed it. The two
            # look identical afterwards and mean opposite things: a farm
            # closed for the night owes the time away, and a farm paused
            # on purpose owes nothing, because pausing is how you say
            # "nothing happens until I say so".
            self._stopping = True
            self.save()
            if self.terms["pause_on_stop"]:
                self.clockwork.paused = True
            if self.world.log is not None:
                self.world.log.write("stopped", {"tick": self.world.clock.tick})

    # --------------------------------------------------------- the routes

    def handle(self, method, path, body, key):
        """
        One API call. Returns (status, payload).

        The key decides who is asking before anything else happens, so an
        agent key reaching an admin route never gets as far as the world.
        """
        # The one call that needs no key. It says whether the process is
        # up and nothing whatever about the farm, because a container
        # orchestrator has to be able to ask that before it has any
        # credentials and an uptime check should never need one.
        if method == "GET" and path == "/health":
            return (200, {"ok": True})

        role = auth.who(self.cfg, key)
        allowed, message = auth.may(role, path)
        if not allowed:
            return (401 if role is None else 403, {"ok": False, "message": message})

        with self.lock:
            for routes in (routes_agent, routes_admin):
                answer = routes.handle(self, method, path, body or {}, role)
                if answer is not None:
                    return answer
        return (404, {"ok": False, "message": "no such call: %s %s" % (method, path)})


# ---------------------------------------------------------------- the wire

def make_handler(farm):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            """Quiet: the run log is the record, not the console."""

        def _answer(self, status, payload):
            data = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            key = self.headers.get(auth.KEY_HEADER, "")
            self._answer(*farm.handle("GET", path, None, key))

        def do_POST(self):
            path = urlparse(self.path).path
            key = self.headers.get(auth.KEY_HEADER, "")
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except ValueError:
                self._answer(400, {"ok": False, "message": "the body is not JSON"})
                return
            self._answer(*farm.handle("POST", path, body, key))

    return Handler


class Serving(object):
    """A running server: the socket and the thread that drives its clock."""

    def __init__(self, farm, host=None, port=None):
        self.farm = farm
        host = farm.terms["host"] if host is None else host
        port = farm.terms["port"] if port is None else port
        self.http = HTTPServer((host, port), make_handler(farm))
        self.host, self.port = self.http.server_address
        self.ticker = Ticker(farm)
        self._thread = None

    def start(self):
        self.farm.running = True
        self._thread = threading.Thread(target=self.http.serve_forever)
        self._thread.daemon = True
        self._thread.start()
        self.ticker.start()
        return self

    def stop(self):
        self.ticker.stop()
        self.farm.stop()
        self.http.shutdown()
        self.http.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def url(self):
        return "http://%s:%d" % (self.host, self.port)

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.stop()


def serve(seed=0, cfg=None, resume=True, host=None, port=None):
    """
    Start a server and keep it running until the process is stopped.

    This is the only entry point that resolves the keys, because it is
    the only one that opens a socket a stranger might find. Everything
    else -- the tests, the window, a bot -- builds a FarmServer directly
    and keeps the config's own keys, which is what makes them easy to
    work with on a laptop.
    """
    cfg = load_config() if cfg is None else cfg
    source = auth.resolve(cfg)
    # The environment over the config, same rule as the keys, and for the
    # same reason: a container cannot edit a config file but it can
    # always set a variable. The default stays 127.0.0.1, so binding
    # wider is a thing someone asked for and never a thing that happened.
    host = host or os.environ.get("AGRIBENCH_HOST")
    port = port or os.environ.get("AGRIBENCH_PORT")
    farm = FarmServer(seed=seed, cfg=cfg, resume=resume)
    serving = Serving(farm, host=host, port=int(port) if port else None).start()
    print("AgriBench server on %s, seed %s, %s clock"
          % (serving.url(), farm.seed, farm.clockwork.mode))
    gap = farm.caught_up
    if gap and gap["ticks"]:
        print("away %.0f minutes: caught up %d tick(s), now day %d"
              % (gap["away_seconds"] / 60.0, gap["ticks"],
                 farm.world.clock.day_of_run))
        if gap["dropped"]:
            print("  %d tick(s) over the ceiling were not run "
                  "(server.max_catch_up_ticks)" % gap["dropped"])
    print("agent key %r (%s), admin key %r (%s)"
          % (farm.terms["agent_key"], source["agent_key"],
             farm.terms["admin_key"], source["admin_key"]))
    if "generated" in source.values():
        print("keys kept in %s. Set %s and %s to choose your own."
              % (auth.key_path(cfg), auth.ENV["agent_key"],
                 auth.ENV["admin_key"]))
    if farm.terms["agent_key"] == auth.SHIPPED["agent_key"]:
        print("WARNING: this is the shipped agent key. Anything that can "
              "reach this port is playing your farm.")
    print("state saved to %s, log at %s"
          % (farm.terms["state_file"], farm.log_path))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nstopping, the run is saved")
        serving.stop()
    return farm
