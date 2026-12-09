"""
Owns: the server package.

A small web server that owns the world, runs the real time loop, saves the
world to disk and serves the API to the agent and the admin.

It is built on the standard library's HTTP server rather than a web
framework, so the project needs nothing beyond pygame. Routing is a plain
function of method, path and body, so every call can be tested without a
socket.
"""

from server.app import FarmServer, Serving, serve   # noqa: F401
