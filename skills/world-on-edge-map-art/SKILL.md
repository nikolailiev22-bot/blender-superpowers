---
name: world-on-edge-map-art
description: Use when making, changing, budgeting or reviewing World on Edge game art, including map props, street traffic, military equipment, High graphics variants, terrain, animated regional scenes and missing or incorrect models in play.
license: MIT
metadata:
  author: World on Edge project
  version: "1.1.0"
  measured: "game 1.4.1 at be01e2e"
---

# World on Edge map art

Start with the exact view, country, graphics setting and item the player sees. A helicopter can be a national model, a textured High variant, or part of an animated airfield. These have different exporters, axes and animation systems. Check the current game files before using these measurements. Keep gameplay, ownership, equipment IDs and saves unchanged for an art task.

## 1. Find the renderer

| What the player sees | Where to work |
|---|---|
| Small painted districts, props or national units | Use the miniature workflow below. |
| Textured military equipment or missing movement on High | [Equipment and shared textures](references/equipment.md). Check the issued design, supplier, grade and user override first. |
| Visit city → Region or War Table → Explore regions | [Animated regional scenes](references/regions.md). Each is a separate miniature of a place. |
| City traffic or roof furniture | `art/streets/README.md` and `kit.py` in the same folder. Source uses Z up and **+X forward**. Building the kit overwrites `src/streets/kit.json`, even when saving a .blend elsewhere. Test both vehicle detail levels, varied paint, road contact and roof fit with `test/street-details.test.js`. |
| Actual city streets, footprints and landmarks | Start at `art/metropolis/README.md` and `src/metropolis/scene.js`. Preserve surveyed footprints, special landmarks and site IDs. Test a small district and a dense downtown at day and night. |
| Terrain surfaces, shorelines, heights | Trace `art/terrain/` into `src/board/`. Check coastlines and elevation before adding decoration. Inspect land/water boundaries and both sides of the date line at successive zoom levels. |
| Textured terrain props, halls or service vehicles | Read `art/scenery/README.md` and `scripts/unit-art.mjs`. Build both close and `-map` versions where listed. Other models use a single GLB. Keep an existing model visible until the replacement loads. |
| Strategic command miniatures | `art/strategic/`, `art/deterrence.py`, `public/relief/{kestrel,sentinel,bastion}.glb`. These use sculpting units, **−X forward**, Z up and the custom `_SURFACE` attribute. Retain the painter and special viewer. See `test/deterrentVisuals.test.js`. |

For a poster or a close study, work on a copy with `blender-photorealism`. Keep that high-detail source separate from shipped game meshes.

## 2. Painted miniatures only

Use `art/miniatures.py --edition`. The table shows observed triangle counts for comparison. Consult the current metrics and compare two similar neighbours, especially when an edition mixes trees and houses. Arsenal sources are under `art/arsenal/`.

| Edition | Source | Observed triangles |
|---|---|---:|
| standard | miniatures.py plus selected ship templates | 322–10,906 across all 105 slots |
| scenery | scenery.py | 104–1,008 |
| tanks | vehicles.py | 6,976–12,112 |
| transports, field | transports.py, field.py | 6,184–11,220 |
| patrol | patrol.py | 3,780–4,088 |
| fighters, bombers, uncrewed | matching Python files with flight.py | 608–6,328 |
| rotor | rotor.py | 4,540–7,724 |
| surface, decks | surface.py, decks.py | 1,352–10,906 |
| merchant | merchant.py | 2,246–19,946 |

- Blender uses Z up. The writer maps `(x,y,z)` to `(x,z,-y)`. Ship bows commonly face −Y. Road vehicles in scenery.py face **+Y**. Copy the orientation and ground contact of a direct neighbour. Original district plinths are 35.6 m square.
- Construct closed, touching solids. Remove detached parts and same-facing coplanar faces. Use `block`, `cyl`, `lathe`, `loft`, `prism`, `rod`, `girder` and `stack`. Give new swatches unique names across imported modules.
- The writer exports face normals, indexed geometry and `COLOR_0`. Use silhouette breaks and painted highlights. It splits vertices by normal and material. Stay below 65,536 **exported** vertices per mesh.
- Use `moving()`, `wheel()` and `badge()` where appropriate. Preserve joint and marking metadata. Fixed table instances do not play arbitrary GLB animations.
- Standard models must stay below 12,000 triangles, or below 24,000 for unit slots. National equipment in `test/equipment.test.js` needs 101–24,000 triangles, serial or deck marks and an edition below 48 MiB. The three trees named in `test/cover.test.js` have a 180-triangle ceiling.

## 3. Judge at play size

The default war table is orthographic with a 0.78 rad tilt and −0.15 rad yaw. Estimate pixels per table unit as `width × zoom / span` from `src/board/field.js`. At 1,400 px across and span 201, that gives about seven pixels. The inspection camera in `src/arsenal/viewer.js` uses 38° perspective with different starting poses by branch. Mapped city and regional views have their own orthographic cameras.

Inspect the roofline and silhouette at 16 and 64 px, then at close zoom. Separate roof, wall and base by value. Reserve saturated accents for the game's own markings. The war table uses warm sunlight from (−148, 139, −101) and cool fill. Check the shaded side. A studio render alone misses this.

## 4. Build and verify

Run in Bash from the game repository root. Set `SKILLS_DIR` to the absolute folder containing the unpacked skill directories. This example writes a complete scenery edition outside the game.

```bash
set -eu
out=$(mktemp -d)
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P art/miniatures.py -- --edition scenery --out "$out" --glb --save \
  --qa "${SKILLS_DIR:?Set SKILLS_DIR}/blender-asset-qa/scripts"
python3 - "$out/metrics.json" <<'PY'
import json, sys
with open(sys.argv[1]) as source:
    models = json.load(source)
bad = [name for name, row in models.items()
       if not row['pass'] or row['errors'] or row['warnings']]
if len(models) != 19 or bad:
    raise SystemExit(f"Review scenery count {len(models)} and failures {bad}")
print("19 scenery models clean")
PY
```

1. Add `--render preview` or `--render final` to render stills. Use `--models` for review only. Each edition writes the same filenames. Keep separate folders. Ship individual editions, never the combined army, aviation or fleet previews.
2. Check IDs, metrics, previews and movement before replacing originals. Standard uses `public/figures/miniatures.glb`, a WebP per slot, `art/metrics.json` and `art/World-on-Edge.blend`. Others use `public/figures/<edition>.glb`, `art/arsenal/<edition>-metrics.json` and the corresponding capitalised .blend.
3. Confirm placement in the target renderer. In `src/board/tableMesh.js`, `sceneProp` scales by height. The coastal beacon only appears in intact island plazas and High may replace it with Northlight. Check Light, Medium and High before diagnosing missing geometry.
4. Run relevant tests first, then `npm test` before release. For the full desktop package use `WOE_REQUIRE_HIGH=1 npm run package`. Verify the packaged game offline. Include the tested settings, route and any unverified platforms in the report.

## Internal tools

The Workshop and Equipment guide are developer tools gated by `WOE_ART_STUDIO=1`. Leave them out of player builds. The static Workshop import limits described in `art/Models.md` apply only to that importer. Developer GLBs, animation exports and editable sources belong in separate art deliverables.
