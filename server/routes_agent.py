"""
Owns: the agent facing routes.

GET /observe, GET /observe_text (under 400 words), POST /act,
POST /act_all, POST /next_visit, GET /summary, GET /actions.

/actions is how a client discovers what it may do: every action, its
arguments and the legal values for each, generated from the handlers
themselves. The MCP bridge in mcp/ builds its whole tool list from it,
so it never has to be told about a new action.

A route returns (status, payload), or None when it does not recognise the
call, so the admin routes get their turn at it.
"""


def handle(farm, method, path, body, role):
    door = farm.door(role)

    if method == "GET" and path == "/observe":
        return (200, door.observe())

    if method == "GET" and path == "/observe_text":
        limit = farm.cfg["agent_api"]["observe_text_max_words"]
        return (200, {"text": farm.agent.observe_text(limit)})

    if method == "GET" and path == "/summary":
        return (200, door.summary())

    if method == "GET" and path == "/state":
        return (200, farm.state())

    if method == "GET" and path == "/actions":
        from engine.schemas import action_schemas, choices
        return (200, {"actions": action_schemas(farm.world),
                      "choices": choices(farm.world)})

    if method == "POST" and path == "/act":
        return (200, farm.agent.act(body))

    if method == "POST" and path == "/act_all":
        actions = body.get("actions") if isinstance(body, dict) else body
        if not isinstance(actions, list):
            return (400, {"ok": False,
                          "message": "act_all wants {\"actions\": [...]}"})
        return (200, {"results": farm.agent.act_all(actions)})

    if method == "POST" and path == "/next_visit":
        return (200, farm.agent.next_visit(body.get("hours", 0)))

    return None
