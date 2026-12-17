"""
Owns: the MCP protocol, with no idea what it is being spoken over.

One class, `Session`, takes a decoded JSON-RPC message and gives back
the reply or None for a notification. stdio and HTTP both just move
bytes around it, which is what makes the whole thing testable without a
socket or a subprocess.

Two eras are spoken, on purpose.

The 2026-07-28 revision dropped the handshake: there is no `initialize`,
each request carries its protocol version in `params._meta`, and a
client asks `server/discover` what it is talking to. Revisions up to
2025-11-25 did the opposite, with `initialize`, an `initialized`
notification and a session. Real clients are spread across both, and a
server that speaks only the new one is unreachable from most of what is
installed today, while one that speaks only the old one is deprecated.
So both are answered and neither is required: this server holds no
session state, so an old client's handshake is simply answered politely
and forgotten.

There is no SDK here. The official one needs Python 3.10 and this
project runs on 3.8, and MCP is JSON-RPC with a fixed set of method
names, which the standard library already does. The same reasoning that
kept FastAPI out of the server keeps the SDK out of this.
"""

import json

# Newest first: the first one a client will accept is the one used.
SUPPORTED = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26")
LATEST = SUPPORTED[0]

VERSION_META = "io.modelcontextprotocol/protocolVersion"
CLIENT_INFO_META = "io.modelcontextprotocol/clientInfo"
SERVER_INFO_META = "io.modelcontextprotocol/serverInfo"

SERVER_INFO = {"name": "agribench", "version": "1.0.0"}

INSTRUCTIONS = (
    "AgriBench is a farm business simulation that runs on a clock whether "
    "or not you are connected: one game day takes thirty real minutes, so "
    "two hours away is four game days of crops ripening, animals eating "
    "and goods going off.\n\n"
    "Start with farm_observe_brief to see where things stand. Actions are "
    "mostly queued, not instant: the farmer walks to the job, so a reply "
    "saying 'queued' means it will happen, not that it has. Use farm_do to "
    "send a whole visit's plan at once.\n\n"
    "Three things cost you if you ignore them. Goods age everywhere they "
    "wait, in the pen, the cart, the loading bay and storage alike, so "
    "production you never deal with is production you never had. A full "
    "feeder lasts two game days unless you buy a bigger trough, and hungry "
    "animals stop producing and then start dying. And selling is done by "
    "vehicle: load the bay and dispatch it, and the money arrives when the "
    "vehicle does.\n\n"
    "Before you disconnect, call farm_next_visit with how many game hours "
    "until you are back. Nothing pauses, but the run is judged on whether "
    "you left the farm in a state that survives your absence."
)

OWNER_INFO = {"name": "agribench-owner", "version": "1.0.0"}

OWNER_INSTRUCTIONS = (
    "These tools watch an AgriBench farm; they do not play it. The farm "
    "is a business simulation that an AI agent is running, on a clock "
    "that moves whether or not anyone is connected: one game day takes "
    "thirty real minutes.\n\n"
    "You are the owner here, not the farmer. There is no plant or sell "
    "tool, and that is deliberate -- the agent plays through a separate "
    "connection with a key that cannot reach any of these.\n\n"
    "When asked how the farm is doing, call farm_attention. It answers in "
    "sentences, worst first, and says what ignoring each thing costs. For "
    "how the run is going rather than what needs doing, call "
    "farm_progress. Quote the numbers it gives you; do not estimate "
    "them.\n\n"
    "The one thing you can change is a loan. farm_loans shows requests "
    "waiting, farm_decide answers one. Say what the bank's own formula "
    "would have allowed before recommending anything, and ask the owner "
    "before approving: the whole reason this is the owner's call is that "
    "the agent must not grant its own borrowing.\n\n"
    "Losses are the thing to watch. Spoiled goods and dead animals never "
    "touch the ledger, so revenue can look healthy while the farm is "
    "quietly bleeding. farm_books reports them beside the revenue they "
    "cancel out."
)

# JSON-RPC and MCP error codes.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
UNSUPPORTED_PROTOCOL_VERSION = -32022


