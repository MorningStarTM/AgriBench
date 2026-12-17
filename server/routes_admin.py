"""
Owns: the admin facing routes.

GET /observe with hidden detail, GET /admin/loans,
POST /admin/loans/{id}/decide, POST /admin/clock, POST /advance
(virtual clock only), POST /reset, and five read-only views for the
owner: /admin/journals, /admin/report, /admin/attention,
/admin/progress, /admin/history.

Those five are what the owner's MCP bridge is built on, which is why
they are here rather than beside the agent's routes. They hold the
evaluation -- how the agent played, what it refused, what it lost -- and
an agent that can read how it is being scored is being scored on
something else.

/admin/report reads the journal files from disk rather than the live
world, because that is the record of the whole run and the world only
holds the part of it still in memory. The server does that reading: the
bridge is an HTTP client with no filesystem of its own, and in a
container it is not even on the same one.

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

    if method == "GET" and path == "/admin/away":
        return (200, farm.away())

    if method == "GET" and path == "/admin/attention":
        from engine import watch
        view = watch.attention(farm.world)
        # Both shapes. A model reads the sentences; anything building a
        # panel reads the items. Rendering it here rather than in the
        # bridge keeps the one opinionated judgement in one place.
        view["text"] = watch.text(view)
        return (200, view)

    if method == "GET" and path == "/admin/progress":
        from engine import watch
        return (200, watch.progress(farm.world))

    if method == "GET" and path == "/admin/report":
        from engine import journals
        report = journals.reports(log_path=farm.log_path)
        report["text"] = journals.text(report)
        return (200, report)

    if method == "GET" and path == "/admin/history":
        world = farm.world
        # The tail, not the whole run: three game years is a thousand day
        # records, which is a megabyte of JSON nobody asked for.
        return (200, {
            "days": world.day_records[-60:],
            "months": world.month_records,
            "day_records_total": len(world.day_records),
        })

    if method == "POST" and path == "/admin/save":
        return (200, farm.save())

    if method == "POST" and path == "/reset":
        return (200, farm.reset(body.get("seed"), body.get("log_path")))

    return None
