# Decisions

Where the build specification is unclear, the simpler option is chosen and
recorded here. Config values may change freely; rules in the spec need the
owner's approval before changing.

| # | Question | Choice | Why |
|---|----------|--------|-----|
| 1 | The spec allows `engine/config.py` or `config.json` | `config.py`, holding one plain dict | The spec also asks that every value carry a short comment explaining it. JSON has no comments. It is still one file and still pure data, so tuning the economy needs no code change. |
| 2 | Where the map layout lives | `data/map.json` | The spec says the layout is a data file, not code. Keeping it out of `engine/` makes that boundary obvious. |
| 3 | Sprite manifest keys | Flat, prefixed names (`wheat_ripe`, `item_wheat`, `farmer_down_walk`) | Crop and item groups share names like `wheat`. A prefix keeps lookup by a single name unambiguous. |
