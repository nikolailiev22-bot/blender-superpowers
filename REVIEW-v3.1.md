# Blender skill pack v3.1 • Review

**Recommendation.** Keep the 32-skill structure. The director, art direction and photorealism guides already connect visual judgment to concrete Blender operations. The most useful additions came from comparing three stages of the same asset — the editable scene, the exported model and the player view. Each can fail independently.

## What changed

| Finding in v3 | Change in v3.1 |
|---|---|
| A fractional revolution could be reported as a broken loop. A frozen part could appear to loop perfectly. | `loop_check` samples fractional endpoints, optionally requires actual motion, and measures drift at a supplied local pivot. It checks linear and angular changes at the join. |
| A separately modeled fan or crane trolley still required custom code. | [rigid_loop](blender-animation/references/rigid-loops.md) creates a native repeating action for one free object. It rejects existing rigs or animation. |
| An importer could find an animation even with the wrong duration. A textured model could lose its map while retaining a material. | [glb_delivery](blender-export-pipelines/references/glb-delivery.md) inspects stored features, timing, clip targets, external references and custom keys. It accepts a comparable baseline GLB. |
| Recolours could be confused with new designs. | [variant_compare](blender-game-optimization/SKILL.md) measures outline and colour independently. There is no universal threshold for a good variant. |
| A conflicting rail name could erase a hull. A door rebuild could affect another hull. Narrow house layouts could request more window choices than existed. | Added ownership and input checks, preserved neighbouring generated sets, and bounded window sampling. Camera audits reject empty scopes and account for framing. |
| Hidden meshes could report base geometry. The sample subdivision cube was counted as 12 triangles. | The batch inventory evaluates modifiers before counting, reports 192 on the same cube and restores visibility. |
| A working-copy path could point back to the source file. | The 30 matching helper copies protect the open master from CLI `--save`, including linked aliases. Batch output checks now also account for hard links. Use a fresh destination for unrelated outputs. |
| Some Windows path flags overlapped numeric arguments or presets. | Updated the WSL converter to distinguish image paths, the video render switch, plate dimensions and named sky presets. The runner explicitly disables automatic execution of embedded scripts. |
| Reference sheets could over-allocate on thin crops or pick up transparent RGB at the edges. | The sheet tool checks output dimensions, composites onto neutral grey before downsampling and protects input paths. |
| The routing table missed four skills. The game guide assumed one art path. | Added four agent descriptors, new routing, [generated mesh review](blender-director/references/generated-to-game.md), separate equipment and environment notes, and repeatable [pack checks](blender-core/tests/check_pack.py). |

## What the Blender 5.3.1 checks established

- **Discovery.** 32 skill folders and 66 headless tools. All help parsers opened in actual Blender. This tests discovery and argument handling. It does not certify every operation in every tool.
- **Animation.** Across 76 editable test scenes, v3 reported closure on 208 of 230 moving groups. The revision measured motion and closure on 230 of 230. All 133 fixed spindles stayed within 1 mm at 31 sample intervals. The largest sampled drift was 0.233 mm. Two harbour shuttle reversals triggered the separate speed check, leaving 228 of 230 fully clear. Inspect those joins in motion before changing their timing.
- **Round trip.** A factory cube turned around an offset pivot for 0.6 seconds. A default export shortened the interval to about 0.5833 seconds. Starting at zero and retaining the authored keys preserved 0.6 seconds on this fixture. A fresh import agreed with the source within 0.000001 m over 15 sampled integer frames. The guide explains when this approach is appropriate.
- **GLB inspection.** Checked 76 regional models with 217 clips, 16 models with internal atlases and 20 vertex-coloured models with separate appearance data. Test copies with a removed clip, motion key, colour layer or base-colour binding, or an introduced external image reference, all failed the baseline check. Companion files require separate testing.
- **Appearance.** Matched 144 × 144 Cycles views of two helicopter bases differed across 3.21% of their combined alpha coverage. Their average RGB difference over shared coverage was 10.39 out of 255. This is a useful prompt to look at the layout. It does not establish a quality grade. The comparison tool passed 15 fixture cases.
- **Procedural work.** Tested name conflicts, door placement, floating and buried parts, camera exclusions and minimum terrace sizes. A small Cycles street test rendered with a narrow house, two autumn birches, bench and lamp. The render exercised the generators. It was not an art approval.
- **Scope.** The game served as a test library. This ZIP contains the skill pack and tests only. No installation, game changes, external generations or publishing were performed.

## Limits

Tested on Linux with Blender 5.3.1. Windows path conversion used simulated inputs. No native Windows or macOS run, GPU or full EEVEE suite, exhaustive ship/weather render, full upstream test suite or validation of every third-party claim. Existing v3 observations in [the pack guide](PACK-GUIDE.md) remain the original author's notes. Use the pack tests on each supported Blender installation before rollout.
