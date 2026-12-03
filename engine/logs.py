"""
Owns: the JSON lines run log and replay.

One file per run in runs/. Records: a decision record per agent action, a
daily record, a month record and a final summary. Also logs agent visits and
loan requests with the formula answer beside the owner's decision.

Every action and loan decision is stamped with the game tick it took effect,
so a replay reproduces the run exactly.
"""
