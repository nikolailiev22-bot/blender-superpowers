# Blender skill pack v3.1

**32 skills · 66 headless tools · 3 new tools**

Start with [the review and test results](REVIEW-v3.1.md). For a specific task, choose a specialist directly. For a project involving multiple stages, use [Blender Director](blender-director/SKILL.md). For Blender commands and tool discovery, open [Blender Core](blender-core/SKILL.md).

## Use the unpacked copy

Keep the skill directories together for automatic tool discovery. The pack runs directly from an extracted folder. It does not need to be installed as a Blender add-on. From the directory containing this guide, use a host Python 3.9+ interpreter and Blender on the executable search path. Set `BLENDER_EXE` to an absolute executable path when choosing between installations.

```bash
export SKILLS_DIR="$PWD"
python3 "$SKILLS_DIR/blender-core/scripts/run_in_blender.py" --list
python3 "$SKILLS_DIR/blender-core/scripts/run_in_blender.py" --tool env_report
python3 "$SKILLS_DIR/blender-core/tests/check_pack.py"
python3 "$SKILLS_DIR/blender-core/tests/check_pack.py" --smoke
```

In PowerShell set `$env:SKILLS_DIR = (Get-Location).Path` and use `python "$env:SKILLS_DIR/blender-core/tests/check_pack.py" --smoke`. Add `--tools` to start Blender once per registered tool and check its help parser. Run these checks on the full extracted pack. The bundled tests start fresh background sessions and create temporary files.

For a project-specific agent installation, copy the individual skill folders into the skills directory used by that agent. Preserve PACK-GUIDE.md and the source notices. Existing examples with `.claude/skills/` assume that project location. Substitute the absolute path to the folder holding the skills for other installations. Compare any same-named local versions before replacing them. Each skill now has an agent descriptor.

## Shortcuts

| Task | Start here |
|---|---|
| Turn an image-to-3D result into a game asset | [Generated mesh review and four handoffs](blender-director/references/generated-to-game.md) |
| Animate a rigid part and test a fixed spindle | [Rotor and trolley examples](blender-animation/references/rigid-loops.md) |
| Identify a lost material or shortened clip | [GLB delivery checks](blender-export-pipelines/references/glb-delivery.md) |
| Compare silhouettes and colours | [Variant comparison](blender-game-optimization/SKILL.md) |
| Work on the specific World on Edge renderer | [Game art guide](world-on-edge-map-art/SKILL.md) |

## Provenance

The remainder records v3 sources, measurements and licences. The [v3.1 review](REVIEW-v3.1.md) identifies subsequent changes. Original specialist version numbers describe their upstream base unless updated locally. Keep the upstream notices with redistributed copies.

### Original v3 sources

31 general skills plus one for this game.

