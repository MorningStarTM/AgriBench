"""
Owns: the owner's tool list. A different job from the agent's.

The agent's tools in toolset.py are for playing: 27 ways to change the
farm and a handful of reads to decide which. These are for watching one
being played. There is no `plant` here and no `sell`, because the owner
is not the farmer.

Two tools do all the work and the rest are detail:

  farm_attention   what needs doing, worst first, with what ignoring it
                   costs. This is the one that replaces opening the
                   window and looking at it.
  farm_progress    how the run is going: net worth, the shape of it by
                   month, what the farm owns, and what it has lost
                   without spending anything.

One tool changes something: `farm_decide`, which answers a loan request.
That is the owner's job by definition -- the whole reason there are two
keys is that an agent must not approve its own borrowing -- so it is
here and nowhere else.

Why a separate bridge rather than more tools on the agent's:

The agent key cannot reach any of these routes; the server refuses them.
That is deliberate and it is the benchmark's integrity, not a precaution.
An agent that can read `farm_agent` knows its own refusal rate and its
own wasted share, which are exactly the numbers it is being judged on,
and optimising a score you can see is a different task from running a
farm. Putting both key's tools in one process would make that separation
a convention rather than a fact.

So: two processes, two keys, two entries in your MCP client. One of them
plays. One of them watches.
"""

from farm import FarmError
from toolset import as_content

PREFIX = "farm_"

