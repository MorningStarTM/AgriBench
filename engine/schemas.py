"""
Owns: a machine readable description of every action the agent may take.

The agent interface is a dict with an "a" key and some arguments, which
is easy to write by hand and impossible to discover. An AI agent driving
this over MCP needs the opposite: the list of actions, the arguments each
one takes, and the actual names it may use for a crop, a pen or a
building. Guessing "chicken_coop" and reading the error is a round trip
the model should not have to spend.

So the list is generated, never written out by hand. The names and
arguments come from `engine.actions.HANDLERS` by inspection and the
descriptions come from the handlers' own docstrings, which means a new
action appears here the moment it is registered and can never drift out
of step with the code that runs it. Only the things inspection cannot
know are declared below: what an argument means and which values are
legal, and those are read from the live config and map rather than
copied, so adding a crop adds it to the schema.

`tests/test_schemas.py` fails if an action turns up with an argument
nobody has described, which is the one way this file can rot.
"""

import inspect

from engine import actions as action_handlers

# What each argument is, for the actions that take one. Keyed by argument
# name, then by action for the ones that mean different things in
# different places: "item" at the market is not "item" in the silo.
#
#   type    the JSON type
#   of      where the legal values come from, resolved against the world
#   text    what to tell the agent
ARGUMENTS = {
    "amount": {"type": "number", "text": "Amount in coins."},
    "animal": {"type": "string", "of": "animals",
               "text": "Which animal to buy."},
    "batches": {"type": "integer", "text": "How many batches to start."},
    "building": {
        "build": {"type": "string", "of": "buildable",
                  "text": "Which building to put up."},
        "collect_product": {"type": "string", "of": "processing",
                            "text": "Which processing building to empty."},
        "process": {"type": "string", "of": "processing",
                    "text": "Which processing building to load."},
        "store": {"type": "string", "of": "storage",
                  "text": "Which storage building to unload into."},
        "take": {"type": "string", "of": "storage",
                 "text": "Which storage building to take from."},
        "upgrade": {"type": "string", "of": "storage",
                    "text": "Which storage building to raise a tier."},
    },
    "count": {"type": "integer", "text": "How many animals."},
    "crop": {"type": "string", "of": "crops", "text": "Which crop to sow."},
    "item": {
        "buy": {"type": "string", "of": "buyable",
                "text": "What to buy at the market."},
        "load": {"type": "string", "of": "sellable",
                 "text": "What to put in the loading bay for the market."},
        "sell": {"type": "string", "of": "sellable",
                 "text": "What to send to market."},
        "store": {"type": "string", "of": "storable",
                  "text": "What to unload."},
        "take": {"type": "string", "of": "storable",
                 "text": "What to fetch."},
    },
    "loan_id": {"type": "string", "text": "Which loan, from the bank block "
                                          "of the observation."},
    "months": {"type": "integer", "text": "Term of the loan in months."},
    "pen": {"type": "string", "of": "pens", "text": "Which pen."},
    "plots": {"type": "array", "items": "integer", "of": "plots",
              "text": "Plot numbers, for example [1, 2, 3]."},
    "qty": {"type": "integer", "text": "How many units."},
    "recipe": {"type": "string", "of": "recipes", "text": "Which recipe."},
    "ticks": {"type": "integer", "text": "How many ticks to do nothing for."},
    "vehicle": {"type": "string", "of": "vehicles",
                "text": "Which vehicle to swap to."},
}

# Roughly what each action is for, so a model can pick one without
# reading all twenty seven. The handler docstring carries the detail.
GROUPS = {
    "plant": "crops", "harvest": "crops", "buy_plot": "crops",
    "load": "selling", "dispatch": "selling", "unload": "selling",
    "sell": "selling",
    "buy": "buying", "buy_vehicle": "buying", "buy_animal": "buying",
    "store": "storage", "take": "storage", "upgrade": "storage",
    "feed": "animals", "clean": "animals", "vaccinate": "animals",
    "collect": "animals", "start_batch": "animals", "sell_batch": "animals",
    "upgrade_trough": "animals",
    "process": "processing", "collect_product": "processing",
    "build": "building",
    "bank_apply": "bank", "bank_repay": "bank",
    "wait": "queue", "clear_queue": "queue",
}


