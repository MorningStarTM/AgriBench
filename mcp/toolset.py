"""
Owns: the tool list, built from whatever the farm says it can do.

Every action the engine registers becomes one MCP tool with a real JSON
schema: enums for crops, pens, buildings and items, so the model picks
from a list instead of guessing a name and reading the error. The list
is fetched from the farm's /actions at startup and never written out
here, which means a new action in the engine is a new tool with no edit
to this file, and a tool can never describe an action the running server
does not have.

On top of the actions there are the reads. Those are not actions, they
are how an agent finds out where it is: the full observation, a short
written one for a model with a small budget, the price list, the
business summary, and the one call that says when it will be back.

Tool results come back as text, and as structuredContent for clients
that can use it. A refusal from the farm is a tool error, not a protocol
error: "you cannot afford that" is something the model should read and
act on, not a transport failure.
"""

import json

PREFIX = "farm_"

# The reads. Not actions: an agent calls these to see, not to do.
READS = [
    {
        "name": "observe",
        "title": "Observe the farm",
        "description":
            "The full state of the farm as JSON: time, money, the farmer, "
            "every plot, storage, pens, processing, the bank, market prices, "
            "the vehicle's trip, and what each good's shelf life is. Call "
            "this first and after anything surprising.",
    },
    {
        "name": "observe_brief",
        "title": "Observe in a few words",
        "description":
            "The same state written out in under 400 words. Cheaper than "
            "the full observation and enough to decide most turns.",
    },
    {
        "name": "summary",
        "title": "Business summary",
        "description":
            "How the business is doing: net worth, cash, debt and the "
            "recent daily record. What to read when judging a strategy "
            "rather than planning the next action.",
    },
    {
        "name": "prices",
        "title": "Market prices",
        "description":
            "What the market pays for each good right now and what it "
            "charges for supplies. Prices drift and fall as you sell, so "
            "these are the prices of this moment, not a fixed list.",
    },
    {
        "name": "clock",
        "title": "The clock and the pace",
        "description":
            "The tick, the date, and how much real time a game day takes. "
            "Read this before deciding how long to be away: the farm keeps "
            "running while nobody is connected.",
    },
    {
        "name": "actions",
        "title": "What can be done",
        "description":
            "Every action with its arguments and legal values, grouped. "
            "The tools already carry this, so call it only to re-read the "
            "detailed rules for one action.",
    },
    {
        "name": "next_visit",
        "title": "Say when you will be back",
        "description":
            "Tell the farm how many game hours until the agent returns. "
            "It does not pause anything: the farmer keeps working the "
            "queue and animals keep eating. It is recorded, and it is how "
            "a run is judged on planning rather than on reflexes.",
        "schema": {
            "type": "object",
            "properties": {
                "hours": {"type": "number",
                          "description": "Game hours until the next visit."},
            },
            "required": ["hours"],
            "additionalProperties": False,
        },
    },
]

# A batch door, because a visit is usually a plan and not one move.
ACT_ALL = {
    "name": "do",
    "title": "Do several things",
    "description":
        "Queue a list of actions in order, stopping at the first one "
        "refused. Each item is an object like {\"a\": \"plant\", \"crop\": "
        "\"wheat\", \"plots\": [1,2]}. Use this for a whole visit's plan in "
        "one call; use the single action tools when the next choice "
        "depends on how the last one went.",
    "schema": {
        "type": "object",
        "properties": {
            "actions": {
                "type": "array",
                "description": "Actions in the order they should happen.",
                "items": {"type": "object"},
            },
        },
        "required": ["actions"],
        "additionalProperties": False,
    },
}

NO_ARGUMENTS = {"type": "object", "additionalProperties": False}