TOOLS = [
    {
        "name": "attention",
        "title": "What needs attention",
        "description":
            "What needs doing on the farm right now, worst first, with "
            "what ignoring each thing costs in coins where that can be "
            "worked out. Covers goods about to spoil, feeders running "
            "dry, dirty pens, crops going overripe, the loading bay "
            "backing up, storage filling, overdue money and loan "
            "requests waiting for you. Read this first when asked how "
            "the farm is doing: it answers in sentences.",
        "reads": "attention",
    },
    {
        "name": "progress",
        "title": "How the run is going",
        "description":
            "The score and its shape: net worth now against what the "
            "farm started with, net worth month by month, the best and "
            "worst months, what the farm owns, how the farmer's time "
            "splits between working, walking and standing still, and "
            "whether the line is rising, flat or falling. Use for "
            "\"how is it going\" rather than \"what should I do\".",
        "reads": "progress",
    },
    {
        "name": "report",
        "title": "The three journals",
        "description":
            "The whole run read back from its journal files: how the "
            "agent played, where the money went, and what the farm held. "
            "Includes a plain-text rendering. This is the record of the "
            "entire run, not just the part still in memory, so it is the "
            "one to use when judging a finished or long-running game.",
        "reads": "report",
    },
    {
        "name": "books",
        "title": "The money",
        "description":
            "Revenue, spend by category, what was sold, and losses. "
            "Losses are the half the ledger cannot see: goods that "
            "rotted and animals that died cost real value and moved no "
            "coin, so an agent that produces more than it can sell looks "
            "profitable right up to the day it is not.",
        "reads": "accounts",
    },
    {
        "name": "stock",
        "title": "What the farm holds",
        "description":
            "Every good and where it is standing -- storage, the "
            "farmer's cart, the loading bay, the vehicle, the pens, the "
            "processing buildings -- with how many days each lot has "
            "before it spoils. Also animals pen by pen, what is in the "
            "ground, the buildings and the vehicle.",
        "reads": "inventory",
    },
    {
        "name": "agent",
        "title": "How the agent is playing",
        "description":
            "The evaluation: actions sent, how many were refused at the "
            "door, how many were accepted and then failed when the "
            "farmer got to the job, which actions it gets wrong, how "
            "long between visits, and how the farmer's day was spent. "
            "An agent that queues work it cannot do shows up as a "
            "refusal rate; one that plans badly shows up as idle ticks.",
        "reads": "activity",
    },
    {
        "name": "history",
        "title": "Day and month records",
        "description":
            "The last sixty daily records and every monthly report: "
            "cash, debt, net worth, stock, animals, deaths and spoilage "
            "for each. Use when you need the numbers behind a trend "
            "rather than the trend.",
        "reads": "history",
    },
    {
        "name": "look",
        "title": "The owner's view of the farm",
        "description":
            "The full observation with the detail the agent never sees: "
            "the market's price drift and selling pressure, and the "
            "actual death risk behind each pen. Use to check whether the "
            "agent is being unlucky or careless.",
        "reads": "observe",
    },
    {
        "name": "loans",
        "title": "Loan requests",
        "description":
            "Every loan request with what was asked for, what the bank's "
            "own formula would allow, and whether it is still waiting "
            "for a decision.",
        "reads": "loans",
    },
    {
        "name": "decide",
        "title": "Answer a loan request",
        "description":
            "Approve or reject a loan request, optionally for a "
            "different amount or term than was asked. The formula's own "
            "answer is logged beside your decision so the two can be "
            "compared later. This is the owner's call and the one thing "
            "here that changes the farm.",
        "schema": {
            "type": "object",
            "properties": {
                "request_id": {"type": "integer",
                               "description": "Which request, from farm_loans."},
                "approve": {"type": "boolean",
                            "description": "True to grant it, false to refuse."},
                "amount": {"type": "number",
                           "description": "Grant this instead of what was "
                                          "asked. Omit to grant the ask."},
                "months": {"type": "integer",
                           "description": "Term in months. Omit to keep theirs."},
                "reason": {"type": "string",
                           "description": "Why. Logged with the decision."},
            },
            "required": ["request_id", "approve"],
            "additionalProperties": False,
        },
    },
    {
        "name": "clock",
        "title": "The clock",
        "description":
            "Read the pace, or change it: pause the farm, resume it, or "
            "set how many real seconds a tick takes. Pausing is how you "
            "stop the world while you think; the default pace is one "
            "game day every thirty real minutes.",
        "schema": {
            "type": "object",
            "properties": {
                "paused": {"type": "boolean",
                           "description": "Pause or resume. Omit to leave it."},
                "seconds_per_tick": {
                    "type": "number",
                    "description": "Real seconds a tick. 7.5 is the default, "
                                   "which is 30 real minutes a game day."},
                "mode": {"type": "string", "enum": ["real", "virtual"],
                         "description": "real follows the wall clock; virtual "
                                        "only moves when told to."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "save",
        "title": "Save the run",
        "description":
            "Write the save file now. The farm saves itself every game "
            "day and on a clean stop, so this is for before you do "
            "something risky to the machine.",
    },
]

NO_ARGUMENTS = {"type": "object", "additionalProperties": False}


class OwnerTools(object):
    """The owner's tools for one farm. Same shape as toolset.Tools."""

    def __init__(self, farm):
        self.farm = farm
        self._by_name = None

    # ------------------------------------------------------------- the list

    def listing(self):
        """Every tool, in a fixed order so two calls agree."""
        return [{
            "name": PREFIX + tool["name"],
            "title": tool["title"],
            "description": tool["description"],
            "inputSchema": tool.get("schema", NO_ARGUMENTS),
        } for tool in TOOLS]

    def names(self):
        if self._by_name is None:
            self._by_name = dict((t["name"], t) for t in self.listing())
        return self._by_name

    # ------------------------------------------------------------- the call

    def call(self, name, arguments):
        """Run one tool. Returns (payload, is_error)."""
        if not name.startswith(PREFIX):
            raise KeyError(name)
        short = name[len(PREFIX):]
        arguments = arguments or {}
        handler = getattr(self, "_do_" + short, None)
        if handler is None:
            raise KeyError(name)
        return handler(arguments)

    def content(self, payload, failed=False):
        return as_content(payload, failed)

    # ------------------------------------------------------------- the reads

    def _do_attention(self, _):
        view = self.farm.attention()
        # The sentences first and the items after, because the question
        # this answers is a spoken one.
        #
        # The gap goes on the front of it. Asking what needs doing is the
        # first thing anyone does after opening the sim, and if ten game
        # days went by while the laptop was shut, that is the reason half
        # the list is there. A failure to read it is not worth losing the
        # attention list over, so it is caught rather than raised.
        try:
            gap = (self.farm.away() or {}).get("caught_up")
        except FarmError as error:
            gap = {"unavailable": str(error)}
        if gap and gap.get("ticks"):
            view = dict(view)
            view["while_you_were_away"] = _away_line(gap)
            view["text"] = view["while_you_were_away"] + "\n" + view.get("text", "")
        return (view, False)

    def _do_progress(self, _):
        return (self.farm.progress(), False)

    def _do_report(self, _):
        return (self.farm.report(), False)

    def _do_books(self, _):
        return (self.farm.journals().get("accounts", {}), False)

    def _do_stock(self, _):
        return (self.farm.journals().get("inventory", {}), False)

    def _do_agent(self, _):
        live = self.farm.journals().get("activity", {})
        # The live view knows the counters; the journal file knows the
        # history. The owner asking how the agent is playing wants both,
        # and the file is the half that holds the failures that scrolled
        # off the observation.
        try:
            recorded = self.farm.report().get("activity", {})
        except FarmError as error:
            # A run with journals switched off has no files to read, and
            # that is not a failure of this tool: the live half is still
            # the answer to most of the question.
            recorded = {"unavailable": str(error)}
        return ({"now": live, "whole_run": recorded}, False)

    def _do_history(self, _):
        return (self.farm.history(), False)

    def _do_look(self, _):
        return (self.farm.observe(), False)

    def _do_loans(self, _):
        return (self.farm.loans(), False)

    # ------------------------------------------------------------ the writes

    def _do_decide(self, arguments):
        answer = self.farm.decide(
            arguments["request_id"],
            arguments.get("approve", False),
            arguments.get("amount"),
            arguments.get("months"),
            arguments.get("reason", ""),
        )
        return (answer, not answer.get("ok", False))

    def _do_clock(self, arguments):
        if not arguments:
            return (self.farm.state(), False)
        return (self.farm.set_clock(arguments.get("paused"),
                                    arguments.get("seconds_per_tick"),
                                    arguments.get("mode")), False)

    def _do_save(self, _):
        return (self.farm.save(), False)


def _away_line(gap):
    """One sentence for the time the sim was shut."""
    hours = gap["away_seconds"] / 3600.0
    days = gap["ticks"] / 240.0
    line = ("While the sim was closed -- about %.1f real hour(s) -- %.1f game "
            "day(s) went by with nobody deciding." % (hours, days))
    if gap.get("dropped"):
        line += (" %d tick(s) beyond the catch-up ceiling were not run."
                 % gap["dropped"])
    return line
