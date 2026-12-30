# Verified recipes for Blender 5.x

**Two looks for one asset:** use one file or scene per look. View transform, resolution, pixel filter, world and effects belong to the scene and overwrite each other.

Checked on 5.3.1. **Rendered** means a test render showed the result, in Cycles unless the entry names EEVEE.

## Glow

EEVEE has no Bloom switch (`scene.eevee.use_bloom` is gone since 4.2). Glow is a compositor Glare node, for both engines. The quickest route is the existing tool:

```bash
python .claude/skills/blender-core/scripts/run_in_blender.py --blend shot.blend --tool composite -- --apply --name Glow --bloom 0.3 --threshold 1 --save glow.blend
```

- Glare settings are input sockets: `glare.inputs["Type"].default_value = "Bloom"`. The default Type is Streaks.
- Only scene-linear values above the threshold glow. If nothing glows, the emitter is too dim or the wrong material was edited.
- Strong emission bleaches the colour. An emission strength of 12 turned a red-pink cube nearly white under AgX, with only its halo still coloured. Start near 2 to 4 and let bloom do the rest. The higher neon figures in `blender-weather-fx` are for signs that should burn out to white.
- Fog between lens and sign dims it: `strength = wanted / exp(-density × distance)`. At density 0.2 and 4.5 m only about 40 % arrives, enough to drop a sign below the threshold.
- In EEVEE a glowing mesh does not reliably light its surroundings. Add an area light of the same colour just in front of it.
- *Rendered in Cycles, except the EEVEE light note.*

## Fog

- **Do not use a World volume with a Sun or sky.** It is infinitely deep, so distant light never arrives. The same sunlit test scene had brightness 0.52 without fog, 0.00 with a World volume and 0.48 with a box.
- Put Volume Scatter in the **Volume** output of a box that encloses the scene and the camera. Clear the new material's nodes first: it already holds a Principled shader, which would leave the box opaque.
- Choose density from the distance at which things should vanish: `density = 3.9 / distance`. Fog that closes at 40 m needs about 0.1, a light haze over 400 m about 0.01.
- Positive anisotropy (0.3 to 0.7) brightens shafts when looking towards the light.
- `scene_mood` covers outdoor fog. For flat retro fog pass `--fog-height 0 --no-grade --keep-view`, since its presets add their own grade and glow.
- *Rendered.*

**Fog with a start and an end**, as old hardware and most games draw it, needs the Mist pass. Volume fog always begins at the lens.

```python
# fog-wall
def fog_wall(scene, layer, start, end, color):
    layer.use_pass_mist = True
    mist = scene.world.mist_settings
    mist.start, mist.depth, mist.falloff = start, end - start, "LINEAR"
    group = bpy.data.node_groups.new("Fog wall", "CompositorNodeTree")
    for way in ("INPUT", "OUTPUT"):
        group.interface.new_socket("Image", in_out=way, socket_type="NodeSocketColor")
    new, link = group.nodes.new, group.links.new
    source, result, passes = new("NodeGroupInput"), new("NodeGroupOutput"), new("CompositorNodeRLayers")
    passes.scene, passes.layer = scene, layer.name
    mix = new("ShaderNodeMix")
    mix.data_type = "RGBA"
    a, b = (next(s for s in mix.inputs if s.name == n and s.type == "RGBA") for n in "AB")
    b.default_value = (*color, 1)                      # linear RGB, same as the world colour
    link(passes.outputs["Mist"], mix.inputs[0])
    link(source.outputs[0], a)
    link(next(s for s in mix.outputs if s.type == "RGBA"), result.inputs[0])
    effect = scene.compositor_effects.new("Fog wall")  # 5.3. Add glow after it
    effect.node_group = group
    return effect
```

*Rendered.*

## Ink outline (inverted hull)

`toon_setup --outline` builds this. By hand, use Solidify with `offset = 1`, `use_flip_normals = True`, `use_rim = False` and a black emission material in its own slot, chosen with `material_offset`. Then hide the near side of the shell:

| Engine | Needed on the ink material |
|---|---|
| EEVEE | `use_backface_culling = True` and `use_backface_culling_shadow = True` (*rendered*) |
| Cycles | It ignores the culling switch. Mix in a Transparent BSDF with factor `max(Backfacing, 1 - Is Camera Ray)` (*rendered*) |

With culling off the object is a solid black shape. In Cycles, using Backfacing alone also came out black, because the shell still blocks light from reaching a lit surface. It is enough only when the surface under it is itself emissive, as in `toon_setup --lighting key`.

