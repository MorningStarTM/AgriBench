"""
Owns: the admin facing routes.

GET /observe with hidden detail, GET /admin/loans,
POST /admin/loans/{id}/decide, POST /admin/clock, POST /advance
(virtual clock only), POST /reset, GET /admin/journals.

/admin/journals is the three journals' live view of this world: the
agent's activity, the books and the inventory, in the shape the journal
files hold. It is behind the admin key because it is the evaluation,
and an agent that can read how it is being scored is being scored on
something else.

Every one of these is behind the admin key. The check happens in auth.py
before the call gets here, so nothing in this file has to remember it.
"""


def handle(farm, method, path, body, role):
    if method == "POST" and path == "/advance":
        return (200, farm.advance(body.get("ticks", 0)))

    if method == "GET" and path == "/admin/loans":
        return (200, {"requests": farm.admin.loans()})

    if method == "POST" and path.startswith("/admin/loans/"):
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[3] == "decide":
            try:
                request_id = int(parts[2])
            except ValueError:
                return (400, {"ok": False, "message": "the request id is a number"})
            return (200, farm.admin.decide(
                request_id,
                bool(body.get("approve")),
                body.get("amount"),
                body.get("months"),
                body.get("reason", ""),
            ))

    if method == "POST" and path == "/admin/clock":
        return (200, farm.set_clock(body.get("paused"),
                                    body.get("seconds_per_tick"),
                                    body.get("mode")))

    if method == "GET" and path == "/admin/journals":
        from engine import journals
        world = farm.world
        return (200, {
            "activity": journals.activity(world),
            "accounts": journals.accounts(world),
            "inventory": journals.inventory(world),
            "files": world.journals.paths if world.journals else {},
        })

    if method == "POST" and path == "/admin/save":
        return (200, farm.save())

    if method == "POST" and path == "/reset":
        return (200, farm.reset(body.get("seed"), body.get("log_path")))

    return None
