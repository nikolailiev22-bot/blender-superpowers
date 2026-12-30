# Rendering styles

Starting numbers. A project's own budgets win.

| Style | Shape | Surface | Light | Breaks it |
|---|---|---|---|---|
| Realistic | True dimensions, edges that catch light, 1 to 3 mm bevels on small manufactured parts | Measured PBR values, wear where hands and weather reach | Motivated sources, HDRI plus shaped keys | Pure black or white albedo, uniform roughness, guessed scale |
| Stylised, cartoon | Circle reads friendly, square stable, triangle dangerous. Taper everything, push 1 or 2 proportions | Colour blocks, 3 to 5 colours, detail in shapes | Clear key, coloured shadows | Photo noise, realistic micro detail |
| Hand-painted | Chunky forms, soft bevels | Light and warm-cool shifts painted into albedo, roughness nearly constant | Soft and simple, since the paint carries form | Photo textures, strong normal maps |
| Anime, cel | Clean curves, hair as masses, few folds | 2 to 3 flat tones per material, hard highlight shapes | One key drives the bands | Soft global light, noisy normals |
| Comic, manga | Strong contour, heroic angles | Comic: flat colour plus ink. Manga: 3 to 5 greys, solid black anchors, tone patterns in mid-greys only | Hard key, large black areas | Tone patterns across faces |
| Painterly | Lost and found edges | Watercolour: light washes, darker edges, paper grain. Oil: rich colour, visible strokes, dark transparent shadows | Soft terminator, warm against cool | Sharp specular |
| Vector, minimalist | Few shapes, deliberate empty space | 1 to 3 flat materials | Shadow as a graphic shape, or none | Gradients, greebles |
| Chibi | 2 to 4 heads tall, neck hidden, chunky hands | Simple, few seams | Soft | Realistic hands and joints |
| Clay, paper, felt | Clay: soft, slightly uneven. Paper: planar, visible thickness and tabs | Fingerprints, fibres, stitches at true scale | Small physical set, shallow focus | Perfect CAD edges |
| Voxel | Everything on one declared grid (such as 0.1 m), limbs at least 1 voxel | 16 to 32 colour palette | Simple key, ambient occlusion | Rotated or fractional cubes, smooth shading |
| Isometric | Strong tops and two visible sides, footprint in whole tiles | Side planes separated by value | Same sun for the whole set | Detail on hidden sides, mixed cameras |
| Frutiger Aero | Rounded glossy forms, bubbles | Clean gloss, fresh green and blue | Bright sky reflections | Grime |
| Synthwave, vaporwave | Grid, simple solids. Vaporwave adds classical busts and palms | Synthwave: black chrome, magenta and orange. Vaporwave: pastel pink and cyan | Horizon glow, neon edges | Neutral daylight |

## Retro hardware looks

| Look | Triangles per prop / character | Textures | Signature |
|---|---|---|---|
| PS1 | 50 to 400 / 300 to 800 | 32 to 256 px, unfiltered, 16 or 256 colours | Vertex snapping, affine warp, no perspective correction, dithering, close fog |
| PS2 | 200 to 1,500 / 1,500 to 5,000 | 64 to 512 px, filtered | Vertex colour lighting, simple reflections, early bloom |
| PS3 generation | 1,000 to 10,000 / 10,000 to 30,000 | 512 to 2048 px | Normal maps, baked AO, heavy colour grade |
| Modern low-poly | 50 to 500 / 500 to 3,000 | None, vertex colour or one atlas | Flat shading, strong fog, clean silhouettes |
| 8-bit pixel | Texel-locked | 16 px tiles, about 16 colours a set, 3 or 4 per sprite | Hard outline, no gradients |
| 16-bit pixel | Texel-locked | 16 to 32 px tiles, 16 colours per palette | Dithered gradients, softer clusters |
| HD-2D | Real 3D set, pixel characters on cards | One texel density for all sprites | Shallow focus, warm key, depth fog |
| VHS, CRT | Any | Any | Soft detail, colour bleed to the right, tracking tears, slight roll. Apply after grading |

PS1 warping comes from the engine or a baked UV trick, not from low resolution alone. Snap vertices to the **screen** grid, which depends on the camera. Rounding object coordinates only makes a lumpy model.

## Realistic values

Use `blender-pbr-materials` for surface values. Quick scale checks: interior door 2.0 to 2.1 m, standing eye height 1.5 to 1.75 m, chair seat 0.45 m, stair riser 0.15 to 0.19 m, storey 2.7 to 3.5 m, car height 1.4 to 1.7 m.
