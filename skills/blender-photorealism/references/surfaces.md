# Surfaces

Never spread one noise over everything. For each mark, name its cause, where it starts and where it ends.

| Mark | Cause | Where |
|---|---|---|
| Dishing between ribs | Welding shrinks the plate | Between frames, 3 to 8 mm deep. Visible only in raking light |
| Weld lines | Plate joints | Every 6 to 12 m along, 2 to 3 m up |
| Repainted patches | Touch-up work | Rectangles, slightly different tone and gloss |
| Rust and grime runs | Water carries dirt | Start at a scupper, bolt, vent or edge. Straight down, thin, fading out |
| Corner dirt | Rain and wind do not reach it | Under overhangs, at the foot of walls |
| Soot | Exhaust | Near the outlet and downwind |
| Wet band | Spray | Lowest 1 to 1.5 m at sea: darker, roughness near 0.08 |
| Bright worn metal | Hands, feet, chains | Handles, treads, chain path only |

**Amount:** a maintained warship, car or shop has very little rust. Use half of what looks right in isolation.

## Values that hold

- Base colour of real materials lies between 0.03 (coal, fresh asphalt) and 0.85 (fresh snow), linear. White paint is about 0.75, haze grey 0.25 to 0.35.
- Metal is 0 or 1. Painted steel is 0.
- Roughness should vary across every large surface. For navy paint use 0.25 to 0.65.
- IOR: water 1.333, glass 1.45 to 1.9, most paint and plastic 1.45 to 1.55.
- Texture and noise sizes in metres. Apply object scale first.
- Skin: `RANDOM_WALK_SKIN` with a scale of a few millimetres.

## Windows

A black rectangle is not a window. It needs a frame, glass set back 5 to 15 cm, posts and a dim room behind it with something in it. `window_band` builds this. The glass is a single sheet: tinted transparency with Fresnel reflection. A solid glass shader on a single sheet bends the view as if the room were filled with glass.

## Scans

Free CC0 scans from Poly Haven and ambientCG beat procedural texture for soil, bark, stone, asphalt and brick in close-up. Scale them to their stated real size. Download was not tested here, because the network blocked both sites.

## Example: painted ship steel

```bash
python .claude/skills/blender-core/scripts/run_in_blender.py --tool realism_pass --blend ship.blend -- --objects Hull \
  --edge-radius 0 --grain 0 --rib-depth 0.006 --rib-spacing 0.75 --plate 6 2.4 --seams 0.6 --repaint 0.45 \
  --rough-range 0.25 0.65 --streaks 0.5 --cavity 0.6 --cavity-distance 0.9 --wet 1 --wet-height 1.4 --save ship_steel.blend
```