def choices(world):
    """
    The legal values for every argument that has a fixed set.

    Read from the world, not copied, so a crop or a pen added to the
    config turns up here without anyone remembering to.
    """
    cfg = world.cfg
    return {
        "animals": sorted(cfg["animals"]),
        "buildable": sorted(set(world.processing.names())
                            | set(world.storage.buildings)
                            | set(world.pens.names())),
        "buyable": sorted(cfg["market"]["buy_price"]),
        "crops": sorted(cfg["crops"]),
        "pens": sorted(world.pens.names()),
        "plots": [plot.id for plot in world.plots],
        "processing": sorted(world.processing.names()),
        "recipes": sorted(cfg["processing"]["recipes"]),
        "sellable": sorted(cfg["market"]["sell_base_price"]),
        "storable": sorted(cfg["storage"]["item_building"]),
        "storage": sorted(world.storage.buildings),
        "vehicles": sorted(cfg["vehicles"]["kinds"]),
    }


def _described(name, action):
    """What one argument of one action is, or None if nobody has said."""
    entry = ARGUMENTS.get(name)
    if entry is None:
        return None
    if "type" in entry:
        return entry
    return entry.get(action)


def _summary(handler):
    """The first sentence of the docstring, which is the one line form."""
    doc = inspect.getdoc(handler) or ""
    first = doc.split("\n\n")[0].strip().replace("\n", " ")
    return " ".join(first.split())


def _detail(handler):
    """The whole docstring, for an agent that wants to know the rules."""
    return inspect.getdoc(handler) or ""


def action_schemas(world):
    """
    Every action, with its arguments and their legal values.

    Instant actions are marked: those happen where the farmer stands and
    return their result immediately, while everything else is queued and
    the farmer walks to it first. An agent that does not know the
    difference cannot tell a refusal from a delay.
    """
    legal = choices(world)
    out = []
    for name in sorted(action_handlers.HANDLERS):
        handler = action_handlers.HANDLERS[name]
        signature = inspect.signature(handler)

        args = []
        for arg, parameter in signature.parameters.items():
            if arg == "world":
                continue
            described = _described(arg, name)
            if described is None:
                # Louder than a silent omission: an argument the agent is
                # never told about is one it can never use.
                raise KeyError(
                    "engine/schemas.py does not describe %r of action %r. "
                    "Add it to ARGUMENTS." % (arg, name))
            field = {
                "name": arg,
                "type": described["type"],
                "required": parameter.default is inspect.Parameter.empty,
                "description": described["text"],
            }
            if described.get("items"):
                field["items"] = described["items"]
            if described.get("of"):
                field["choices"] = legal[described["of"]]
            if parameter.default is not inspect.Parameter.empty:
                field["default"] = parameter.default
            args.append(field)

        out.append({
            "action": name,
            "group": GROUPS.get(name, "other"),
            "instant": name in action_handlers.INSTANT,
            "summary": _summary(handler),
            "detail": _detail(handler),
            "arguments": args,
        })
    return out


def json_schema(action):
    """One action's arguments as a JSON Schema object, for MCP."""
    properties = {}
    required = []
    for field in action["arguments"]:
        prop = {"type": field["type"], "description": field["description"]}
        if field["type"] == "array":
            prop["items"] = {"type": field.get("items", "integer")}
            if field.get("choices"):
                prop["items"]["enum"] = field["choices"]
        elif field.get("choices"):
            prop["enum"] = field["choices"]
        properties[field["name"]] = prop
        if field["required"]:
            required.append(field["name"])

    schema = {"type": "object", "properties": properties,
              "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema
