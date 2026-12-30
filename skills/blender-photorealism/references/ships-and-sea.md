# Ships and sea

Conventions: metres, bow at -Y, port is +X, waterline at Z = 0.

## Order of work

The order matters, because later tools measure what earlier ones built.

1. **Hull:** `hull_loft` with the real length, beam, draft and freeboard. For a low-poly model, first follow [Upgrade a blocky model](upgrade-a-model.md).
2. **Superstructure:** weld, dissolve flat faces, add a Bevel modifier (60 to 100 mm for welded plate at ship distance). Scale positions to the hull, never doors or rails.
3. **Rails:** `guard_rails` on the superstructure.
4. **Fittings:** `naval_kit` with a layout. Start from [destroyer-layout.json](destroyer-layout.json) and move the positions.
5. **Openings:** `window_band` on the bridge strip, `hull_door` for boat bays, `round_parts --posts` for radomes and masts.
6. **Steel:** `realism_pass` on hull, superstructure, domes, poles and doors. The kit has its own materials. Then `contact_check`.
7. **Camera and sun:** set both before the sea and the sky, which adapt to them.
8. **Sea:** `ocean_surface` with `--objects` and `--wake`.
9. **Sky and haze:** `cloud_sky`.
10. **Finish:** `camera_finish`, then the render.

If the camera direction, lens or resolution changes, rerun 8, 9 and the finish.

## Tested example

A 140 m frigate, golden hour, seen from a chase boat (Python, scripts folder on `sys.path`):

```python
hull_loft.run(length=140, beam=18.1, draft=5.1, freeboard=6.3, bow_rise=2.7, rake=9.4, flare=0.4, rails=True)
guard_rails.run(objects=["House"])
# Remove the model's own gun, launcher and wall slabs with mesh_parts first, or the new ones end up buried inside them.
naval_kit.run(hull="Hull", house=["House"], flag="/abs/flag.png", streaks=0.55)
window_band.run(object="House", at=(7.85, -17.1, 17.9), pane=1.15, wipers=True)
round_parts.run(object="House", posts=True)
hull_door.run(object="Hull", y=(-18.4, -10.9), z=(2.7, 5.6), name="Boat bay")
steel = dict(edge_radius=0, grain=0, breakup=0.15, tone=0.12, patch_size=5, cavity=0.6, cavity_distance=0.9, streak_width=0.28,
             rib_depth=0.006, rib_spacing=0.75, plate=(6, 2.4), seams=0.6, repaint=0.45, rough_range=(0.25, 0.65), warp=0.012, warp_size=2.4)
realism_pass.run(objects=["House", "House domes", "House poles"], streaks=0.35, soot=[0, 3.4, 20.8, 0, 19.2, 20.8], soot_size=4, **steel)
realism_pass.run(objects=["Hull"], streaks=0.25, wet=1, wet_height=1.4, **steel)
contact_check.run(parts=["Naval kit"], base=["Hull", "House", "House windows", "House domes", "House poles"])
# camera at (107, -218, 4) looking at (1, -4, 13), 74 mm, clip_end 30000, then:
scene_mood.run(elevation=11, heading=30, mood="none")            # blender-weather-fx
ocean_surface.run(wind=7.5, heading=45, extent=350, center=(35, -50), objects=["Hull"],
                  swell=0.8, swell_heading=65, wake="Hull", speed=9, course=270)
cloud_sky.run()
scene.view_settings.look, scene.view_settings.exposure = "AgX - Medium High Contrast", 0.45
scene.view_settings.use_white_balance, scene.view_settings.white_balance_temperature = True, 6000
camera_finish.run(look="modern", distort=0.008, glow_type="fog")
```

## Sea facts

- Significant wave height in open sea is about `0.0214 x wind squared`. 7.5 m/s gives 1.2 m. Swell comes on top.
- A wake's transverse waves are `2 pi U^2 / g` long: 52 m at 9 m/s. The wedge is about 19.5 degrees each side at any speed.
- Water reflects about 2 % looking down and most of the sky at a grazing angle, so near water is dark and far water takes the sky's colour.
- Water looks like a flat mirror when the small slopes are missing, not when the big waves are. At a distance they are smaller than a pixel and must become roughness.
- From 4 m up, flat foam is thinner than a pixel. A foam collar needs some height to be seen.
- Never leave a knife-sharp horizon: 10 to 18 km visibility softens it.

## Ship facts

- Dark boot top above red antifouling. At normal load little or no red shows.
- Rust belongs under the anchor, scuppers and vents, as thin runs.
- The flag streams with the apparent wind, which on a moving ship comes mostly from ahead.
- Number, flag and class should belong to the same navy.
- Port light red, starboard green, masthead and stern white.
- Large plain walls are the last thing that looks modelled. Break them up with the `panel`, `ladder`, `conduit`, `vent` and `flood` items, close together where crew would work.
- Foredeck fittings hide behind the deck edge from a low camera. Take a second, higher shot to show them.

## Limits

The clouds and the wake pattern do not evolve, so use these tools for stills. The hull is a visual shape, not a naval design. HDRI use is optional: `cloud_sky --hdri FILE`. A 1k to 2k HDRI is too soft as a backdrop for a long lens, so sharp clouds are laid over it.
