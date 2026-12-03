"""
Owns: the 3 baseline scripted bots, for balancing only.

One never borrows, one always borrows the maximum, one borrows only when the
return beats the interest. Each is run over 20 seeds in headless mode to
check that no single strategy always wins and that bankruptcy is possible
but avoidable.

These are tuning tools. They are not the AI agent.
"""
