"""
Owns: pens, animal groups, care tasks and the death model.

Feeding, cleaning, vaccinating, collecting eggs and milk, broiler batches,
and the daily death roll:
  p = base * season * crowding * feed * hygiene * vaccine * age, capped at 0.5.

Draws from the world's generator in a fixed pen order.
"""
