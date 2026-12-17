# Running AgriBench locally, in containers

Three containers from one image: the farm, and a bridge for each key.

```
Claude ──MCP──▶ 127.0.0.1:8900  agent bridge  ─┐
                                               ├─▶ farm :8731 ──▶ world
Claude ──MCP──▶ 127.0.0.1:8901  owner bridge  ─┘
```

**No `pip install` anywhere.** The engine, the server and the bridges are
standard library only, so the image is `python:3.11-slim` plus a copy of
the source. pygame is for the admin window and pillow for the sprite
tools, and nothing in a container reaches either.

## Start it

```bash
sh deploy/keys.sh          # writes .env with two fresh keys
docker compose up -d --build
docker compose ps
```

`deploy/keys.sh` refuses to overwrite an existing `.env`, because the
agent key ends up in your MCP client's config and silently regenerating
it would leave the client holding a key the farm no longer knows.

Watch it:

```bash
docker compose logs -f farm
curl 127.0.0.1:8900/health
curl 127.0.0.1:8901/health
```

## Two doors, on purpose

| | Port | Key | What it is |
|---|---|---|---|
| `mcp` | 8900 | agent | 27 actions and the reads. This plays the farm. |
| `mcp-owner` | 8901 | admin | What needs attention, how the run is going, the journals, and the one call that answers a loan request. This watches it. |

They are two containers rather than one with more tools, and that is not
tidiness. The agent's key cannot reach any owner route; the farm refuses
it with a 403. An agent that can call `farm_agent` can read its own
refusal rate and its own wasted share, which are the numbers it is being
judged on, and optimising a score you can see is a different task from
running a farm. An agent that can call `farm_decide` approves its own
borrowing, which is the whole reason there are two keys.

`tests/test_mcp_owner.py` checks that wall in both layers: the tool
lists, and the farm's own routing with the bridges out of the way.

## Connect Claude

Both bridges speak Streamable HTTP, so they go in as URL connectors.

**Claude Code:**

```bash
claude mcp add --transport http agribench http://127.0.0.1:8900/mcp
claude mcp add --transport http agribench-owner http://127.0.0.1:8901/mcp
```

**Claude Desktop** — Settings → Connectors → Add custom connector, with
those same two URLs. Add both and name them clearly: one plays, one
watches, and from inside a conversation they look alike apart from their
tools.

Neither URL needs a token. The bridge holds the farm's key and does not
check who is calling, which is exactly why compose publishes it to
`127.0.0.1` and not `0.0.0.0`: anything that can reach it is playing your
farm. Do not put either port on a network.

## Talk to the owner's side

That bridge exists so you do not have to sit and watch the window. Ask
in plain words:

| You ask | It calls |
|---|---|
| "What needs doing on the farm?" | `farm_attention` |
| "How is the run going?" | `farm_progress` |
| "Where did the money go?" | `farm_books` |
| "What is about to spoil?" | `farm_stock` |
| "How is the agent playing?" | `farm_agent` |
| "Is there a loan waiting?" | `farm_loans`, then `farm_decide` |
| "Pause it, I want to think" | `farm_clock` |

`farm_attention` answers in sentences rather than JSON, worst first, and
prices what ignoring each thing costs:

```
Day 14: 1 urgent, 2 soon, 2 note(s).
About 100.00 coins turn on the urgent ones.

URGENT
  - the hen coop feeder has 0.0 days of feed for 4 hen  (100.00)

SOON
  - 3 plot(s) ready to harvest
  - the hen coop is 0% clean, which raises the death risk
```

The thresholds behind those words are at the top of
[engine/watch.py](engine/watch.py), in one place, because "the hen coop
runs dry tomorrow" is a claim about what matters and somebody chose the
number that makes it one.

## The admin window still runs on your machine

It needs pygame, which is why it is not in the image. The farm's port is
published so it can reach it:

```powershell
python run.py admin http://127.0.0.1:8731
```

It will ask for the admin key, which is in `.env`.

## runs/ is the farm

The world is rebuilt by replaying the log, so the `agribench-runs`
volume is the run. Losing it loses the farm even though the save file
itself is tiny.

```bash
# back it up
docker run --rm -v agribench-runs:/runs -v "$PWD":/out alpine \
    tar czf /out/agribench-runs.tar.gz -C /runs .

# read the three journals without stopping anything
docker compose exec farm python run.py report 7
```

## Starting over

```bash
docker compose down              # keeps the volume, so the run survives
docker compose down -v           # deletes the volume: the run is gone
```

A restart loses no game time. Stopping saves the world and pauses it;
starting replays the log and carries on from the same tick, because an
outage must never punish an agent for being away.

## After a code change

```bash
docker compose up -d --build
```

The keys are in `.env`, not in the image, so they survive a rebuild and
your MCP client keeps working.

## What is not in the image

`assets/` is excluded: 13 MB of sprites the server never opens, because
drawing happens in the window on your own machine. `tests/` is excluded
too, and is not in the repository either — it is gitignored — so
`run.py bots` will not work in a container. `run.py report`,
`run.py headless` and `run.py replay` all do.

## Closing it between visits

You are meant to close it. The farm counts the time it was shut and runs
those ticks the next time it starts, so an agent visiting ten times a day
does not need the laptop on in between.

```bash
docker compose stop        # 8:00am, the run is saved
docker compose start       # 1:00pm, five hours are owed
```

Five hours at 7.5 seconds a tick is 2,400 ticks, ten game days. They run
before the first request is served, so the first thing you see already
includes them:

```
While the sim was closed -- about 5.0 real hour(s) -- 10.0 game day(s)
went by with nobody deciding.
Day 11: 2 urgent, 1 soon, 2 note(s).
```

Nobody was deciding during those ten days, so this is not free: crops go
overripe, feeders run dry, animals can die. That is the point of counting
it. Two knobs in the config:

- `server.catch_up_on_resume` -- `False` restores the old behaviour, where
  a closed sim is frozen and the gap never happened.
- `server.max_catch_up_ticks` -- the ceiling on one catch-up, 9600 ticks
  (40 game days). What it refuses is reported, not hidden.

`docker compose down` and `up` behave the same way; the state lives in the
`agribench-runs` volume, so only `down -v` starts over.
