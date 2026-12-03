"""
Owns: every tunable number in the sim.

The single config file. Groups follow the spec: time, map, farmer, crops,
animals, death model, feed, processing recipes, storage and spoilage,
vehicles, market and prices, bank, finance, seasonal calendar, agent API, UI.
Each value carries a short comment. Changing a value must never need a
code change anywhere else.

Also owns: load_config(path=None) and overriding values for a run.
"""

# Milestone 1: fill in the groups below from the spec tables.
DEFAULTS = {
    "time": {},
    "map": {},
    "farmer": {},
    "crops": {},
    "animals": {},
    "death_model": {},
    "feed": {},
    "processing": {},
    "storage": {},
    "spoilage": {},
    "vehicles": {},
    "market": {},
    "bank": {},
    "finance": {},
    "seasonal_calendar": {},
    "agent_api": {},
    "ui": {},
}


def load_config(path=None, overrides=None):
    """Return the config dict, optionally merged with a file and overrides."""
    raise NotImplementedError("milestone 1")
