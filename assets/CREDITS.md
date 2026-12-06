# Asset credits and licences

Every art pack in `assets/`, who made it, where it came from, and what the
licence lets this project do with it.

**Read this before publishing the repository.** Not every pack here may be
redistributed, and `assets/` is **not** gitignored yet, so right now a push
would publish all of it. See [Redistribution](#redistribution) below.

Last checked: 5 December 2026.

---

## Packs in use

### VectoRaith — Farming Sim Asset Pack

- **Folder:** `vectoraith_tileset_farming_sim_essentials/`
- **Author:** VectoRaith ([@VectoRaith](https://twitter.com/VectoRaith))
- **Source:** https://vectoraith.itch.io/farming-sim-asset-pack
- **Price:** free (name your own price)
- **Licence:** custom. May be used in free and commercial projects and
  modified freely. May **not** be redistributed, resold or sub-licensed, as
  files or as derivatives; may not be used for NFTs or for AI training.
- **Attribution:** not required.

The backbone of the sim's art: terrain for four seasons, tilled soil wet and
dry, the farmer (walking and plowing), hen, chick, goat, cow, barn, silo,
coop, farmhouse, shopfront and civic building, feeders and troughs, and
wheat, corn and pumpkin at four growth stages each.

### Yapi — 100 Assorted Items

- **Folder:** `100 assorted items - yapilol.itch.io/`
- **Author:** Yapi
- **Source:** https://yapilol.itch.io/100-assorted-items-16x16-pixel
- **Price:** free
- **Licence:** [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/)
  (public domain). No restrictions.
- **Attribution:** not required.

Item icons at 16x16: milk, butter, egg, wheat, corn, flour, dough, wood
(used as the plank), rock and clay (used as the brick).

### DualR — 16x16 Fantasy Pixel Art Vehicles

- **File:** `fullsheet.png`
- **Author:** DualR (submitted to OpenGameArt by bart)
- **Source:** https://opengameart.org/node/5480
- **Price:** free
- **Licence:** CC-BY 3.0 / CC-BY-SA 3.0 / GPL 3.0 / GPL 2.0 — pick one.
  This project uses it under **CC-BY 3.0**.
- **Attribution:** **required.** See [Attribution lines](#attribution-lines).

Carts and covered wagons in four directions, plus a wheeled wagon used as
the small truck.

### Jofra — Mini Farm Asset Pack

- **Folder:** `Mini Farm Asset Pack - 16x16 Pixel Art/`
- **Author:** Jofra
- **Source:** https://jofra.itch.io/mini-farm
- **Price:** free
- **Licence:** CC0 (public domain) per the pack page, with one condition the
  author adds: the assets may not be resold or redistributed **as individual
  files**.
- **Attribution:** not required.

Extra houses and a barn, used for the building zones VectoRaith does not
cover.

### Kai Eckert — Pizza Ingredients

- **Folder:** `big/pizza-ingredients/`
- **Author:** Kai Eckert, 2021
- **Source:** https://kaiec.itch.io/pizza-ingredients
- **Licence:** [CC-BY 4.0](http://creativecommons.org/licenses/by/4.0/)
  (bundled as `big/pizza-ingredients/LICENSE`)
- **Attribution:** **required** if used.

**Not currently used.** These are 128x128 vector-style images and do not
match the 16x16 pixel art everywhere else. Kept only as reference.

---

## Packs present but unused

### MinZinn — TopDown Vehicles v1.17 (deleted)

- **Was:** `TopDown Vehicles v1.17/`, 26,776 files, 325 MB
- **Author:** MinZinn ([@MinZiin_](https://twitter.com/MinZiin_))
- **Source:** https://minzinn.itch.io/pixelvehicles
- **Licence:** CC-BY 4.0 (stated in the pack's own `readme.txt`)

**Deleted, never used.** The sprites were roughly 85x40 pixels of drawn
content against a 16 pixel tile, so a car would have spanned five tiles and
dwarfed the barn, and the shading was smooth rather than flat pixel art.
When the market moved off the map the vehicle stopped appearing on the map
at all, so even the orientation was wrong: the dispatch bar needs a side-on
silhouette and this pack is top-down. The four vehicles are drawn from
scratch instead by `tools/make_vehicles.py`. Re-downloadable from the link
above if it is ever wanted.

---

## Origin not yet confirmed

These were downloaded before credits were being tracked and carry no licence
file. **Confirm each before the project is published**, and move it up into
the list above once settled. Until then, treat them as all rights reserved.

| Folder | What it is | Clues to the source |
|--------|-----------|---------------------|
| `sprites/` | Farmer, chicken, cow, pig, sheep, farm elements, terrain tiles, trees, house, interior | Sheets are watermarked PREMIUM over the locked cells and files are named `free_*.png`, so this is the free sample tier of a commercial pack |
| `big/99_vegetables_and_herbs/` | 100 vegetable icons at 16x16, with PSD sources | Squash and pumpkin icons are used from here |
| `big/veg/` | 20 vegetable icons, numbered `001 - Artichoke` onward | Unused |
| `big/Demo/` | 30 bakery items: oven, shelves, counter, flour sack, loaves, pastries, signs | Folder named `Demo`, so likely a demo tier |
| `big/FantasyCoins/` | 30 coin designs at 32x32, plus turn and tilt animations | Zip contained a `__MACOSX` folder, so it came from a Mac-made archive |

---

## Attribution lines

Paste these wherever the project credits its art — a README, an about screen,
or the admin window's corner panel.

```
Vehicle sprites by DualR, from OpenGameArt
https://opengameart.org/node/5480 — CC-BY 3.0
```

If the MinZinn vehicles are ever used:

```
Vehicle sprites by MinZinn — https://minzinn.itch.io/pixelvehicles — CC-BY 4.0
```

If the Kai Eckert ingredients are ever used:

```
Ingredient art by Kai Eckert — https://kaiec.itch.io/pizza-ingredients — CC-BY 4.0
```

---

## Redistribution

`assets/` is **not** currently gitignored. It needs to be before this
repository is pushed anywhere public, for as long as the VectoRaith pack is
in it.

- **VectoRaith** forbids redistributing the files or derivatives. Committing
  them to a public repository is redistribution.
- **Jofra** forbids redistributing the assets as individual files.
- **CC0 packs** (Yapi, and Jofra's pack as a whole) may be published freely.
- **CC-BY packs** (DualR, MinZinn, Kai Eckert) may be published as long as
  the attribution above travels with them.

If the art ever needs to ship inside the repository, replace the VectoRaith
pack with CC0 art first, or buy a licence that permits it.

## Sprites this project drew itself

Anything generated here, rather than downloaded, is listed below so it is
never mistaken for third-party art.

Every file in `assets/generated/` was made by this project, by one of
three scripts. Re-run the script to reproduce the file exactly; all three
are deterministic and none of them needs a network.

| File | Size | Script | How it was made |
|---|---|---|---|
| `generated/cheese.png` | 16x16 | `tools/generate_sprites.py` | Drawn from scratch (pixel map + palette in the script). |
| `generated/warning.png` | 16x16 | `tools/generate_sprites.py` | Drawn from scratch (pixel map + palette in the script). |
| `generated/soil_tilled.png` | 80x48 | `tools/make_soil.py` | Drawn from scratch: furrowed earth, as a nine piece edge block plus four inner corners. |
| `generated/vehicle_hand_cart.png` | 24x14 | `tools/make_vehicles.py` | Drawn from scratch: side-on barrow for the dispatch bar. |
| `generated/vehicle_bicycle_cart.png` | 24x14 | `tools/make_vehicles.py` | Drawn from scratch: side-on bicycle and trailer. |
| `generated/vehicle_tuk_tuk.png` | 24x14 | `tools/make_vehicles.py` | Drawn from scratch: side-on three-wheeler. |
| `generated/vehicle_small_truck.png` | 24x14 | `tools/make_vehicles.py` | Drawn from scratch: side-on flatbed truck. |
| `generated/wheat_overripe.png` | 16x32 | `tools/generate_sprites.py` | Derived from the VectoRaith ripe wheat frame. |
| `generated/corn_overripe.png` | 16x32 | `tools/generate_sprites.py` | Derived from the VectoRaith ripe corn frame. |
| `generated/pumpkin_overripe.png` | 16x32 | `tools/generate_sprites.py` | Derived from the VectoRaith ripe pumpkin frame. |
| `generated/cold_room.png` | 64x80 | `tools/make_buildings.py` | VectoRaith brown shed, recoloured cold grey-blue. |
| `generated/bakery.png` | 80x96 | `tools/make_buildings.py` | VectoRaith farmhouse, recoloured warm brick. |
| `generated/dairy.png` | 80x80 | `tools/make_buildings.py` | VectoRaith glasshouse, recoloured milk white. |
| `generated/goat_shed.png` | 64x80 | `tools/make_buildings.py` | VectoRaith brown shed, recoloured green. |
| `generated/broiler_house.png` | 64x80 | `tools/make_buildings.py` | VectoRaith brown shed, recoloured red. |

The cheese, the warning marker and the tilled soil are original work and
carry no third-party licence.

Everything else in that table is a **derivative work of the VectoRaith
tileset**. The overripe crops thin and brown a ripe frame; the five
buildings turn the hue and lightness of a building the pack already has,
because no free art exists anywhere for a cold room, a bakery or a dairy.
Neither is new art, so all of them inherit the VectoRaith licence and its
no-redistribution terms, exactly like their source frames.