def _json_schema(action):
    """One action's arguments as JSON Schema. Mirrors engine/schemas.py."""
    properties = {}
    required = []
    for field in action.get("arguments", []):
        prop = {"type": field["type"],
                "description": field.get("description", "")}
        if field["type"] == "array":
            prop["items"] = {"type": field.get("items", "integer")}
            if field.get("choices"):
                prop["items"]["enum"] = field["choices"]
        elif field.get("choices"):
            prop["enum"] = field["choices"]
        properties[field["name"]] = prop
        if field.get("required"):
            required.append(field["name"])

    schema = {"type": "object", "properties": properties,
              "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


def _describe(action):
    """
    What to tell the model about one action.

    The handler's whole docstring, plus the one fact inspection cannot
    give it: whether this happens now or is queued for the farmer to
    walk to. An agent that does not know the difference reads a delay as
    a failure and does it again.
    """
    detail = (action.get("detail") or action.get("summary") or "").strip()
    if action.get("instant"):
        note = "Happens immediately, wherever the farmer is standing."
    else:
        note = ("Queued: the farmer walks there first, so this returns "
                "that it was queued, not that it is done. Watch the "
                "farmer's queue in the observation.")
    return "%s\n\n%s" % (detail, note) if detail else note


class Tools(object):
    """The tool list for one farm, and how to run one."""

    def __init__(self, farm, actions=None):
        self.farm = farm
        self._actions = actions
        self._by_name = None

    # ------------------------------------------------------------- the list

    def actions(self):
        """
        The farm's action list, fetched once and kept.

        Fetched rather than imported, so the tools describe the server
        that is actually running and not the copy of the engine that
        happens to sit next to this file.
        """
        if self._actions is None:
            self._actions = self.farm.actions().get("actions", [])
        return self._actions

    def listing(self):
        """Every tool, in a fixed order so two calls agree."""
        tools = []
        for read in READS:
            tools.append({
                "name": PREFIX + read["name"],
                "title": read["title"],
                "description": read["description"],
                "inputSchema": read.get("schema", NO_ARGUMENTS),
            })
        tools.append({
            "name": PREFIX + ACT_ALL["name"],
            "title": ACT_ALL["title"],
            "description": ACT_ALL["description"],
            "inputSchema": ACT_ALL["schema"],
        })
        for action in sorted(self.actions(), key=lambda a: a["action"]):
            tools.append({
                "name": PREFIX + action["action"],
                "title": action.get("summary", action["action"]),
                "description": _describe(action),
                "inputSchema": _json_schema(action),
            })
        return tools

    def names(self):
        if self._by_name is None:
            self._by_name = dict((t["name"], t) for t in self.listing())
        return self._by_name

    # ------------------------------------------------------------- the call

    def call(self, name, arguments):
        """
        Run one tool. Returns (payload, is_error).

        An unknown tool is the caller's mistake and is raised; everything
        else, including the farm refusing, comes back as a result the
        model can read and respond to.
        """
        if not name.startswith(PREFIX):
            raise KeyError(name)
        short = name[len(PREFIX):]
        arguments = arguments or {}

        reader = getattr(self, "_read_" + short, None)
        if reader is not None:
            return reader(arguments)

        if short == ACT_ALL["name"]:
            answer = self.farm.act_all(arguments.get("actions") or [])
            results = answer.get("results", [])
            failed = [r for r in results if not r.get("ok")]
            return (answer, bool(failed))

        if short not in set(a["action"] for a in self.actions()):
            raise KeyError(name)

        action = dict(arguments)
        action["a"] = short
        result = self.farm.act(action)
        return (result, not result.get("ok", False))

    def content(self, payload, failed=False):
        """This tool result as MCP content blocks."""
        return as_content(payload, failed)

    # --------------------------------------------------------------- reads

    def _read_observe(self, _):
        return (self.farm.observe(), False)

    def _read_observe_brief(self, _):
        return ({"text": self.farm.observe_text()}, False)

    def _read_summary(self, _):
        return (self.farm.summary(), False)

    def _read_prices(self, _):
        return (self.farm.observe().get("market", {}), False)

    def _read_clock(self, _):
        observation = self.farm.observe()
        clock = dict(observation.get("time", {}))
        clock["server"] = self.farm.state()
        return (clock, False)

    def _read_actions(self, _):
        return ({"actions": self.actions()}, False)

    def _read_next_visit(self, arguments):
        answer = self.farm.next_visit(arguments.get("hours", 0))
        return (answer, not answer.get("ok", True))


def as_content(payload, failed=False):
    """
    A tool result as MCP content.

    Text as well as structuredContent, because a client that cannot read
    structured output should still get the whole answer rather than an
    empty bubble.

    A refusal leads with its sentence. The farm's refusals are written
    to be read -- "Cannot afford 6 wheat seed: 12.00 needed, 4.50 in
    hand" -- and burying that under a pretty printed object makes the
    model work to find the one line that tells it what to do next.
    """
    if isinstance(payload, dict) and set(payload) == {"text"}:
        return [{"type": "text", "text": payload["text"]}]

    body = json.dumps(payload, indent=2, sort_keys=True, default=str)
    if failed and isinstance(payload, dict) and payload.get("message"):
        lead = payload["message"]
        return [{"type": "text", "text": lead + "\n\n" + body}]
    return [{"type": "text", "text": body}]
