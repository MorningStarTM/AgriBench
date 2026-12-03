"""
Owns: the real time loop and the virtual clock.

In real time mode it converts elapsed seconds into a tick count using
seconds_per_tick (default 7.5) and calls world.advance(n). In virtual clock
mode time moves only when a caller asks. The engine cannot tell the
difference and must give the same results either way.
"""
