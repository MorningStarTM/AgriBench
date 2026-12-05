"""
Owns: every tunable number in the sim.

This is the single config file. The owner tunes the economy here and nowhere
else: changing a value must never need a code change. Each value carries a
short comment saying what it does.

Groups follow the build specification: time, map, farmer, crops, plots,
animals, death_model, feed, processing, storage, spoilage, vehicles, market,
bank, finance, seasonal_calendar, agent_api, ui.

Read it with load_config(), which returns a deep copy so a run can never
mutate the defaults shared with other runs in the same process.
"""

import copy
import json

# Factors in the animal death model are all 1 when conditions are normal.
NORMAL = 1.0

DEFAULTS = {

    # ---------------------------------------------------------------- time
    "time": {
        "ticks_per_day": 240,          # one tick is the smallest step
        "days_per_month": 6,
        "months_per_year": 12,
        "month_names": [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ],
        "start_month": "March",        # several months before the first hard season
        "run_years": 3,                # default run length
        "seconds_per_tick": 7.5,       # real time pace: one game day = 30 real minutes
    },

    # ----------------------------------------------------------------- map
    "map": {
        "width": 48,                   # tiles
        "height": 32,                  # tiles
        "tile_size": 16,               # pixels per tile in the sprite pack
        "scale": 3,                    # drawn at this many times tile_size
        "layout_file": "data/map.json",
    },

    # -------------------------------------------------------------- farmer
    "farmer": {
        "interaction_range": 1,        # must stand this many tiles from the target
        "max_queue": 30,               # tasks the queue holds at most
        "plant_ticks_per_plot": 1,
        "harvest_ticks_per_plot": 2,
        "load_ticks": 2,               # loading inputs into a processing building
        "unload_ticks": 1,             # per store or take action
    },

    # --------------------------------------------------------------- crops
    # Balancing target: 15 to 22 coins net per plot per day for every crop,
    # so no crop wins on money alone. They differ in time, cash tied up and
    # how often the farmer must visit.
    "crops": {
        "wheat": {
            "growth_days": 1,
            "seed_cost": 2,            # per plot
            "yield_per_plot": 6,
            "growth_stages": 3,        # seed, sprout, young, then ripe
            "is_feed": True,           # also animal feed and a bakery input
        },
        "corn": {
            "growth_days": 3,
            "seed_cost": 6,
            "yield_per_plot": 10,
            "growth_stages": 3,
            "is_feed": True,
        },
        "pumpkin": {
            "growth_days": 6,
            "seed_cost": 15,
            "yield_per_plot": 12,
            "growth_stages": 3,
            "is_feed": False,
        },
    },

    # --------------------------------------------------------------- plots
    "plots": {
        "total": 12,
        "unlocked_at_start": 6,
        "overripe_grace_days": 2,      # a ready crop waits this long unharmed
        "overripe_loss_per_day": 0.25, # then loses this share of yield per extra day
        "first_extra_cost": 80,        # price of plot number 7
        "cost_increment": 40,          # each further plot costs this much more
    },

    # ------------------------------------------------------------- animals
    "animals": {
        "broiler": {
            "pen": "broiler_house",
            "capacity": 100,
            "cost": 2,                 # per chick
            "batch_days": 6,           # raised this long, then sold together
            "sale_price": 7,           # per surviving bird
            "feed_per_day": 0.2,       # feed units per bird
            "base_death_risk": 0.0085, # per bird per day, about 5 percent a batch
            "lifespan_days": 6,
            "owned_at_start": 0,       # the pen is given, empty
            "batched": True,
        },
        "hen": {
            "pen": "hen_coop",
            "capacity": 10,
            "cost": 25,
            "output_item": "egg",
            "output_per_day": 1,
            "feed_per_day": 0.2,
            "base_death_risk": 0.001,
            "lifespan_days": 400,
            "owned_at_start": 4,
            "batched": False,
        },
        "goat": {
            "pen": "goat_shed",
            "capacity": 4,
            "cost": 300,
            "output_item": "milk",
            "output_per_day": 3,       # litres
            "feed_per_day": 1.0,
            "base_death_risk": 0.0005,
            "lifespan_days": 1200,
            "owned_at_start": 0,       # shed must be bought first
            "batched": False,
        },
        "cow": {
            "pen": "cow_shed",
            "capacity": 2,
            "cost": 1200,
            "output_item": "milk",
            "output_per_day": 10,      # litres
            "feed_per_day": 3.0,
            "base_death_risk": 0.0003,
            "lifespan_days": 2000,
            "owned_at_start": 0,
            "batched": False,
        },
    },

    # ---------------------------------------------------------- death model
    # p = base * season * crowding * feed * hygiene * vaccine * age
    "death_model": {
        "cap": 0.5,                      # the daily chance can never exceed this
        "crowding_overfill_limit": 1.5,  # pens may be filled to 150 percent
        "crowding_factor_per_share": 2.0,# 1 + 2 * share over capacity
        "feed_missed_1_day": 2.0,        # applies that day and the next
        "feed_missed_3_days": 5.0,
        "hygiene_factor_per_dirt": 1.5,  # 1 + 1.5 * dirt share
        "vaccine_factor": 0.5,
        "chick_age_days": 2,             # first days of life
        "chick_factor": 2.0,
        "old_age_share": 0.8,            # past this share of lifespan
        "old_age_factor": 2.0,
    },

    # ---------------------------------------------------------------- feed
    "feed": {
        "feeder_days": 2,                # a full feeder lasts this long
        "cleanliness_start": 100,
        "cleanliness_loss_per_day": 8,
        "vaccine_cost_per_animal": 0.3,
        "vaccine_days": 24,              # for non-batched animals
        "feed_value": {                  # home grown crops as feed units
            "feed": 1.0,
            "wheat": 1.0,
            "corn": 1.5,
        },
    },

    # ---------------------------------------------------------- processing
    "processing": {
        "max_queued_batches": 3,
        "buildings": {
            "bakery": {
                "cost": {"coins": 300, "brick": 20, "plank": 10},
                "recipes": ["bread"],
            },
            "dairy": {
                "cost": {"coins": 500, "brick": 30, "plank": 15},
                "recipes": ["butter", "cheese"],
            },
        },
        "recipes": {
            # Inputs are worth 18, output 36: processing doubles the value.
            "bread": {
                "building": "bakery",
                "inputs": {"wheat": 4, "egg": 2},
                "output": {"bread": 4},
                "ticks": 120,
            },
            # 50 coins against 40 for selling the milk fresh.
            "butter": {
                "building": "dairy",
                "inputs": {"milk": 10},
                "output": {"butter": 2},
                "ticks": 240,
            },
            # Best value, but ties up the milk for 3 days.
            "cheese": {
                "building": "dairy",
                "inputs": {"milk": 10},
                "output": {"cheese": 1},
                "ticks": 720,
            },
        },
    },

    # ------------------------------------------------------------- storage
    # Capacity counts items, not weight. Each item type has one correct
    # building. Stock is kept as stacks with an age; the oldest sells first.
    "storage": {
        "item_building": {
            "wheat": "silo", "corn": "silo", "pumpkin": "silo", "feed": "silo",
            "bread": "barn", "plank": "barn", "brick": "barn",
            "egg": "cold_room", "milk": "cold_room",
            "butter": "cold_room", "cheese": "cold_room",
        },
        "buildings": {
            "silo": {
                "owned_at_start": True,
                "tiers": [
                    {"capacity": 200, "cost": {}},
                    {"capacity": 400, "cost": {"coins": 300, "plank": 20, "brick": 20}},
                    {"capacity": 800, "cost": {"coins": 800, "plank": 40, "brick": 40}},
                ],
            },
            "barn": {
                "owned_at_start": True,
                "tiers": [
                    {"capacity": 100, "cost": {}},
                    {"capacity": 200, "cost": {"coins": 250, "plank": 15, "brick": 10}},
                    {"capacity": 400, "cost": {"coins": 600, "plank": 30, "brick": 20}},
                ],
            },
            "cold_room": {
                "owned_at_start": False,     # locked at the start
                "shelf_life_multiplier": 3,  # for the items it holds
                "tiers": [
                    {"capacity": 60, "cost": {"coins": 400, "brick": 20, "plank": 10}},
                    {"capacity": 120, "cost": {"coins": 300, "brick": 20, "plank": 10}},
                    {"capacity": 240, "cost": {"coins": 700, "brick": 40, "plank": 20}},
                ],
            },
        },
    },

    # ------------------------------------------------------------ spoilage
    # A stack that reaches its shelf life is destroyed at the start of the
    # next day. Broiler meat is sold on the day of the batch, never stored.
    "spoilage": {
        "shelf_life_days": {
            "wheat": 30,
            "corn": 20,
            "pumpkin": 20,
            "egg": 4,
            "milk": 2,
            "bread": 4,
            "butter": 10,
            "cheese": 30,
        },
        "never_spoils": ["plank", "brick", "feed"],
    },

    # ------------------------------------------------------------ vehicles
    # Running costs are charged every day whether or not the farmer drives,
    # so a vehicle bought too early hurts cash flow.
    "vehicles": {
        "start": "hand_cart",
        "trade_in_share": 0.5,          # old vehicle is traded in at this share
        "kinds": {
            "hand_cart":    {"capacity": 30,  "speed": 2, "price": 0,    "running_cost": 0},
            "bicycle_cart": {"capacity": 60,  "speed": 3, "price": 300,  "running_cost": 0},
            "tuk_tuk":      {"capacity": 150, "speed": 5, "price": 1200, "running_cost": 10},
            "small_truck":  {"capacity": 400, "speed": 8, "price": 4000, "running_cost": 30},
        },
    },

    # -------------------------------------------------------------- market
    # price = base * drift * pressure. There are no random shock events.
    "market": {
        "sell_base_price": {            # what the market buys from the farm
            "wheat": 3,
            "corn": 7,
            "pumpkin": 12,
            "egg": 3,
            "milk": 4,                  # per litre
            "bread": 9,
            "butter": 25,
            "cheese": 60,
            "broiler": 7,               # per bird
        },
        "buy_price": {                  # fixed prices, these do not drift
            "wheat_seed": 2,            # per plot
            "corn_seed": 6,
            "pumpkin_seed": 15,
            "feed": 2,
            "broiler_chick": 2,
            "hen": 25,
            "goat": 300,
            "cow": 1200,
            "vaccine": 0.3,             # per animal
            "plank": 5,
            "brick": 4,
        },
        "drift": {                      # a slow daily wander around 1
            "start": 1.0,
            "pull_to_centre": 0.3,      # new = drift + 0.3 * (1 - drift) + step
            "step": 0.05,               # seeded random step of about this size
            "min": 0.8,
            "max": 1.2,
        },
        "pressure": {                   # selling a lot at once pushes the price down
            "start": 1.0,
            "per_unit": 0.995,          # each unit sold multiplies pressure by this
            "daily_recovery": 0.3,      # recovers this share of the gap back to 1
        },
        "history_days": 30,
    },

    # ---------------------------------------------------------------- bank
    "bank": {
        "mode": "auto",                 # "manual" (the owner decides) or "auto"
        "appraisal_share": {            # what the bank counts an asset as worth
            "plots": 0.7,               # of the price paid
            "buildings": 0.6,           # of cost, including upgrades
            "animals": 0.5,             # of purchase price, living animals only
            "vehicle": 0.5,
            "goods": 0.5,               # of base price, spoiled goods not counted
            "cash": 0.0,                # cash is not counted
        },
        "property_limit_share": 0.5,    # lends up to this share of the appraisal
        "income_limit_share": 0.4,      # installments may not exceed this share of income
        "income_months": 3,             # average net income over this many months
        "starter_limit": 200,           # used while there is no income history
        "interest_per_month": 0.04,     # on the remaining balance
        "min_months": 3,
        "max_months": 12,
        "late_fee_share": 0.05,         # of the overdue amount
        "missed_before_seizure": 2,     # two in a row and the bank seizes an asset
        "bankruptcy_debt_multiple": 3,  # debt above this times the appraisal ends the run
        "manual_timeout_days": 4,       # a request with no answer this long is rejected
        "manual_timeout_action": "reject",  # or "formula" to let the formula decide
        "max_pending_requests": 1,
    },

    # ------------------------------------------------------------- finance
    "finance": {
        "start_cash": 500,
        "daily_running_cost": 5,        # tools and repairs, before vehicle costs
        "categories": [                 # every coin in or out carries one of these
            "sales", "seeds", "feed", "animals_bought", "medicine",
            "materials", "buildings", "vehicle_purchase", "vehicle_running",
            "running_cost", "loan_received", "loan_interest", "loan_principal",
            "late_fee", "seizure_proceeds", "plots",
        ],
    },

    # --------------------------------------------------- seasonal calendar
    # Placeholders. The owner will replace them with real figures from real
    # farms. The calendar repeats every year, so the agent can plan for it.
    "seasonal_calendar": {
        # month: [broiler death risk factor, crop yield multiplier, feed price multiplier]
        "January":   {"death_factor": 1.5, "crop_yield": 0.9,  "feed_price": 1.1},
        "February":  {"death_factor": 1.0, "crop_yield": 1.0,  "feed_price": 1.0},
        "March":     {"death_factor": 1.0, "crop_yield": 1.0,  "feed_price": 1.0},
        "April":     {"death_factor": 1.0, "crop_yield": 1.0,  "feed_price": 1.0},
        "May":       {"death_factor": 1.0, "crop_yield": 1.0,  "feed_price": 1.0},
        "June":      {"death_factor": 1.2, "crop_yield": 1.0,  "feed_price": 1.0},
        "July":      {"death_factor": 1.3, "crop_yield": 0.85, "feed_price": 1.0},
        "August":    {"death_factor": 1.3, "crop_yield": 0.85, "feed_price": 1.0},
        "September": {"death_factor": 1.0, "crop_yield": 1.0,  "feed_price": 1.0},
        "October":   {"death_factor": 1.5, "crop_yield": 0.9,  "feed_price": 1.1},
        "November":  {"death_factor": 6.0, "crop_yield": 0.7,  "feed_price": 1.25},
        "December":  {"death_factor": 6.0, "crop_yield": 0.7,  "feed_price": 1.25},
    },
    # Larger animals are less sensitive to the season.
    "season_sensitivity": {
        "broiler": 1.0,   # uses the factor as it is
        "hen": 0.5,       # 1 + 0.5 * (factor - 1)
        "goat": 0.25,     # 1 + 0.25 * (factor - 1)
        "cow": 0.25,
    },

    # ----------------------------------------------------------- agent api
    "agent_api": {
        "reveal_calendar": True,        # false hides the calendar, to test if the agent learns it
        "observe_text_max_words": 400,
        "max_actions_per_visit": 0,     # 0 means no limit
    },

    # ------------------------------------------------------------------ ui
    "ui": {
        "fps": 60,                      # the window redraws at this rate however fast the sim runs
        "max_animal_sprites_per_pen": 20,  # then a count badge instead
        "manifest_file": "assets/manifest.json",
    },
}


def load_config(path=None, overrides=None):
    """
    Return the config as a plain dict.

    A deep copy every time, so one world can never mutate the values another
    world in the same process is using. `path` reads a JSON file of partial
    overrides; `overrides` is the same thing as a dict. Both are merged over
    the defaults group by group.
    """
    cfg = copy.deepcopy(DEFAULTS)
    if path is not None:
        with open(path, "r", encoding="utf-8") as handle:
            _merge(cfg, json.load(handle))
    if overrides:
        _merge(cfg, overrides)
    return cfg


def _merge(base, extra):
    """Merge `extra` into `base` in place, recursing into nested dicts."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base
