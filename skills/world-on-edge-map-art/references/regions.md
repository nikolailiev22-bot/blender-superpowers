# World on Edge • Animated regional visits

Use **Visit city → Region** or **War Table → Explore regions** in the full desktop game with 3D models enabled. Check `src/metropolis/regions.js` first. The regional pack must be present. The Android bridge disables this route.

## Find the right design

- `art/environments/countries.json` maps the original geographic country to a design and division. Check `regionalStops()` for current geographic eligibility and `regionAsset()` for the chosen file. A new owner does not move a coastal site inland.
- The 36 layouts in `e01.py` through `e12.py` have 40 separately built country editions. Other sites use a base mesh with seeded finish and view changes. Small-site adaptations change framing and naming. The display is illustrative. Treat it independently from surveyed city data, map geometry and military capabilities.
- Reconstruction requires damage of at least 60, or positive damage in a player-owned and controlled division with a repair first in the queue. Test the scene before, during and after recovery.
- New country meshes need matching file lists in `art/environments/build.py` and `scripts/unit-art.mjs`, routing in `regions.js` and coverage in the regional tests. Use `art/environments/countries.md` for seed rules.

## Rehearse one rebuild without updating the game

In Bash at the game root, rebuild the Swiss helicopter station with Blender, run a strict geometry audit and make a runtime binary. Each country needs a fresh output directory because the generator names files by layout. The working directory below stays outside the repository.

```bash
set -eu
out=$(mktemp -d)
WOE_WIDTH=540 WOE_SPP=2 blender -b --factory-startup --disable-autoexec \
  --python-exit-code 1 -P art/environments/studio.py -- "$out" 03C CHE
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P art/environments/audit.py -- --strict "$out/03C.blend"
node art/environments/pack.mjs "$out/03C.glb" "$out/03C-CHE.bin"
```

Open the JPEG and audit JSON. Check rotor hubs, pad clearance and the shadow under the landing gear. For an unchanged baseline, compare with `cmp "$out/03C-CHE.bin" public/relief/environments/03C-CHE.bin`. Byte differences after an intentional edit are expected. Audit candidates for overlapping paint and floating parts need visual inspection, including intermediate motion poses.

## Author and deliver

1. Compare a master and at least two relevant country seeds where available. Vary dominant massing, road or quay layout, roofline and vegetation before tiny details. Preserve contact with the terrain, the navigable channel and moving clearances. Recheck the widest vehicle and largest roof.
2. Use `kit.motion()` with a unique label and a positive period in seconds. Supply an absolute pivot, axis and turn in degrees **or** a translation delta. A whole revolution spins continuously. Partial turns and translations travel out and back. Keep one to four rigid groups per scene under the current playback tests. Sample quarter, half and full periods for each group separately. Quaternions q and −q describe the same pose.
3. Preserve material names and the five shared masks in `art/environments/tiles.md`. The Blender files pack the textures. The GLB carries vertex colours, material factors and clips. Play independent clips together. The game reads the packed .bin, applies the masks and lights in its own renderer and animates the stored pivots. Keep the project's custom exporter.
4. Only when updating the game, use `art/environments/build.py` as described in its README. **Even with a temporary work directory this writes into public/relief/environments.** Rebuild affected variants together. Keep the master camera in `src/metropolis/regionAngles.json` aligned with the exported view.
5. Check daylight, night, orbit, zoom, pause, reduced motion, switching sites and returning to the map. Light skips detail masks and shadows. Compare Medium and High before diagnosing lost detail. Test thin water highlights at the smallest zoom. A frame-by-frame preview cannot measure live frame rate.

```bash
node --test --test-isolation=none test/regions.test.js test/regional-playback.test.js test/region-mesh.test.js test/unit-art.test.js
```
