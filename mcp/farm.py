"""
Owns: talking to a running AgriBench server over HTTP.

The MCP bridge does not hold a world. The sim runs on its own server,
which owns the clock and the save file, and this is a client of it. That
split is deliberate and it is the only one that works for how this is
deployed: the farm runs all the time on a box somewhere, and an agent
connects, plays, and goes away again. A bridge with a world of its own
would fork the farm the first time it restarted, and two agents would
each get their own private universe.

So there is one source of truth and this holds nothing but a URL and a
key. It can be restarted, run twice behind a load balancer, or killed
mid-call, and the farm does not notice.

Standard library only, like the server it talks to.
"""

import json

try:                                  # Python 3
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen
except ImportError:                   # pragma: no cover
    raise SystemExit("mcp/farm.py needs Python 3")

# The port engine/config.py gives the server. This file may not import
# the engine, so the number is repeated here and tests/test_mcp.py pins
# the two together: a bridge whose default cannot reach the farm's
# default is a bridge that fails on a first install and nowhere else.
DEFAULT_URL = "http://127.0.0.1:8731"
KEY_HEADER = "X-Key"


class FarmError(Exception):
    """The farm said no, or could not be reached at all."""

    def __init__(self, message, status=None, reachable=True):
        Exception.__init__(self, message)
        self.status = status
        self.reachable = reachable


class Farm(object):
    """A running AgriBench server, seen from outside."""

    def __init__(self, url=DEFAULT_URL, key=None, timeout=10.0):
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = float(timeout)

    # ------------------------------------------------------------- the wire

    def call(self, method, path, body=None):
        """
        One API call. Returns the decoded payload.

        A refusal from the farm is raised as FarmError with the status,
        because the tool layer above wants to tell a 403 apart from a
        connection that was never made: one is the agent's mistake and
        the other is the deployment's.
        """
        data = None
        headers = {"Accept": "application/json"}
        if self.key:
            headers[KEY_HEADER] = self.key
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = Request(self.url + path, data=data, headers=headers,
                          method=method)
        try:
            handle = urlopen(request, timeout=self.timeout)
        except HTTPError as error:
            payload = _decode(error.read())
            message = payload.get("message") if isinstance(payload, dict) else None
            raise FarmError(message or "the farm refused: HTTP %s" % error.code,
                            status=error.code)
        except URLError as error:
            raise FarmError(
                "cannot reach the farm at %s (%s). Is `python run.py server` "
                "running?" % (self.url, error.reason),
                reachable=False)
        except OSError as error:       # socket timeouts and the like
            raise FarmError("cannot reach the farm at %s (%s)"
                            % (self.url, error), reachable=False)

        with handle:
            return _decode(handle.read())

    # ------------------------------------------------------------ the calls

    def observe(self):
        return self.call("GET", "/observe")

    def observe_text(self):
        return self.call("GET", "/observe_text").get("text", "")

    def summary(self):
        return self.call("GET", "/summary")

    def state(self):
        return self.call("GET", "/state")

    def actions(self):
        """Every action the farm will accept, with its arguments."""
        return self.call("GET", "/actions")

    def act(self, action):
        return self.call("POST", "/act", action)

    def act_all(self, actions):
        return self.call("POST", "/act_all", {"actions": actions})

    def next_visit(self, hours):
        return self.call("POST", "/next_visit", {"hours": hours})

    # ------------------------------------------------- the owner's calls
    # All behind the admin key. A Farm built with the agent key gets a
    # 403 from every one of them, which is the point: the separation is
    # the server's to enforce, not this client's to remember.

    def attention(self):
        """What needs doing, worst first."""
        return self.call("GET", "/admin/attention")

    def progress(self):
        """How the run is going: net worth, months, what the farm owns."""
        return self.call("GET", "/admin/progress")

    def report(self):
        """The three journals of the whole run, read from their files."""
        return self.call("GET", "/admin/report")

    def journals(self):
        """The three journals' live view of the world as it stands."""
        return self.call("GET", "/admin/journals")

    def history(self):
        """The last sixty day records and every month report."""
        return self.call("GET", "/admin/history")

    def loans(self):
        return self.call("GET", "/admin/loans")

    def decide(self, request_id, approve, amount=None, months=None, reason=""):
        return self.call("POST", "/admin/loans/%d/decide" % int(request_id),
                         {"approve": bool(approve), "amount": amount,
                          "months": months, "reason": reason})

    def away(self):
        return self.call("GET", "/admin/away")

    def set_clock(self, paused=None, seconds_per_tick=None, mode=None):
        body = {}
        if paused is not None:
            body["paused"] = bool(paused)
        if seconds_per_tick is not None:
            body["seconds_per_tick"] = float(seconds_per_tick)
        if mode is not None:
            body["mode"] = mode
        return self.call("POST", "/admin/clock", body)

    def save(self):
        return self.call("POST", "/admin/save")

    def alive(self):
        """Whether the farm is up, without raising."""
        try:
            self.state()
            return True
        except FarmError:
            return False


def _decode(raw):
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return {"message": raw.decode("utf-8", "replace")[:500]}