| Part | Origin |
|---|---|
| 28 skills, `blender-addon-development` to `blender-weather-fx` | [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills) 2.1.3, commit `d26a132`. Unchanged except that commands use `.claude/skills/` in place of `skills/` |
| `blender-director`, `blender-art-direction` | Condensed and rewritten from [arjun988/blender-skills](https://github.com/arjun988/blender-skills) 2.2.0, commit `7867ac6` |
| `world-on-edge-map-art`, `blender-director/scripts/match_sheet.py` | New |
| `blender-photorealism` | New code and text. Ideas from other packs are listed [below](#photorealism-skill) |
| `_bpyx.py` in `blender-director/scripts/` and `blender-photorealism/scripts/` | Copy of EL4CTEO's shared helper |

arjun988's modelling, UV, material, lighting, rigging, export and other technical skills are left out because EL4CTEO's cover the same work with tools.

## Corrected from the arjun988 pack

| Original advice | Problem | Now |
|---|---|---|
| Inverted hull with "backface culling off" | The object turns into a solid black shape | Culling on, plus a separate Cycles setup. Rendered |
| World Volume Scatter with other lights | A Sun never gets through: the test scene went black | Enclosing fog box. Rendered |
| "Bloom ON" in EEVEE | The switch was removed | Compositor Glare. Rendered |
| "Eevee Next" as a separate engine | Only `BLENDER_EEVEE` exists | Removed |
| Auto Smooth angle, Weighted Normal "keep sharp: 30°" | The mesh setting is gone and keep sharp is on or off | Smooth by angle |
| Subsurface Color on skin | No such input | Base Color, Radius and Scale |
| "54.736° / 30°" for isometric | Mixes a camera rotation with an angle on screen | Table with both kinds |
| Vertices snapped to a 0.01 m grid for a PS1 look | The console snapped to screen pixels | Snap to the screen grid |
| `SM_Asset_COL` beside `UCX_`, and `COL_` for both collections and collision | Unreal ignores the first form | Engine naming, `COL_` for collections only |
| Moonlight at 8000 K or more | Real moonlight is near 4100 K | Blue marked as a film convention |
| Reference matching written around spaceship hulls | Misleads for any other subject | General version |

## Added

Fog with a start and end, glow through fog, screen-grid snapping and retro dither code, outline width rule, numeric match tolerances. Brief with on-screen pixel size and repeatable checks, budget sources in order, reading camera elevation from an ellipse, sampled-colour and linear-colour warnings, the comparison sheet tool, style sheet template, fog density formula, emission bleaching, colour-blind and team-colour rules, minimum feature size, and the whole World on Edge skill.

## Photorealism skill

Ten more packs were found. None of their code was run or copied, and the tools and text here were written from scratch. All ten use the MIT License.

| Pack and commit | Read | Ideas used |
|---|---|---|
| [Bartindigital/blender-hyperrealism-skill](https://github.com/Bartindigital/blender-hyperrealism-skill) `6e68c82` | Nearly all | Simulate a photograph, three sizes of detail, wear by cause |
| [Jowitt13/blender-programmatic-studio](https://github.com/Jowitt13/blender-programmatic-studio) `b392a85` | Main parts | Automatic scene audit |
| [chingswy/unrender](https://github.com/chingswy/unrender) `71c4a26` | Main parts | Sun height from shadows, relight test |
| [Prithvi-Web/cinematic-city-blender](https://github.com/Prithvi-Web/cinematic-city-blender) `e507bb4` | Parts | Metres per pixel, sun to shade ratio, real depth behind glass |
| [mromidev/claude-blender-skills](https://github.com/mromidev/claude-blender-skills) `567116b` | Main parts | Camera artefacts as a last step |
| [achimala/dream-loop](https://github.com/achimala/dream-loop) `9bddb90` | Main file | Look, name the worst fault, fix, repeat |
| Newzil-git/3dworldbuilding.skill, digitalkeed/blender-agent-skills, RobLe3/cc-blender-skill, HabrielStark/brilliant-blender-skill | File lists only | Nothing |

**Corrected from those packs**

| Original advice | Problem | Now |
|---|---|---|
| A fixed 1 cm bevel on everything | Real edges range from 0.2 to 60 mm, and most are smaller than a pixel | Radius by material and distance |
| Glass IOR 1.1 to 1.5 | Real glass is 1.45 to 1.9 | Corrected |
| Sun strength 100 or more | A physical sun lamp here is a few W/m2 | Sky and sun set together by `scene_mood` |
| Auto Smooth and the Nishita sky setting | Both are gone in 5.x | Smooth by angle, current sky types |
| Skin subsurface scale 0.02 to 0.05 m | Too deep: skin turns to wax | A few millimetres |
| "Never multiply in post" | Contradicts that pack's own AO step | Dropped |

**Added by this pack:** all 17 tools in `blender-photorealism/scripts/`, including the lofted hull, plated and dished steel, real window bands, recessed doors, naval fittings, the wind-calibrated sea with a computed Kelvin wake, self-shadowed clouds, noise-free haze and the lens finish. Also the review notes and the steps for upgrading a blocky model, both written from the rounds of feedback on one real ship.

**Measured on 5.3.1:** wave height 1.204 m against 1.204 m from theory, wake wavelength 51.2 against 51.9 m, haze within 0.004 of theory from 0.5 to 15 km, grain and lens falloff against design values, door recess 0.120 m, no floating parts among 1,973 parts of the fittings kit, exact undo of the material layer and the sky.

### Trees, grass and buildings, added later

New code and text, written from rounds of review on one park and street scene. No code or assets from other packs.

- **Tools:** `real_tree` (linden, oak, birch, shrubs), `terrace` (brick and plaster town houses), `park_props` (bench, street lamp), `park_ground` (lawn, weeds, leaves, gravel path, paving, road). Their shared parts are `_tree_lib`, `_house_lib`, `_ground_lib` and `_env_common`.
- **Text:** `references/trees-grass-and-buildings.md`, with the order of calls, real sizes, and 20 faults with their causes and fixes.
- **Corrected in this pack's own work:** `cloud_sky` painted high cloud as curled swirls. It now draws long, nearly straight fibres, so older scenes with `veil` above 0 get a different sky from the same seed.

**Measured on 5.3.1:** the guide's recipe ran as written in 49 s. A second run of `park_ground` gave the same counts and left no extra data. `--remove` on every set left only the camera. Seven kinds of wrong input were refused. The largest gap between leaf, stalk and twig was 1.4 mm. No shutter, pipe or corner stone overlapped in 24 test houses.

**Not tested:** spring, autumn and winter trees by eye, oak bark up close, EEVEE, animation, and rear walls of houses.

### Still not tested

The tools through a full Blender program (they ran in the matching `bpy` 5.3.1 module), GPU rendering, EEVEE for the full ship scene, and scans from Poly Haven or ambientCG, which the network blocked.

## How it was checked

- Recipe code and corrections were run on Blender 5.3.1, with Cycles renders. The EEVEE ink outline was rendered later in software mode and works.
- `miniatures.py --edition scenery` with this pack's QA tool rebuilt `public/figures/scenery.glb` byte for byte, 19 of 19 models passing.
- Three typical requests were planned by fresh agents without and with the new skills. Their corrections are included.
- EL4CTEO's own test suite was not run.

## Updating the upstream skills

Extract the new upstream release into a separate directory. Compare it with the original v3 archive, then merge upstream changes with the v3.1 changes listed in the review. Blind folder replacement would remove the saved-input checks and other local improvements. Keep all copies of `_bpyx.py` identical. Re-run the pack checks and relevant asset fixtures after merging.

## Licences

Both source packs use the MIT License.

### EL4CTEO/blender-skills

```text
MIT License

Copyright (c) 2026 EL4CTEO

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### arjun988/blender-skills

```text
MIT License

Copyright (c) 2026 blender-skills contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
