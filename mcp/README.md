# AgriBench over MCP

Everything an agent can do to the farm, as MCP tools. **35 tools**: all 27
engine actions, seven ways of looking, and one batch door.

The bridge holds no world. The sim runs on its own server, which owns the
clock and the save file, and this is a client of it:

```
AI agent  ──MCP──▶  mcp/bridge.py  ──HTTP + agent key──▶  run.py server  ──▶  world
          stdio                      127.0.0.1:8731
          or HTTP
```

That split is the only one that works for how this is deployed. The farm runs
all the time — one game day is thirty real minutes — and agents connect, play
and go away again. A bridge with a world of its own would fork the farm the
first time it restarted, and two agents would each get a private universe.

## Running it

Start the farm first. It prints both keys:

```
python run.py server 7
```

```
AgriBench server on http://127.0.0.1:8731, seed 7, real clock
agent key 'agent-...', admin key 'admin-...'
```

Then the bridge, with the **agent** key:

```
python mcp/bridge.py --stdio --key agent-...                 # a local client
python mcp/bridge.py --http --port 8900 --key agent-...      # behind nginx
```

Every option also reads from the environment, so a unit file needs no
command line:

| flag | variable | default |
|---|---|---|
| `--farm URL` | `AGRIBENCH_URL` | `http://127.0.0.1:8731` |
| `--key KEY` | `AGRIBENCH_AGENT_KEY` | *required* |
| `--host` | `MCP_HOST` | `127.0.0.1` |
| `--port` | `MCP_PORT` | `8900` |
| `--path` | `MCP_PATH` | `/mcp` |

The bridge fetches its tool list at startup, so a wrong URL or a wrong key
fails there with a plain message instead of inside an agent's first move.

## For a desktop client

```json
{
  "mcpServers": {
    "agribench": {
      "command": "python",
      "args": ["/opt/agribench/mcp/bridge.py", "--stdio"],
      "env": {
        "AGRIBENCH_URL": "http://127.0.0.1:8731",
        "AGRIBENCH_AGENT_KEY": "agent-..."
      }
    }
  }
}
```

## Hosting it

[`deploy/`](../deploy/) holds the two systemd units, a bootstrap script
that installs them, and an nginx config for the day you publish this.
Both processes bind to localhost; nginx, if you use it, holds the public
port, the TLS and the token. [DEPLOY.md](../DEPLOY.md) is the whole
sequence, and the default route needs no nginx at all.

**Only the bridge is published, and the bridge is the door.** It holds the
agent key and does not check who is calling, so anything that reaches it is
playing your farm. Put the token check in nginx — it is not decoration.
Never expose the farm's own port: reaching it directly needs no bridge.

## The tools

All named `farm_*`.

| | |
|---|---|
| **Looking** | `observe`, `observe_brief`, `summary`, `prices`, `clock`, `actions` |
| **Crops** | `plant`, `harvest`, `buy_plot` |
| **Selling** | `load`, `dispatch`, `unload`, `sell` |
| **Buying** | `buy`, `buy_vehicle`, `buy_animal` |
| **Storage** | `store`, `take`, `upgrade` |
| **Animals** | `feed`, `clean`, `vaccinate`, `collect`, `start_batch`, `sell_batch`, `upgrade_trough` |
| **Processing** | `process`, `collect_product` |
| **Building** | `build` |
| **Bank** | `bank_apply`, `bank_repay` |
| **Queue** | `wait`, `clear_queue`, `do`, `next_visit` |

### The list is generated, never written out

Tools are built from the farm's `GET /actions`, which
[`engine/schemas.py`](../engine/schemas.py) generates by inspecting the
handler table and reading the live config. So:

- a new action in the engine is a new tool, with no edit here;
- a tool can never describe an action the running server does not have;
- enums are real — `crop` offers `corn, pumpkin, wheat`, `pen` offers the
  actual pen names — so the model picks from a list instead of guessing
  `chicken_coop` and spending a round trip on the error;
- adding a crop to the config adds it to the schema.

`tests/test_mcp.py` walks the engine's action table and fails if any action
has no tool. A missing tool is not an error the agent can report — it is a
move it does not know exists.

## Two things that surprise people

**Most actions are queued, not instant.** The farmer walks to the job, so
`farm_plant` returns *queued*, not *done*. Only `clear_queue` happens on the
spot. Each tool's description says which it is; watch the farmer's queue in
the observation to see the work land.

**A refusal is a tool error, not a protocol error.** "There is no plot 99" is
something the model must read and fix, so it comes back as a result with
`isError: true` and the sentence first. Protocol errors are reserved for the
client's mistakes — an unknown tool, a malformed request.

## Protocol

Both eras, because real clients are spread across them:

| | |
|---|---|
| `2026-07-28` | `server/discover`, no handshake, version in `params._meta` |
| `2025-11-25`, `2025-06-18`, `2025-03-26` | `initialize` + `notifications/initialized` |

Streamable HTTP: one POST per message to `/mcp`, a JSON reply. `202` for a
notification, `404` for an unknown method, `400` for a bad request or an
unsupported version, `403` for a cross-site `Origin`. No sessions, no
standing GET stream — every reply is scoped to its own POST. `GET /health`
for an uptime check.

There is **no SDK dependency**. The official one needs Python 3.10 and this
project runs on 3.8, and MCP is JSON-RPC with a fixed set of method names,
which the standard library already does. The same reasoning that kept
FastAPI out of `server/` keeps the SDK out of here: standard library only.
