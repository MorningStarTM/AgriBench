"""
Owns: the two API keys.

The agent key and the admin key are different. The agent key cannot call
any admin route, so the AI can never approve its own loan.

The check happens before a call reaches the world, so a wrong key never
gets as far as reading state, let alone changing it.
"""

AGENT = "agent"
ADMIN = "admin"
KEY_HEADER = "X-Key"


def who(cfg, key):
    """Which door this key opens, or None if it opens nothing."""
    keys = cfg["server"]
    if key and key == keys["admin_key"]:
        return ADMIN
    if key and key == keys["agent_key"]:
        return AGENT
    return None


def may(role, path):
    """
    Whether this role may call this path.

    Returns (allowed, message). Admin routes are named by their prefix, so
    a route added later is locked by default rather than open by default.
    """
    if role is None:
        return (False, "unknown key")
    if path.startswith("/admin") and role != ADMIN:
        return (False, "that call is for the owner only")
    if path == "/reset" and role != ADMIN:
        return (False, "only the owner may reset")
    if path in ("/act", "/act_all") and role != AGENT:
        return (False, "acting is the agent's job")
    return (True, "")
