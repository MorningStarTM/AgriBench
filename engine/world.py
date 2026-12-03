"""
Owns: the top level World object and the per-world random generator.

Holds the clock, farmer, plots, pens, buildings, storage, market, bank and
ledger. advance(ticks) steps the whole sim forward.

self.rng = random.Random(seed) is the only source of randomness in the
engine. Numbers must be drawn in a fixed order so replays match.
"""
