"""
Owns: the JSON lines log, one file per run.

Every line is one record and one JSON object, so a run can be read a line
at a time without loading the whole file, and a crashed run still leaves a
readable log of everything up to the crash.

Record kinds, as the specification lists them:

  decision   the agent acted: the tick, what it saw, what it sent, what
             came back, and its own note if it gave one
  day        the daily record: cash, debt, net worth, stock, animals,
             deaths and spoilage
  month      the full monthly report
  visit      an agent visit: when it started and ended, how many actions,
             and when it says it will be back
  loan       a loan request with the formula's answer, the owner's
             decision and the reason
  summary    the final record, written once when the run ends

Every action and loan decision carries the game tick it took effect on, so
a replay reproduces the run exactly even though the real arrival times
were different.

This file is written for the replay, which is why it holds what it holds.
The three journals a person reads -- the agent's activity, the books and
the inventory -- are in journals.py, one file each, derived from the same
run and never a second authority on it.
"""

import json
import os

RUNS = "runs"

DECISION = "decision"
DAY = "day"
MONTH = "month"
VISIT = "visit"
LOAN = "loan"
SUMMARY = "summary"
HEADER = "header"


class RunLog(object):
    """One run's log file, or nothing at all when logging is off."""

    def __init__(self, path=None, seed=0, cfg=None, enabled=True):
        self.enabled = enabled
        self.path = path
        self.lines = 0
        self._handle = None
        if not enabled:
            return
        if self.path is None:
            self.path = default_path(seed)
        folder = os.path.dirname(os.path.abspath(self.path))
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        self._handle = open(self.path, "w")
        self.write(HEADER, {"seed": seed, "config": cfg} if cfg else {"seed": seed})

    # ------------------------------------------------------------ writing

    def write(self, kind, record):
        """Append one record. Does nothing when logging is off."""
        if not self.enabled or self._handle is None:
            return
        line = dict(record)
        line["kind"] = kind
        # sort_keys so two runs of the same seed give byte identical files.
        self._handle.write(json.dumps(line, sort_keys=True, default=_plain) + "\n")
        self._handle.flush()
        self.lines += 1

    def decision(self, tick, observation, action, result, note=None):
        self.write(DECISION, {
            "tick": tick,
            "observation": observation,
            "action": action,
            "result": result,
            "note": note,
        })

    def day(self, record):
        self.write(DAY, record)

    def month(self, record):
        self.write(MONTH, record)

    def visit(self, started_tick, ended_tick, actions, next_visit_hours=None):
        self.write(VISIT, {
            "started_tick": started_tick,
            "ended_tick": ended_tick,
            "actions": actions,
            "next_visit_hours": next_visit_hours,
        })

    def loan(self, tick, request, formula_amount, decision, reason, by="formula"):
        self.write(LOAN, {
            "tick": tick,
            "request": request,
            "formula_amount": formula_amount,
            "decision": decision,
            "reason": reason,
            "decided_by": by,
        })

    def summary(self, record):
        self.write(SUMMARY, record)

    def close(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def __repr__(self):
        return "<RunLog %s %d line(s)>" % (self.path, self.lines)


def default_path(seed):
    return os.path.join(RUNS, "run_%s.jsonl" % seed)


def read(path):
    """Every record in a log file, in order. Blank lines are skipped."""
    out = []
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def records(path, kind):
    """Just the records of one kind."""
    return [r for r in read(path) if r.get("kind") == kind]


def _plain(value):
    """Anything json cannot take becomes its plain text, never a crash."""
    return str(value)