Line width in metres is `pixels wanted × metres per pixel`, where metres per pixel is the visible width at the subject divided by the render width. Set `use_even_offset = True`, or box corners get thin lines. A hull draws outlines, not creases inside one piece: make panels separate closed pieces, or use Line Art. `toon_setup` defaults to a dark purple-grey line, so pass `--outline-color 0 0 0` for black.

## Cel shading

- Shader to RGB works in EEVEE only. The Toon BSDF works in Cycles only. A normal-dot-light ramp into Emission works in both.
- Set the ramp to Constant interpolation, and the view transform to Standard so flat colours stay as chosen.
- Ambient world light shifts the band positions. Lower it before tuning thresholds.

## Smooth and sharp

`mesh.use_auto_smooth` and its angle no longer exist. Use `bpy.ops.object.shade_smooth_by_angle(angle=...)` to store sharp edges, or `shade_auto_smooth` for a live modifier. For faceted styles use `mesh.shade_flat()`. Weighted Normal's `keep_sharp` is on or off, not an angle.

## Retro pixels

```python
scene.render.resolution_x, scene.render.resolution_y = 320, 240
scene.render.filter_size = 0.01            # EEVEE. In Cycles: scene.cycles.pixel_filter_type = "BOX"
image_node.interpolation = "Closest"       # every Image Texture
```

Enlarge by whole numbers with nearest-neighbour sampling. Blender's percentage scale renders more pixels, it does not enlarge them. For low-resolution output pass `--percent 100` to `render_batch`, whose preview preset renders at half size. Use the Standard view transform. About 32 to 64 texels per metre suits PS1 props.

```python
# retro-code
def snap_to_screen(ob, camera, scene, grid=(320, 240)):
    """PS1 vertex wobble. Works on the mesh data, so use a copy, after the camera is final."""
    frame = camera.data.view_frame(scene=scene)
    near = -frame[0].z
    low = [min(v[i] for v in frame) for i in (0, 1)]
    high = [max(v[i] for v in frame) for i in (0, 1)]
    to_camera = camera.matrix_world.normalized().inverted() @ ob.matrix_world
    back = to_camera.inverted()
    for vertex in ob.data.vertices:
        p = to_camera @ vertex.co
        if p.z >= 0:
            continue                                   # behind the camera
        k = -p.z / near                                # perspective cameras only
        for i in (0, 1):
            step = (high[i] - low[i]) * k / grid[i]
            p[i] = low[i] * k + round((p[i] - low[i] * k) / step) * step
        vertex.co = back @ p
    ob.data.update()


def retro_finish(source, target, scale=4):
    """Ordered dither, 5 bits per channel, whole-number enlargement."""
    image = bpy.data.images.load(source, check_existing=False)
    w, h = image.size
    a = np.empty(w * h * 4, np.float32)
    image.pixels.foreach_get(a)
    a = np.rint(a.reshape(h, w, 4) * 255)
    dither = np.array([[-4, 0, -3, 1], [2, -2, 3, -1], [-3, 1, -4, 0], [3, -1, 2, -2]])
    tiled = np.tile(dither, (h // 4 + 1, w // 4 + 1))[:h, :w, None]
    five = np.clip(a[..., :3] + tiled, 0, 255).astype(np.int32) >> 3
    a[..., :3] = (five << 3) | (five >> 2)
    a = (a / 255).repeat(scale, 0).repeat(scale, 1).astype(np.float32)
    out = bpy.data.images.new("Retro", w * scale, h * scale, alpha=True)
    out.pixels.foreach_set(a.ravel())
    out.filepath_raw, out.file_format = target, "PNG"
    out.save()
```

Both functions need `import bpy` and `import numpy as np`. *Rendered.* Affine texture warp is not covered: bake it for a fixed camera or do it in the engine.

## Isometric cameras

Orthographic, Z rotation 45°, and the X rotation from this table. Elevation above the ground is 90° minus X.

| Kind | X rotation | Elevation | Ground edges on screen |
|---|---:|---:|---|
| True isometric | 54.736° | 35.264° | 30° |
| 2:1 pixel art ("dimetric") | 60° | 30° | 26.565°, 2 pixels across per 1 up |

The 30° in "isometric" is the angle on **screen**, not the camera rotation. Ortho scale is the visible width in metres on the longer image side. *Calculated with Blender's math types.*

## Light colour

Lights have `use_temperature` and `temperature` in kelvin. Candle about 1,850, tungsten 2,700 to 3,200, midday sun 5,500, overcast 6,500 to 7,500. Real moonlight is slightly **warmer** than sunlight, about 4,100. Blue moonlight is a film convention, so use it as a choice.

## Skin

There is no Subsurface Color input any more. Base Color sets it. Use Subsurface Weight, Radius (red largest) and Subsurface Scale in metres, a few millimetres at human size.
