"""
Owns: drawing the tile map, crops, pens, buildings and the farmer.

Tiles are 16 by 16 drawn at 3 times scale, both config values. Crops show
their growth stage. Pens draw one sprite per animal up to 20, then a count
badge. Objects needing attention get a red badge. The farmer's walk is
animated between ticks; the state itself stays tile based.
"""
