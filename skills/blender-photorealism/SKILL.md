---
name: blender-photorealism
description: Use when a Blender still or shot must look like a photograph, or when a render looks CG, plastic, too clean, blocky, rigid, miniature or flat. Also use for realistic trees, bark, leaves, hedges, grass, lawns, gravel paths, pavements, brick or plaster houses, street and park scenes, ships, steel hulls, open sea, wakes, clouds, haze or camera finish.
license: MIT
metadata:
  author: combined pack
  version: "1.2.0"
---

# Photorealism

Start with a subject of known size. Explain wear through use and exposure. Match the sky and shadows, then reproduce the reference camera.

**Fix faults in this order.** Each step hides behind the one before it, so grain and grime cannot rescue a blocky shape.

| Order | Question | Read |
|---|---|---|
| 1 Form | Do the outline and sections curve and taper like the real object? | [Form and scale](references/form-and-scale.md) |
| 2 Scale | Are there parts of known size: doors, rails, rungs, people? | [Form and scale](references/form-and-scale.md) |
| 3 Surface | Does every mark have a physical cause? | [Surfaces](references/surfaces.md) |
| 4 Light and air | One sun, matching sky, right sun to shade ratio, haze with distance? | [Light and camera](references/light-and-camera.md) |
| 5 Camera | Real lens, height a person could stand at, clean but not perfect image? | [Light and camera](references/light-and-camera.md) |

Starting from a low-poly or game model? Read [Upgrade a blocky model](references/upgrade-a-model.md) first.

For trees, grass, houses, streets and parks, read [Trees, grass and buildings](references/trees-grass-and-buildings.md) first. It has the whole order of calls.

For a ship or anything at sea, read [Ships and sea](references/ships-and-sea.md) first. It has the whole order of calls. For what viewers object to, and for colour in golden light, see [Review notes](references/review-notes.md).

## Start with two numbers

1. **Reference** — Start with supplied or approved photographs, record one known dimension and check three proportions. Mark estimates as assumptions.
2. **Metres per pixel** — For a horizontal-fit perspective camera use `axial depth × sensor width / (lens × rendered width)`. At 290 m, 36 mm sensor width, 70 mm and 1920 px that is 0.078 m. For orthographic shots divide the visible frame width in metres by the rendered width in pixels. Use the actual frame after sensor fit and output scaling.

As a starting point, move subpixel texture detail into roughness or normals. Keep fine silhouettes, cables, cast shadows and specular glints when a comparison render justifies them. Use geometry for visible parallax and for parts that move independently.

## Tools

Work on a copy in metres with one Blender unit per metre. Rebuilding can replace a generated set or change geometry. Check `--help` and use a separate output per pass. When using the core runner, put `--blend` before `--tool`. Each command opens a new Blender process. A change persists across commands only when saved and reopened.

From the directory containing the skill folders, try this example in a fresh work directory with unused output names.

```bash
python blender-core/scripts/run_in_blender.py --empty --tool hull_loft -- --name Hull --rails --save hull.blend
python blender-core/scripts/run_in_blender.py --blend hull.blend --tool hull_door -- --object Hull --y -18 -11 --z 2.8 5.7 --save doors.blend
```

Set the hull shape before cutting openings. Rebuild under a new name if other parts already depend on it. Check the returned door recess and inspect both sides under grazing light.

| Tool | Use | Undo |
|---|---|---|
| `hull_loft` | Curved hull with flare, sheer, raked stem, boot top, rails | Rerun or delete |
| `guard_rails` | Finds deck and roof edges and rails them | `--remove` |
| `round_parts` | Smooths faceted domes and turns square posts into round poles | None: work on a copy |
| `hull_door` | Cuts a recessed shutter door into a curved side, instead of a box stuck on it | `--remove` |
| `window_band` | Turns a painted strip into recessed glass, posts and a room | None: work on a copy |
| `naval_kit` | Gun, anchors, chain, VLS, wall panels, ladders, cables, doors, vents, rafts, numbers, flag, lights | `--remove` |
| `real_tree` | Linden, oak, birch or shrub with real leaves, limbs, bark and roots. Rows and hedges from a few variants | `--remove` |
| `terrace` | Row of brick or plaster town houses with cut windows, rooms, laid tiles, party walls and wear | `--remove` |
| `park_props` | Worn park bench, old street lamp | `--remove` |
| `park_ground` | Lawn of real blades, weeds, leaves, gravel path, paving, road. Seats the trees and props. Run it last | `--remove` |
| `realism_pass` | Edge radius, plates, dishing, repaint, streaks, corner dirt, wet band, soot | `--remove` |
| `ocean_surface` | Sea from wind speed, swell, foam, bow wave, Kelvin wake | `--remove` |
| `cloud_sky` | Clouds, horizon bank and noise-free haze over the scene's own sky | `--remove` |
| `camera_finish` | Falloff, distortion, fringe, softness, glow, grain. Needs 5.3 | `--remove` |
| `mesh_parts` | Lists the loose pieces of a model and removes the crude ones | Removal is final: work on a copy |
| `contact_check` | Read-only: finds floating and buried fittings | |
| `realism_audit` | Read-only list of what gives the picture away | |

## Check before showing it

1. Use `contact_check --parts Fittings --base Support` for mounted parts. Replace both names with actual mesh names. It evaluates supports and inspects original fitting geometry. The gap tolerance defaults to 25 mm and burial assumes outward normals. Choose a gap smaller than the fault you need to catch. Check moving parts at both extremes and midway. Treat deliberate gaps, open floors and nested parts individually.
2. Run `realism_audit` from the delivery camera. Read `checked.objects`, `outside_camera` and `below_min_pixels` before interpreting its findings. A pass requires at least one assessed mesh. The camera test uses conservative projected bounds for a single frame. It cannot resolve occlusion, render borders, render-only modifiers or every Geometry Nodes instance. Inspect the render and record any deliberate exceptions.
3. Compare the picture at full size and 25%. Check the silhouette, contact shadows, repeated patterns, clipped highlights and thin edges. Keep sharpening and lens effects off until proportions and lighting hold up.
4. Turn the sun by 90 degrees and render small. Look from a high and a close camera too. If the picture falls apart, light was hiding a fault in form or surface.
5. Name the first thing that looks false, fix that, and repeat. Three rounds beat one long one.

## Regression check

Run `blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/check_photo.py` from this skill folder. It exercises camera framing, contact checks, replacement safety and invalid inputs in a disposable session. It does not grade image quality.

## Limits

These layers are procedural and Cycles based. For a game asset, bake them with `blender-texture-baking`. Models for the World on Edge map follow `world-on-edge-map-art` instead: this skill is for stills, key art and reference renders.
