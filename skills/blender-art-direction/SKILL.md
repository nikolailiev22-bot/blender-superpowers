---
name: blender-art-direction
description: Use when a Blender request names a look, mood, genre, era or world, such as horror, PSX, low-poly, anime, cosy, noir, cyberpunk or isometric, or when a scene looks generic, mismatched or muddy and needs a consistent visual style.
license: MIT
metadata:
  author: combined pack, adapted from arjun988/blender-skills
  version: "1.0.0"
---

# Art direction

Turn a style word into decisions that can be checked. A name such as "PSX horror" is not a specification until it has numbers.

## 1. Pick one lane per axis

| Axis | Question | Look up |
|---|---|---|
| Rendering | How are surfaces drawn? | [Rendering styles](references/rendering-styles.md) |
| World and mood | Where are we, and how does it feel? | [Worlds, moods and horror](references/worlds-and-moods.md) |
| Play | What must the player read, and from where? | [Gameplay readability](references/gameplay-readability.md) |

Open only the files the request touches. One lane per axis combines well: PSX rendering, folk horror, survival. Two lanes on the same axis usually fight, so make one dominant and limit the other to a single named element.

If the project already has shipped art, that art is the style. Measure it and treat the request as a variation. For World on Edge use `world-on-edge-map-art`.

## 2. Write the style sheet

Reuse the approved style sheet across a set. Share new choices when they affect the result.

```markdown
**Lane:** rendering / world / play
**Shape:** dominant primitive, smallest allowed feature in cm or px, bevel rule
**Triangles and textures:** per asset class, texels per metre, filtering
**Palette:** 3 to 5 hex colours with roles, plus one accent and what it is reserved for
**Values:** lit : shadow ratio, and where the darkest and lightest areas sit
**Light:** key direction, hardness, colour temperature, count
**Atmosphere:** fog start and end distance, or none
**Camera and output:** lens or ortho scale, resolution, view transform
**Never:** the two or three things that would break this look
```

A palette split of about 70 % dominant, 20 % secondary and 10 % accent is a dependable start. Keep the accent for what matters: something interactive, a threat or a faction.

## 3. Prove it on one asset

Build the smallest representative asset to finished quality before making the set. Then check it from the delivery camera:

1. **Silhouette:** filled flat black at delivery size, can someone name it?
2. **Values:** in greyscale, does the subject separate from the background?
3. **Style sheet:** compare each line with the render. Change the asset or change the sheet, never leave them disagreeing.
4. **Neighbours:** place it beside existing assets. Texel density, edge softness and saturation give mismatches away first.

For related models, change two visible masses before changing colour. Compare a neutral silhouette, a greyscale render and the lit view from two gameplay angles. Use `variant_compare` from `blender-game-optimization` on matched transparent images. A cutout can have the same outline but a different interior layout, so inspect both.

## 4. Hand over

Material, outline, light and post setups checked on 5.3.1 are in [verified recipes](references/recipes-5x.md). Read it before writing glow, fog, outline, retro or isometric code, because several common recipes fail silently. Tools: `toon_setup` for cel and ink, `scene_mood` for sky and fog, `composite` for grade and bloom, `mesh_stats` for budgets.

For a living artist's or studio's style, describe the traits (line, palette, proportion) and do not copy characters, logos or signature designs.
