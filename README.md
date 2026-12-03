# AgriBench

A 2D top-down farm business simulation, built as a test environment for AI
agents. A farmer walks around a farm, grows crops, raises animals, processes
and sells goods, and borrows from a bank. The sim scores how well the
business is run.

This project delivers the world, the rules, the agent interface and the admin
tools. The AI agent itself — its loop, prompts, model calls and memory — is
written separately and is not part of this repository.

Full specification: [docs/Farm Business Sim Build Specification.pdf](docs/Farm%20Business%20Sim%20Build%20Specification.pdf)

## Layout

| Path | What it holds |
|------|---------------|
| [engine/](engine/) | All rules and state. Never imports pygame, never reads the wall clock. |
| [engine/config.py](engine/config.py) | Every tunable number: prices, times, rates, capacities. |
| [ui/](ui/) | The pygame admin window: map, panels, click inspector, loan inbox. |
| [server/](server/) | The web server that owns the world, runs the real time loop and saves it. |
| [data/map.json](data/map.json) | The map layout as data, so zones move without editing logic. |
| [assets/](assets/) | The sprite pack, plus [manifest.json](assets/manifest.json) mapping names to files. |
| [agent_api.py](agent_api.py) | `observe()` and `act()`: the only door the AI agent uses. |
| [examples/](examples/) | A tiny example agent client to copy. |
| [tests/](tests/) | Economy, determinism and bank tests, plus the baseline balancing bots. |
| [runs/](runs/) | JSON lines logs, one file per run. |
| [run.py](run.py) | Entry point: server, admin, watch, headless, replay. |

## Running

Python 3.11 or newer.

```
pip install -r requirements.txt

python run.py server                   # real time server
python run.py admin                    # admin window, connects to the server
python run.py watch 7                  # both in one process, seed 7
python run.py headless 7 3             # virtual clock, no window, seed 7, 3 years
python run.py replay runs/run_7.jsonl  # replay a saved run
```

## Rules that hold everywhere

1. `engine/` never imports pygame. Drawing only reads state.
2. Same seed gives the same game. One seeded generator per world, drawn in a
   fixed order. Never the global `random` module, never the wall clock.
3. Every number lives in the one config file. Tuning the economy must never
   need a code change.
4. The admin window is a viewer. It changes state only through admin calls,
   and only for loan decisions and clock settings.
5. A missing sprite falls back to a labelled coloured box, so the game always
   runs.
6. No AI or LLM code anywhere in this repository.

Choices made where the spec was unclear are recorded in [DECISIONS.md](DECISIONS.md).
