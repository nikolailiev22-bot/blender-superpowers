---
name: blender-director
description: Use when a Blender request spans several stages, leaves style, budget or target open, or comes with a reference photo, concept art or screenshot to match. Also use when judging whether a finished model or render is good enough to ship.
license: MIT
metadata:
  author: combined pack, adapted from arjun988/blender-skills
  version: "1.0.0"
---

# Blender director

Decide what is being made, how it will be judged and which specialist does each stage. Skip this skill for a single, fully specified operation such as "bake this normal map" and open the specialist directly.

## 1. Write the brief

Keep the brief proportional to the request. Reuse an approved brief. For a small correction, state only the decision that changes the result. Fill gaps with a sensible default, mark each one `assumed` and carry on. If the request has two readings, take the likelier one, say so first and offer the other. Ask only when the wrong guess would waste hours or money.

```markdown
**Asset:** name, and the one thing it must communicate
**Seen from:** camera type, distance, on-screen size in pixels
**Target:** engine or still or shot, export format
**Style:** lane from blender-art-direction, or "match reference"
**Size:** metres, plus the known dimension it came from
**Budget:** triangles, materials, texture size, and where the number came from
**Pivot and forward axis:**
**Moves:** static, rigid parts, or skinned
**Done when:** 3 to 5 checks someone else could repeat
```

On-screen size sets the detail level. Start by checking details under about 2 px for shimmer or disappearance. Preserve features that change the silhouette, articulation, contact or identification.

**Where budgets come from**, first match wins: the user, the project's own tests and shipped files, the engine's hard limits, then `mesh_stats --budget` presets. Measure two or three shipped neighbours before inventing a number.

## 2. Route the stages

`blender-core` runs the tools and lists every specialist. Open one skill per stage, when that stage starts.

| Situation | Order |
|---|---|
| Model that will ship in the World on Edge game | `world-on-edge-map-art` first. It replaces the generic budgets and materials below. A still or a study of a game model does not need its shipping steps. |
| Generated scan, image-to-3D mesh, game variant or missing detail after import | [Generated mesh review](references/generated-to-game.md) → optimization → delivery checks |
| Reference image attached | [Reference match](references/reference-match.md), then the rows below |
| Style named or needed | `blender-art-direction`, before modelling |
| Must look like a photograph, or looks CG, blocky or too clean. Realistic trees, grass, houses, streets, ships | `blender-photorealism`, before modelling |
| Game prop | hardsurface or sculpting → retopology-uv → pbr-materials → texture-baking → game-optimization → asset-qa → export-pipelines |
| Character | sculpting → retopology-uv → pbr-materials → character-rigging → clothing or hair → animation → export-pipelines |
| Environment | scene-setup → environment-kits → geometry-nodes → weather-fx → camera-framing |
| Still or shot | camera-framing → modelling → pbr-materials → lighting-lookdev → rendering → compositing |

## 3. Work in reviewable passes

1. **Blockout.** Correct size and proportions, no bevels. Look at the silhouette from the delivery camera.
2. **Secondary forms.** The breaks, steps and recesses that stop it reading as a box.
3. **Surface.** Materials and small detail that survive at delivery size.
4. **Delivery.** QA, export, re-import.

Render from the delivery camera after each pass and look at the picture. Fix a problem in the pass that caused it: detail never repairs proportions.

## 4. Settle conflicts

- Approved user decisions, then project rules, then style rules, then specialist defaults.
- **Collision names** follow the engine: `UCX_<Mesh>_00` for Unreal, `-col` or `-colonly` for Godot, the project's own scheme elsewhere. `COL_` is for collections only.
- **FBX scale** follows the export preset in `blender-export-pipelines`. Never set it by hand from memory.
- One executor per file. Finish and save a background job before editing the same scene live.

## 5. Give a verdict

End with this, filled from checks that were actually run:

```markdown
**Result:** SHIP / SHIP WITH NOTES / NOT READY
**Checked:** each "Done when" item, with the measurement or the image looked at
**Not checked:** and why
**Known gaps:** worst first
**Files:** paths
```

`ok` from a tool means it ran, `pass` means its own check passed, and neither says the asset looks right. SHIP needs both a passing check and a viewed render. A blocker is wrong scale, broken shading, a missed hard limit or an unreadable silhouette.
