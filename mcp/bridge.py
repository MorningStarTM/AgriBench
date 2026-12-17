"""
Owns: the entry point, and the two ways in.

Named bridge.py rather than server.py on purpose. This folder goes on
sys.path when it runs, and a module called server here would shadow the
project's own `server` package for anything that imported both.

    python mcp/bridge.py --stdio
    python mcp/bridge.py --http --port 8900
    python mcp/bridge.py --http --port 8901 --owner

stdio is for a client that launches this as a child process, which is
how desktop clients do it. HTTP is for everything else, and is what sits
behind nginx: one endpoint, one POST per message, a JSON reply.

Options, all of which also read from the environment so a systemd unit
or a container does not need a command line:

    --farm URL        where the AgriBench server is   AGRIBENCH_URL
    --key KEY         the key to use                  AGRIBENCH_AGENT_KEY
                                                      AGRIBENCH_ADMIN_KEY
    --owner           the owner's tools, not the agent's
    --host HOST       what to bind, HTTP only         MCP_HOST
    --port PORT       what port, HTTP only            MCP_PORT
    --path PATH       the endpoint path, HTTP only    MCP_PATH

--owner serves a different tool list against the same farm: what needs
attention, how the run is going, the three journals, and the one call
that answers a loan request. It needs the admin key, which the agent's
bridge must never be given, so the two run as two processes. See
mcp/owner.py for why that separation is the benchmark rather than a
precaution.

Bind to 127.0.0.1 and let nginx hold the public port and the TLS. The
default does that. Binding this straight at the internet would put an
unauthenticated door on the farm, because the agent key lives in this
process and not in the caller's request.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from farm import DEFAULT_URL, Farm, FarmError        # noqa: E402
from owner import OwnerTools                          # noqa: E402
from protocol import (OWNER_INFO, OWNER_INSTRUCTIONS,  # noqa: E402
                      Session, parse)
from toolset import Tools                            # noqa: E402

DEFAULT_PATH = "/mcp"
DEFAULT_PORT = 8900
OWNER_PORT = 8901


# ------------------------------------------------------------------- stdio

def run_stdio(session):
    """
    One JSON message a line in, one a line out.

    Nothing but protocol may go to stdout, so every word of logging goes
    to stderr. A stray print here is not a cosmetic bug: it corrupts the
    stream and the client disconnects.
    """
    _log("agribench MCP on stdio")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message, failed = parse(line)
        reply = failed if failed is not None else session.handle(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    _log("stdin closed, stopping")
    return 0


# -------------------------------------------------------------------- HTTP

def make_handler(session, path):
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass                        # the access log is nginx's job

        def do_POST(self):              # noqa: N802
            if self.path.rstrip("/") not in ("", path.rstrip("/")):
                return self._send(404, {"error": "no such endpoint"})

            # DNS rebinding protection: a browser on some other page must
            # not be able to drive the farm through a local bridge.
            origin = self.headers.get("Origin")
            if origin and not _origin_ok(origin):
                return self._send(403, {"error": "origin not allowed"})

            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8") if length else ""
            message, failed = parse(raw)
            if failed is not None:
                return self._send(400, failed)

            reply = session.handle(message)
            if reply is None:
                # A notification. Accepted, nothing to say back.
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            return self._send(_status_for(reply), reply)

        def do_GET(self):               # noqa: N802
            # No server-initiated stream: every reply is scoped to its
            # own POST, so there is nothing for a standing GET to carry.
            if self.path.rstrip("/") in ("/health", "/healthz"):
                # The session's own name, so curl on the health route
                # tells the two bridges apart. They are the same image
                # on different ports and the only difference that
                # matters is which key is inside.
                return self._send(200, {"ok": True, "server": session.name})
            self._send(405, {"error": "POST to %s" % path})

        def do_DELETE(self):            # noqa: N802
            self._send(405, {"error": "this server keeps no session"})

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None

    return Handler


def _origin_ok(origin):
    return origin.startswith("http://127.0.0.1") or \
        origin.startswith("http://localhost")


def _status_for(reply):
    """
    The HTTP status for a JSON-RPC reply.

    The spec asks for particular statuses on particular errors, so a
    client can tell a protocol problem from a transport one without
    reading the body.
    """
    error = reply.get("error")
    if not error:
        return 200
    code = error.get("code")
    if code == -32601:
        return 404
    if code in (-32600, -32602, -32700, -32022, -32020, -32021):
        return 400
    return 500


def run_http(session, host, port, path):
    from http.server import ThreadingHTTPServer

    httpd = ThreadingHTTPServer((host, port), make_handler(session, path))
    _log("agribench MCP on http://%s:%d%s" % (host, port, path))
    _log("put nginx in front: see mcp/nginx.conf.example")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        _log("stopping")
    finally:
        httpd.server_close()
    return 0


# ------------------------------------------------------------------- wiring

def _log(message):
    sys.stderr.write("[agribench-mcp] %s\n" % message)
    sys.stderr.flush()


def build(url, key, actions=None, owner=False):
    """A session against this farm, with the tool list already fetched."""
    farm = Farm(url=url, key=key)
    if owner:
        return Session(OwnerTools(farm), name="agribench-owner",
                       info=OWNER_INFO, instructions=OWNER_INSTRUCTIONS)
    return Session(Tools(farm, actions=actions))


def main(argv):
    options = _options(argv)
    if options.get("help"):
        print(__doc__)
        return 0

    url = options.get("farm") or os.environ.get("AGRIBENCH_URL", DEFAULT_URL)
    owner = bool(options.get("owner"))
    variable = "AGRIBENCH_ADMIN_KEY" if owner else "AGRIBENCH_AGENT_KEY"
    key = options.get("key") or os.environ.get(variable)
    if not key:
        _log("no %s key. Pass --key or set %s. The farm prints both keys "
             "when `python run.py server` starts."
             % ("admin" if owner else "agent", variable))
        return 2

    session = build(url, key, owner=owner)
    try:
        # Fetched once, now, so a misconfigured URL or a wrong key fails
        # here with a plain message instead of inside the first tool call
        # an agent makes, where the model has to work out what went wrong.
        count = len(session.tools.listing())
    except FarmError as error:
        _log(str(error))
        return 2
    _log("%d %s tools, farm at %s"
         % (count, "owner" if owner else "agent", url))

    if options.get("http"):
        host = options.get("host") or os.environ.get("MCP_HOST", "127.0.0.1")
        port = int(options.get("port")
                   or os.environ.get("MCP_PORT",
                                     OWNER_PORT if owner else DEFAULT_PORT))
        path = options.get("path") or os.environ.get("MCP_PATH", DEFAULT_PATH)
        return run_http(session, host, port, path)
    return run_stdio(session)


def _options(argv):
    """--flag value, and bare --flag for the switches."""
    switches = ("stdio", "http", "help", "owner")
    out = {}
    rest = list(argv)
    while rest:
        token = rest.pop(0)
        if not token.startswith("--"):
            continue
        name = token[2:]
        if name in switches:
            out[name] = True
        elif rest:
            out[name] = rest.pop(0)
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
