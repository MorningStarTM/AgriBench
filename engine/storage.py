"""
Owns: storage buildings, stacks and spoilage.

Silo, barn and cold room with capacity in items and upgrade tiers. Stock is
kept as stacks with an age; the oldest stack sells first. A stack is destroyed
at the start of the day it reaches its shelf life. The cold room triples
shelf life for the items it holds.
"""
