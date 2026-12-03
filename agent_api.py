"""
Owns: the only door the AI agent uses.

observe() and act(), plus observe_text(), next_visit() and summary().

The same functions work two ways: over the network against the server, and
in process against a World object, so tests and the baseline bots run
without a network. Nothing in the engine knows or cares whether a human
script or an AI model is on the other side.

This file contains no AI, model or LLM code. The agent loop is the owner's.
"""
