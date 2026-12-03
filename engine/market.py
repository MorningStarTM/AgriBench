"""
Owns: market prices, buying and selling.

price = base * drift * pressure. Drift is a slow seeded daily wander kept
between 0.8 and 1.2. Pressure falls 0.5 percent per unit sold and recovers
30 percent of the gap each new day. The farmer is paid unit by unit at the
falling price. Also owns the 30 day price history and the feed price
multiplier from the season.
"""
