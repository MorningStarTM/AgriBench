"""
Owns: the admin window entry point and the 60 fps draw loop.

Connects to the server with the admin key, polls the admin observation, and
lays out the screen: map in the centre, top bar, inspector panel on the
right, task strip at the bottom. Redraws at 60 fps no matter how fast the
sim runs.
"""
