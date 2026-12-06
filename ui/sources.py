"""
Owns: where the window gets its state from.

The window is a viewer and never touches a world. It asks a source for an
observation and draws it. Two sources answer that question the same way:

  LocalSource   the server runs in this process, which is the watch mode
                the specification calls development mode
  HttpSource    the server is somewhere else and answers over the network

Because both return the same admin observation, the window cannot tell
which it is talking to, and nothing in ui/ has to know.
"""

import json

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
except ImportError:                                     # pragma: no cover
    from urllib2 import HTTPError, Request, URLError, urlopen

from server.auth import KEY_HEADER


class LocalSource(object):
    """A server in this process. No socket, no serialising, no delay."""

    def __init__(self, farm):
        self.farm = farm
        self.connected = True
        self.error = ""

    def observe(self):
        return self.farm.handle("GET", "/observe", None, self._key())[1]

    def summary(self):
        return self.farm.handle("GET", "/summary", None, self._key())[1]

    def loans(self):
        return self.farm.handle("GET", "/admin/loans", None, self._key())[1]["requests"]

    def decide(self, request_id, approve, amount=None, months=None, reason=""):
        return self.farm.handle(
            "POST", "/admin/loans/%d/decide" % request_id,
            {"approve": approve, "amount": amount, "months": months, "reason": reason},
            self._key(),
        )[1]

    def set_clock(self, **changes):
        return self.farm.handle("POST", "/admin/clock", changes, self._key())[1]

    def advance(self, ticks):
        return self.farm.handle("POST", "/advance", {"ticks": ticks}, self._key())[1]

    def state(self):
        return self.farm.handle("GET", "/state", None, self._key())[1]

    def _key(self):
        return self.farm.cfg["server"]["admin_key"]

    def describe(self):
        return "in process"


class HttpSource(object):
    """
    A server over the network.

    A call that fails does not bring the window down: it sets connected
    false and keeps the last observation on screen, so a server restart
    looks like a pause rather than a crash.
    """

    def __init__(self, url, key, timeout=3.0):
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = timeout
        self.connected = False
        self.error = "not connected yet"
        self._last = None

    def observe(self):
        answer = self._call("GET", "/observe")
        if answer is not None:
            self._last = answer
        return self._last or {}

    def summary(self):
        return self._call("GET", "/summary") or {}

    def loans(self):
        answer = self._call("GET", "/admin/loans")
        return (answer or {}).get("requests", [])

    def decide(self, request_id, approve, amount=None, months=None, reason=""):
        return self._call("POST", "/admin/loans/%d/decide" % request_id, {
            "approve": approve, "amount": amount,
            "months": months, "reason": reason,
        }) or {"ok": False, "message": self.error}

    def set_clock(self, **changes):
        return self._call("POST", "/admin/clock", changes) or {}

    def advance(self, ticks):
        return self._call("POST", "/advance", {"ticks": ticks}) or {}

    def state(self):
        return self._call("GET", "/state") or {}

    def _call(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(self.url + path, data=data)
        request.add_header(KEY_HEADER, self.key)
        request.add_header("Content-Type", "application/json")
        request.get_method = lambda: method
        try:
            answer = urlopen(request, timeout=self.timeout)
            self.connected = True
            self.error = ""
            return json.loads(answer.read().decode("utf-8"))
        except HTTPError as problem:
            self.connected = True
            self.error = "server said %s" % problem.code
            return None
        except (URLError, ValueError, OSError) as problem:
            self.connected = False
            self.error = "cannot reach %s: %s" % (self.url, problem)
            return None

    def describe(self):
        return self.url if self.connected else "%s (offline)" % self.url
