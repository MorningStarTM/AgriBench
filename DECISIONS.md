# Decisions

Where the build specification is unclear, the simpler option is chosen and
recorded here. Config values may change freely; rules in the spec need the
owner's approval before changing.

| # | Question | Choice | Why |
|---|----------|--------|-----|
| 1 | The spec allows `engine/config.py` or `config.json` | `config.py`, holding one plain dict | The spec also asks that every value carry a short comment explaining it. JSON has no comments. It is still one file and still pure data, so tuning the economy needs no code change. |
| 2 | Where the map layout lives | `data/map.json` | The spec says the layout is a data file, not code. Keeping it out of `engine/` makes that boundary obvious. |
| 3 | Sprite manifest keys | Flat, prefixed names (`wheat_ripe`, `item_wheat`, `farmer_down_walk`) | Crop and item groups share names like `wheat`. A prefix keeps lookup by a single name unambiguous. |
| 4 | Whether `year` is the calendar year or the run year, when the run starts mid-year | The run year | The spec says a run lasts a configurable number of years. Counting run years keeps every year 12 months long, so a 3 year run is always 36 months and the yearly reports are comparable. The calendar reading would make year 1 only 10 months long with the default March start. Month names still wrap at December as normal. |
| 5 | The spec gives prices with decimals (0.3 for a vaccine, 7.5 seconds per tick), so money is not whole coins | Every ledger entry is rounded to 2 decimal places | Keeps a long run from drifting away from the sum of its own ledger, which is what the money conserved test compares. Floats stay deterministic, so replays still match exactly. |
| 6 | Whether a storage building that is nearly full should take the part of an unload that fits | All or nothing: the whole unload is refused | The spec says unloading fails and the goods stay in the farmer's inventory, and test 6 says nothing is lost. All-or-nothing is the simpler reading and gives the agent one clear error rather than a partial result it has to measure. Harvesting is the exception: the crop is already cut, so whatever does not fit is left in the field and the message says so. |
| 7 | Exactly which day a stack spoils. The spec says a stack that reaches its shelf life is destroyed at the start of the next day | A stack is destroyed at the start of the first day its age in days has reached the shelf life | Milk with a 2 day life stored on day 1 is good on days 1 and 2 and gone at the start of day 3, which is what a 2 day shelf life means in plain speech. The cold room multiplies the life by 3, so the same milk dies at the start of day 7. Both are tested exactly. |
| 8 | Whether the season's crop yield multiplier applies when the crop is planted or when it is harvested | At harvest, using the month the crop is harvested in | The multiplier stands for flood and dry stress damaging the crop, and the harvest month is the one the agent can see and plan around when it chooses to cut. Pumpkin takes 6 days, exactly one month, so the two readings rarely differ in practice. |
| 9 | The spec lists feed in both the silo and the barn, but the storage rules say each item type has one correct building | Feed goes in the silo | It sits with the wheat and corn that can be used as feed, so one trip serves both. The owner can move it in the config without a code change. |