class Session(object):
    """One MCP conversation. Holds no state between calls, by design."""

    def __init__(self, tools, name="agribench", info=None, instructions=None):
        self.tools = tools
        self.name = name
        # The owner's bridge and the agent's are the same protocol over a
        # different tool list, so they differ only in what they say about
        # themselves. A client showing both needs them to say different
        # things, or the person picks the wrong one.
        self.info = info or SERVER_INFO
        self.instructions = instructions or INSTRUCTIONS

    # ------------------------------------------------------------ dispatch

    def handle(self, message):
        """
        One decoded JSON-RPC message in, one reply or None out.

        None means there is nothing to send: the message was a
        notification, and a notification never gets an answer.
        """
        if not isinstance(message, dict):
            return _error(None, INVALID_REQUEST, "a message must be an object")

        method = message.get("method")
        message_id = message.get("id")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(message_id, INVALID_PARAMS, "params must be an object")

        if method is None:
            return _error(message_id, INVALID_REQUEST, "no method")

        # A notification has no id and is never answered, whatever it is.
        if message_id is None:
            return None

        wanted = _version_of(params)
        if wanted is not None and wanted not in SUPPORTED:
            return _error(message_id, UNSUPPORTED_PROTOCOL_VERSION,
                          "unsupported protocol version",
                          {"supported": list(SUPPORTED), "requested": wanted})

        handler = getattr(self, "_do_" + method.replace("/", "_"), None)
        if handler is None:
            return _error(message_id, METHOD_NOT_FOUND,
                          "no such method: %s" % method)
        try:
            return _result(message_id, handler(params))
        except KeyError as error:
            # str() on a KeyError quotes the message. The model reads
            # this, so it should be a sentence and not a repr.
            return _error(message_id, INVALID_PARAMS,
                          error.args[0] if error.args else "bad params")
        except Exception as error:                      # noqa: BLE001
            # A fault here is the bridge's, not the model's. It goes back
            # as a protocol error so a client retry loop can tell it from
            # the farm saying no.
            return _error(message_id, INTERNAL_ERROR,
                          "%s: %s" % (type(error).__name__, error))

    # --------------------------------------------------------- the methods

    def _do_server_discover(self, params):
        """The 2026-07-28 way in: one call, no handshake."""
        return {
            "resultType": "complete",
            "supportedVersions": list(SUPPORTED),
            "capabilities": {"tools": {}},
            "instructions": self.instructions,
            "_meta": {SERVER_INFO_META: self.info},
        }

    def _do_initialize(self, params):
        """
        The way in for every client older than 2026-07-28.

        Answered with the newest version the client named that this
        server also knows, which is what the old negotiation asked for.
        No session is created: there is nothing to remember.
        """
        asked = params.get("protocolVersion")
        agreed = asked if asked in SUPPORTED else LATEST
        return {
            "protocolVersion": agreed,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": self.info,
            "instructions": self.instructions,
        }

    def _do_ping(self, params):
        return {}

    def _do_tools_list(self, params):
        return {"resultType": "complete", "tools": self.tools.listing()}

    def _do_tools_call(self, params):
        name = params.get("name")
        if not name:
            raise KeyError("tools/call needs a name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise KeyError("arguments must be an object")

        try:
            payload, failed = self.tools.call(name, arguments)
        except KeyError:
            raise KeyError("no such tool: %s" % name)
        except Exception as error:                          # noqa: BLE001
            # The farm refusing, or being unreachable, is something the
            # model should read and act on, so it comes back as a tool
            # result with isError rather than as a protocol error.
            return {
                "resultType": "complete",
                "content": [{"type": "text", "text": str(error)}],
                "isError": True,
            }

        return {
            "resultType": "complete",
            "content": self.tools.content(payload, failed),
            "structuredContent": payload,
            "isError": bool(failed),
        }


def _version_of(params):
    """The protocol version a request names, from either era."""
    meta = params.get("_meta")
    if isinstance(meta, dict) and meta.get(VERSION_META):
        return meta[VERSION_META]
    return None


def _result(message_id, payload):
    return {"jsonrpc": "2.0", "id": message_id, "result": payload}


def _error(message_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": message_id, "error": error}


def parse(raw):
    """Decode one JSON-RPC message, or return a parse error reply."""
    try:
        return (json.loads(raw), None)
    except ValueError as error:
        return (None, _error(None, PARSE_ERROR, "invalid JSON: %s" % error))
