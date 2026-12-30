# From a generated mesh to a playable asset

Use this route for an image-to-3D result, a scan or an existing model that lost detail on the way into a game. A still, a downloadable model and a real-time asset can share the same source while needing different geometry and materials.

## Before generating more

Inventory the existing designs by role, silhouette and delivery camera. Pick the closest neighbour. Write down what the new design contributes at the smallest useful size. For similar vehicles, vary the wheelbase, roof profile, cabin position and rear overhang. For ports, vary the shoreline, crane spacing and road or rail access. A colour swap may be enough for a livery. Decide which kind of variation is intended.

When a reference is needed, show one complete subject with clear negative space, a readable three-quarter view and a plain background. Keep stands, captions, terrain, water and cast shadows out of the mesh reference unless integral to the design. For multiple views, cross-check scale, proportions, openings and attachment points. Mark hidden surfaces as inferred. Respect the user's approval step and any agreed budget before sending material to another service. Record provider, model, date, seed or job ID if available, source rights and intended use. Keep credentials and temporary download links out of the handoff.

## First inspection in Blender

1. Preserve the raw download and its textures. Import a copy into an empty file. Record dimensions, units, forward direction, up axis, support plane or waterline, and a known real dimension. Identify accidental pedestals, holes, floating details and mirrored lettering from above, below and behind.
2. Save an unmodified lit render, a neutral clay view and a transparent silhouette at delivery size. Use the same camera and light for each later comparison. Compare two practical angles. Turn off depth of field, grain and bloom during diagnosis.
3. Identify the problem from the evidence below. Fix a representative section before processing a whole library.

| Symptom | Inspect first | First controlled change |
|---|---|---|
| Good hull in Blender, empty deck in play | Source deck, export, runtime-added parts, LOD choice and projected size | Protect the island, aircraft outlines, deck lip and gaps in a vertex group. Simplify the underwater hull first. Test from above. |
| Chalky, grey or toy-like finish | Missing atlas or vertex colours, UV set, albedo factor, tone mapping and roughness | Compare an unlit colour pass. Check that colour textures and data maps use their intended colour spaces. Vary roughness by wear after the colour path is sound. |
| Soft wheels, tracks, antennas or windows | Generated parts fused to the body or painted on | Rebuild a clean cylinder, repeated tread or recessed opening. Separate the moving member. Keep its mount stationary. |
| Model turns around empty air | Pivot after scale conversion, parent transforms, animation metadata | Mark the true spindle, check a quarter turn and a full loop, then inspect the export. |
| Repeated whole neighbourhoods | Identical roofline, spacing, entrances and road layout | Vary major geometry with stable seeds. Constrain setbacks, entrances, slopes and bridge endpoints before adding clutter. |
| Salt-and-pepper coast or flickering roofs | Overlapping surfaces, thin specular patterns, subpixel geometry | Remove duplicate coplanar faces. Check depth precision. Attenuate unresolved glints and compare moving and paused views. |

## Preserve the detail that matters

- Protect silhouettes, hinges, support points, holes, glass borders, hard edges and UV seams. Use region-specific reductions. Bake microrelief into a test patch before changing the full asset. Check padding at the smallest mip level the player sees.
- On vegetation and terrain, vary broad mass, density and geology before adding objects. Use real height and coast data where accuracy matters. Keep authored shapes consistent with the site's climate. Check shore contact from a low angle. A generated platform can obscure bad terrain.
- For shared surfaces, keep the source palette and apply a low-amplitude, neutral-centred mask in object space. Match scale across adjacent pieces. Vary offset per independent object, never across a continuous seam. Anchor textures to the part at rest so they move with it. Check a 2 × 2 repeat, grazing light and distance.
- Use Node Wrangler to assemble source maps when installed. Inspect actual node connections, normal orientation and roughness channel. Verify which inputs the exporter can represent. Bake unsupported graphs or recreate them in the target renderer. Document third-party sources and check redistribution terms separately for a standalone gallery or sale.

## Review four handoffs

| Handoff | Evidence to keep |
|---|---|
| Reference → master | Agreed landmarks, footprint, scale and two matched views. Record any intentionally exaggerated feature. |
| Master → reduced copy | Triangle and material counts, two silhouettes and colour views. Use `variant_compare` for matched transparent renders. Also inspect interior features such as a runway or deck. |
| Reduced copy → GLB | `glb_delivery` on the exported file, then `check_export` in a fresh process. Verify named moving groups, clip durations, joints, normals, maps and any companion files. |
| GLB → player view | Capture the actual loader at near and far zoom, bright and dark lighting, two quality settings and the fallback. Check pause, resume, motion preference, repeated load/unload, animation clearance and flicker in motion. Measure frame time separately from offline capture. |

For a large batch, choose one difficult sample per family, then try the smallest and largest variants. Use a fixed manifest of IDs and seeds. Record the worst remaining issue, the single change made, and a matched after-view. Revisit the weakest stage first. Mark each untested path explicitly.

### Copyable review row

```text
Asset / version / source
Delivery view, size in pixels, quality and neighbour
Scale reference, pivot and forward direction
Most visible fault and its cause
Change made and evidence before / after
Stored features, loaded appearance, motion and fallback
Remaining gap, decision and paths to the master and delivery
```
