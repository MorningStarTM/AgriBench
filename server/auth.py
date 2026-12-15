"""
Owns: the two API keys.

The agent key and the admin key are different. The agent key cannot call
any admin route, so the AI can never approve its own loan.

The check happens before a call reaches the world, so a wrong key never
gets as far as reading state, let alone changing it.

The config ships with the strings "agent-key" and "admin-key", which are
fine on a laptop and are not keys at all on a machine anyone else can
reach. resolve() is what the server entry point calls to turn them into
real ones: the environment wins, anything configured by hand is left
alone, and otherwise a pair is generated once and kept.

Generated keys are kept rather than made fresh each start, because a
24/7 farm restarts -- after a reboot, after a crash, after a deploy --
and a new agent key every time would mean a bridge that was working
yesterday is locked out today for no reason the agent can see.
"""

import json
import os

AGENT = "agent"
ADMIN = "admin"
KEY_HEADER = "X-Key"

# What the config ships with. Finding these still in place is how
# resolve() knows nobody has chosen a key yet.
SHIPPED = {"agent_key": "agent-key", "admin_key": "admin-key"}

ENV = {"agent_key": "AGRIBENCH_AGENT_KEY", "admin_key": "AGRIBENCH_ADMIN_KEY"}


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


# ---------------------------------------------------------------- resolving

def resolve(cfg, path=None, env=None):
    """
    Put real keys in the config, in place. Returns what was done, per key.

    Three sources, in this order:

      environment   AGRIBENCH_AGENT_KEY, AGRIBENCH_ADMIN_KEY. A systemd
                    unit reading an EnvironmentFile root owns is the way
                    to run this on a server, and it wins over everything.
      the config    anything other than the shipped string is taken as a
                    deliberate choice and left exactly as it is.
      generated     a random pair, written to a key file beside the save
                    file and reused on every later start.

    The answer says where each key came from, so the caller can print it
    once and never print the keys themselves again.
    """
    terms = cfg["server"]
    environ = os.environ if env is None else env
    path = key_path(cfg) if path is None else path
    stored = _read(path)
    source = {}
    made = {}

    for name in ("agent_key", "admin_key"):
        from_env = environ.get(ENV[name])
        if from_env:
            terms[name] = from_env
            source[name] = "environment"
        elif terms[name] != SHIPPED[name]:
            source[name] = "config"
        elif stored.get(name):
            terms[name] = stored[name]
            source[name] = "key file"
        else:
            terms[name] = made[name] = _new_key(name)
            source[name] = "generated"

    if made:
        stored.update(made)
        _write(path, stored)
    return source


def key_path(cfg):
    """Where generated keys are kept: beside the save file."""
    folder = os.path.dirname(os.path.abspath(cfg["server"]["state_file"]))
    return os.path.join(folder, "keys.json")


def _new_key(name):
    import secrets

    return "%s-%s" % (name.split("_")[0], secrets.token_urlsafe(24))


def _read(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path) as handle:
            found = json.load(handle)
    except (ValueError, OSError):
        return {}
    return found if isinstance(found, dict) else {}


def _write(path, keys):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w") as handle:
        json.dump(keys, handle, indent=1, sort_keys=True)
    # Owner only, where the platform has such a thing. Windows ignores
    # this, which is why the file lives in runs/ and runs/ is gitignored.
    try:
        os.chmod(path, 0o600)
    except OSError:                                     # pragma: no cover
        pass
