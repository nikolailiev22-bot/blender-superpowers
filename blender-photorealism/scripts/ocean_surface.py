"""Build a physically scaled open-water surface out to the horizon, with waves, whitecaps and water shading set from one wind speed.

Wave height, tile size, whitecap coverage and surface slope follow published open-sea relations
(Pierson-Moskowitz, Monahan, Cox-Munk). Rerunning replaces only this tool's sea. Z = 0 is the mean
water level, so sink hulls to their waterline first. A moving ship can get a computed Kelvin wake, bow wave, spray and
propeller wash. No shore breakers or underwater view.
Usage:
  blender -b f.blend -P ocean_surface.py -- [--wind 8] [--wave-height M] [--heading 0] [--extent 600]
      [--resolution N] [--center X Y] [--color R G B] [--foam 1]
      [--swell 0.8] [--swell-length 120] [--swell-heading 20] [--objects Hull] [--contact 2.5]
      [--wake Hull --speed 9 --course 270] [--spray 1] [--seed 0] [--animate] [--save out.blend]
  blender -b f.blend -P ocean_surface.py -- --remove
  MCP: import ocean_surface as sea; print(sea.run(wind=10))
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY, FOAM, NEAR, HORIZON = "ocean_surface", "foam", "hull_distance", 20000.0
AHEAD, ASTERN, SIDE, STEP = 30.0, 470.0, 160.0, 0.5          # wake map in metres from the stem


def _clear():
    bx.clear_generated(KEY)
    for store in (bpy.data.node_groups, bpy.data.materials, bpy.data.images):      # groups hold materials, materials hold images
        for item in list(store):
            if bx.owns(item, KEY) and not item.users:
                store.remove(item)


def _evaluated(ob):
    mesh = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    co = np.empty(len(mesh.vertices) * 3, np.float64)
    mesh.vertices.foreach_get("co", co)
    normals = np.empty(len(mesh.polygons) * 3, np.float64)
    mesh.polygons.foreach_get("normal", normals)
    normals = normals.reshape(-1, 3)
    slope = float((normals[:, :2] ** 2 / np.maximum(normals[:, 2:], 0.1) ** 2).sum(1).mean())
    layer, foam = mesh.attributes.get(FOAM), None
    if layer:
        foam = np.empty(len(layer.data) * 4, np.float32)
        layer.data.foreach_get("color", foam)
        foam = foam.reshape(-1, 4)[:, 0]
    return co.reshape(-1, 3), slope, foam


def _frame(new, link, where, wake):
    """Map a world position to the wake image: u runs aft from ahead of the stem, v across the track."""
    rel = new("ShaderNodeVectorMath")
    rel.operation = "SUBTRACT"
    link(where, rel.inputs[0])
    rel.inputs[1].default_value = (*wake["stem"], 0)
    aft = wake["aft"]
    join = new("ShaderNodeCombineXYZ")
    for i, (axis, zero, size) in enumerate(((aft, AHEAD, AHEAD + ASTERN), ((-aft[1], aft[0]), SIDE, 2 * SIDE))):
        dot = new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        link(rel.outputs[0], dot.inputs[0])
        dot.inputs[1].default_value = (axis[0] / size, axis[1] / size, 0)
        add = new("ShaderNodeMath")
        link(dot.outputs["Value"], add.inputs[0])
        add.inputs[1].default_value = zero / size
        link(add.outputs[0], join.inputs[i])
    return join.outputs[0]


def _half_breadths(hull, stem, aft, length):
    """Half the waterline width of the hull at each step aft of the stem."""
    ev = hull.evaluated_get(bpy.context.evaluated_depsgraph_get())
    back, side = hull.matrix_world.inverted(), Vector((-aft[1], aft[0], 0))
    steps, half = np.arange(0, length, STEP), []
    for s in steps:
        p = Vector((stem[0] + aft[0] * s, stem[1] + aft[1] * s, 0.05))
        ok, hit, _, _ = ev.ray_cast(back @ (p + side * 200), back.to_3x3() @ -side)
        half.append(max((hull.matrix_world @ hit - p).dot(side), 0.0) if ok else 0.0)
    return steps, np.array(half)


def _wake(hull, speed, course, seed):
    """Wave height, foam and aerated water around a ship at steady speed, as one image.

    The far pattern is the linear Kelvin integral over wave directions for a bow and a stern source, which gives the
    19.5 degree wedge and the right wavelengths. The breaking bow wave and wash follow simple fitted shapes."""
    way = math.radians(course)
    aft = (-math.cos(way), -math.sin(way))
    pts = [hull.matrix_world @ v.co for v in hull.data.vertices]
    low = [p for p in pts if abs(p.z) < 0.6] or pts
    run_ = [p.x * aft[0] + p.y * aft[1] for p in low]
    across = [-p.x * aft[1] + p.y * aft[0] for p in low]
    s0, length, mid = min(run_), max(run_) - min(run_), (max(across) + min(across)) / 2
    stem = (aft[0] * s0 - aft[1] * mid, aft[1] * s0 + aft[0] * mid)
    steps, half = _half_breadths(hull, stem, aft, length)
    beam = 2 * float(half.max())
    if beam < 0.5:
        raise ValueError("the wake hull does not cross the water surface")
    x = np.arange(-AHEAD, ASTERN, STEP) + STEP / 2
    y = np.arange(0, SIDE, STEP) + STEP / 2
    X, Y = np.meshgrid(x, y)
    k0, eta = 9.81 / speed ** 2, np.zeros_like(X)
    theta = np.linspace(-1.35, 1.35, 260)
    for sign, start in ((1.0, 0.03 * length), (-0.7, 0.97 * length)):
        for a in theta:
            k = k0 / math.cos(a) ** 2
            path = (X - start) * math.cos(a) + Y * math.sin(a)
            size = math.exp(-(k * beam / 7) ** 2) / math.cos(a) ** 3
            eta += sign * size * np.sin(k * path) * (path > 0)
    b = np.interp(X, steps, half, left=0, right=0)
    gap = Y - b                                                # distance out from the plating
    rise = speed ** 2 / (2 * 9.81)
    open_ = np.clip(gap / 4, 0, 1) * np.clip(X / 25, 0, 1)
    eta *= 0.13 * rise / max(float(np.quantile(np.abs(eta[(X > length)]), 0.995)), 1e-9) * open_
    unit = min(max(length / 100, 0.2), 1.0)                    # small craft make smaller, tighter waves
    ahead = np.clip((X + unit) / (4 * unit), 0, 1)
    crest, wide = 0.4 * unit + 0.17 * X, 0.8 * unit + 0.055 * np.maximum(X, 0)
    high = min(0.36 * rise, 2.2) * ahead * np.exp(-np.maximum(X, 0) / (0.13 * length))
    eta += high * (np.exp(-((gap - crest) / wide) ** 2) + 0.6 * np.exp(-np.maximum(gap, 0) / (1.6 * unit)) * (X < length))
    eta -= 0.05 * rise * np.exp(-((X - 0.5 * length) / (0.25 * length)) ** 2) * np.exp(-np.maximum(gap, 0) / 12)
    pace = min(speed / 9.0, 1.4)
    # From a low camera a flat foam strip is thinner than a pixel, so the water also heaps up unevenly along the plating.
    rng = np.random.default_rng(seed + 11)
    lumps = np.zeros(len(x))
    for size, share in ((9.0, 0.5), (3.5, 0.35), (1.4, 0.25)):
        knots = np.arange(x[0], x[-1] + size, size)
        lumps += share * np.interp(x, knots, rng.uniform(-1, 1, len(knots)))
    heap = unit * min(0.18 * rise, 1.1) * np.clip(0.8 + 0.8 * lumps, 0.35, 1.6)
    eta += heap * np.exp(-np.maximum(gap, 0) / (0.8 * unit + 0.004 * np.maximum(X, 0))) * ahead * np.clip((length + 3 - X) / 4, 0, 1)
    roll = np.exp(-((gap - crest - 0.35 * wide) / (1.15 * wide)) ** 2) * ahead * np.exp(-np.maximum(X, 0) / (0.42 * length))
    skin = np.exp(-np.maximum(gap, 0) / (1.1 * unit + 0.03 * np.maximum(X, 0))) * ahead * (X < length + 6)
    past = np.maximum(X - 0.97 * length, 0)
    lane = 0.42 * beam + 0.05 * past
    wash = 1 / (1 + np.exp((Y - lane) / (0.8 + 0.02 * past))) * np.clip(past / 4, 0, 1)
    eta += 0.16 * rise * wash * np.exp(-past / 25) * np.cos(past * k0)
    edges = np.exp(-((Y - lane) / (1.5 + 0.03 * past)) ** 2) * np.clip(past / 4, 0, 1)
    foam = np.maximum.reduce([roll, skin, wash * (0.18 + 0.85 * np.exp(-past / 80)), edges * 0.75 * np.exp(-past / 170)]) * min(pace, 1.1)
    air = np.maximum(wash * np.exp(-past / 260), 0.7 * np.maximum(roll, skin))
    fade = np.clip((SIDE - Y) / 40, 0, 1) * np.clip((ASTERN - X) / 80, 0, 1) * np.clip((X + AHEAD) / 10, 0, 1)
    half_map = np.stack([eta * fade, foam * fade, air * fade, np.ones_like(X)], -1)
    whole = np.concatenate([half_map[::-1], half_map]).astype(np.float32)
    image = bx.tag(bpy.data.images.new("Sea wake", whole.shape[1], whole.shape[0], alpha=True, float_buffer=True), KEY)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(whole.ravel())
    image.pack()
    return {"image": image, "stem": stem, "aft": aft, "length": length, "beam": beam, "steps": steps, "half": half,
            "bow_wave": float(high.max())}


def _spray(wake, amount, seed):
    """Droplets thrown up along the bow wave, as render points below a pixel at ship distance, which blend into mist."""
    rng = np.random.default_rng(seed)
    n = int(250000 * amount)
    clumps = 110
    cs, ct = rng.exponential(0.06 * wake["length"], clumps), rng.uniform(0.05, 0.9, clumps)
    which, side = rng.integers(0, clumps, n), rng.choice((-1.0, 1.0), clumps)
    s = np.clip(cs[which] + rng.normal(0, 0.9, n), 0, 0.4 * wake["length"])
    power = np.exp(-s / (0.13 * wake["length"])) * rng.uniform(0.3, 1.0, clumps)[which]
    vz, t = 5.0 * math.sqrt(max(wake["bow_wave"], 0.1)) * power, ct[which] * 1.1 * power
    out = np.interp(s, wake["steps"], wake["half"]) + 0.5 + 0.17 * s + rng.gamma(1.6, 0.35, n) * (0.4 + power) + 1.2 * t
    z = wake["bow_wave"] * power + np.maximum(vz * t - 4.905 * t * t, 0) + rng.normal(0, 0.22, n) * (0.3 + power)
    aft, y = wake["aft"], out * side[which]
    s = s + t * 1.5
    px = wake["stem"][0] + aft[0] * s - aft[1] * y
    py = wake["stem"][1] + aft[1] * s + aft[0] * y
    keep = z > 0.1
    mesh = bpy.data.meshes.new("Sea spray")
    mesh.from_pydata(np.stack([px, py, z], -1)[keep].tolist(), [], [])
    size = mesh.attributes.new("drop", "FLOAT", "POINT")
    size.data.foreach_set("value", np.clip(rng.lognormal(math.log(0.0045), 0.5, n), 0.0015, 0.014)[keep].astype(np.float32))
    mat = bx.tag(bpy.data.materials.new("Sea spray"), KEY)
    mesh.materials.append(mat)
    body = mat.node_tree.nodes["Principled BSDF"]
    body.inputs["Base Color"].default_value, body.inputs["Roughness"].default_value = (0.8, 0.83, 0.85, 1), 0.5
    group = bx.tag(bpy.data.node_groups.new("Sea spray", "GeometryNodeTree"), KEY)
    for way in ("INPUT", "OUTPUT"):
        group.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = group.nodes.new, group.links.new
    drops, paint, name = new("GeometryNodeMeshToPoints"), new("GeometryNodeSetMaterial"), new("GeometryNodeInputNamedAttribute")
    name.data_type, name.inputs["Name"].default_value = "FLOAT", "drop"
    link(new("NodeGroupInput").outputs[0], drops.inputs[0])
    link(name.outputs[0], drops.inputs["Radius"])
    link(drops.outputs[0], paint.inputs[0])
    paint.inputs["Material"].default_value = mat
    link(paint.outputs[0], new("NodeGroupOutput").inputs[0])
    return mesh, group


def _water(color, tilt, ripple, foam_at, cell, contact=0.0, wake=None, wind_way=0.0, reach=3700.0):
    mat = bx.tag(bpy.data.materials.new("Sea water"), KEY)
    tree, new, link = mat.node_tree, mat.node_tree.nodes.new, mat.node_tree.links.new
    tree.nodes.clear()

    def math_(op, a, b=0.0, c=0.0):
        n = new("ShaderNodeMath")
        n.operation = op
        for s, v in zip(n.inputs, (a, b, c)):
            if isinstance(v, bpy.types.NodeSocket):
                link(v, s)
            else:
                s.default_value = v
        return n.outputs[0]

    def ramp(v, a, b, lo=0.0, hi=1.0):
        n = new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        link(v, n.inputs[0])
        for s, x in zip(list(n.inputs)[1:5], (a, b, lo, hi)):
            s.default_value = x
        return n.outputs[0]

    def noise(size, detail, w, stretch=1.0, turned=0.0):
        """Blobs of about `size` metres. stretch > 1 makes them longer across the wind, below 1 along it."""
        n = new("ShaderNodeTexNoise")
        n.noise_dimensions = "4D"
        turn = new("ShaderNodeMapping")
        turn.vector_type = "TEXTURE"
        turn.inputs["Rotation"].default_value = (0, 0, wind_way + turned)
        turn.inputs["Scale"].default_value = (1, stretch, 1)
        link(where, turn.inputs["Vector"])
        link(turn.outputs[0], n.inputs["Vector"])
        for k, v in (("Scale", 0.5 / size), ("Detail", detail), ("Roughness", 0.6), ("W", w)):
            n.inputs[k].default_value = v
        return n.outputs["Factor"]

    where = new("ShaderNodeNewGeometry").outputs["Position"]
    away = new("ShaderNodeCameraData").outputs["View Distance"]
    out, body = new("ShaderNodeOutputMaterial"), new("ShaderNodeBsdfPrincipled")
    link(body.outputs[0], out.inputs["Surface"])
    body.inputs["Base Color"].default_value = (*color, 1)
    body.inputs["IOR"].default_value = 1.333
    # Distant ripples are smaller than a pixel. Only faces turned toward the viewer are seen at a low angle, so
    # lean the normal that way. 0.85 of the wave slope with roughness 0.25 matched fine wave geometry at 1 km.
    # Close up, wind streaks move the base roughness between 0.02 and 0.05.
    streaks = noise(9.0, 4, 13.0, 0.12)
    link(math_("MAXIMUM", ramp(streaks, 0.35, 0.65, 0.02, 0.05), ramp(away, 60, 600, 0.02, 0.25)), body.inputs["Roughness"])
    shape = new("ShaderNodeNewGeometry")
    lean, up, unit = (new("ShaderNodeVectorMath") for _ in range(3))
    lean.operation, unit.operation = "SCALE", "NORMALIZE"
    link(shape.outputs["Incoming"], lean.inputs[0])
    gusts = ramp(noise(180.0, 4, 11.0), 0.3, 0.7, 0.65 * tilt, 1.05 * tilt)
    link(math_("MULTIPLY", gusts, ramp(away, 60, 500)), lean.inputs["Scale"])
    link(lean.outputs[0], up.inputs[0])
    link(shape.outputs["Normal"], up.inputs[1])
    link(up.outputs[0], unit.inputs[0])
    normal = unit.outputs[0]
    # Chop below the mesh size, then wavelets, ripples and capillaries. Each fades out as it nears one pixel.
    puffs = ramp(noise(35.0, 3, 21.0, 0.4), 0.3, 0.7, 0.55, 1.25)
    for size, share, w in ((cell * 2.2, 0.55, 0.0), (cell * 0.8, 0.5, 7.0), (cell * 0.28, 0.55, 9.0), (cell * 0.09, 0.45, 17.0)):
        bump = new("ShaderNodeBump")
        link(math_("MULTIPLY", puffs, ripple * size * share), bump.inputs["Distance"])
        link(ramp(away, 0.12 * reach * size, 0.6 * reach * size, 1.0, 0.0), bump.inputs["Strength"])
        link(noise(size, 2, w, 1.7, 0.45 if w in (0.0, 9.0) else -0.4), bump.inputs["Height"])
        link(normal, bump.inputs["Normal"])
        normal = bump.outputs["Normal"]
    link(normal, body.inputs["Normal"])
    covers = []
    if foam_at is not None:
        layer = new("ShaderNodeAttribute")
        layer.attribute_name = FOAM
        crest = ramp(layer.outputs["Fac"], foam_at[0], foam_at[1])
        lace = ramp(noise(cell * 0.6, 8, 3.0), 0.42, 0.6)
        covers.append(math_("MULTIPLY", crest, math_("MULTIPLY_ADD", lace, 0.75, 0.25)))
    if contact:
        layer = new("ShaderNodeAttribute")
        layer.attribute_name = NEAR
        close = ramp(layer.outputs["Fac"], contact, 0.0)
        lace = noise(contact * 0.35, 8, 5.0)
        # The band breaks up with distance from the hull: solid at the plating, threads further out.
        covers.append(ramp(math_("ADD", lace, math_("MULTIPLY", close, 0.75)), 0.72, 0.95, 0.0, 0.9))
    if wake:
        chart = new("ShaderNodeTexImage")
        chart.image, chart.extension, chart.interpolation = wake["image"], "CLIP", "Cubic"
        link(_frame(new, link, where, wake), chart.inputs["Vector"])
        part = new("ShaderNodeSeparateColor")
        link(chart.outputs["Color"], part.inputs[0])
        # Dense foam where it is made, then lace and torn threads as it ages.
        torn = wind_way
        wind_way = math.atan2(wake["aft"][1], wake["aft"][0])      # foam lanes are drawn out along the track
        lace = math_("ADD", math_("MULTIPLY", noise(1.6, 8, 31.0, 0.3), 0.55), math_("MULTIPLY", noise(0.4, 6, 33.0, 0.7), 0.45))
        wind_way = torn
        covers.append(ramp(math_("MULTIPLY_ADD", part.outputs[1], 0.62, lace), 0.72, 0.96, 0.0, 0.97))
        tint = new("ShaderNodeMix")                               # bubbles under the surface turn the water pale green
        tint.data_type = "RGBA"
        link(math_("MULTIPLY", part.outputs[2], 0.55), tint.inputs[0])
        tint.inputs[6].default_value, tint.inputs[7].default_value = (*color, 1), (0.055, 0.15, 0.16, 1)
        link(tint.outputs[2], body.inputs["Base Color"])
    if covers:
        cover = covers[0]
        for other in covers[1:]:
            cover = math_("MAXIMUM", cover, other)
        white = new("ShaderNodeBsdfPrincipled")
        white.inputs["Base Color"].default_value = (0.76, 0.79, 0.80, 1)
        white.inputs["Roughness"].default_value = 0.8
        froth = new("ShaderNodeBump")                             # heaped bubbles, not a flat sticker
        link(math_("MULTIPLY", cover, math_("ADD", noise(0.7, 5, 41.0), 0.5)), froth.inputs["Height"])
        froth.inputs["Distance"].default_value = 0.35
        link(normal, froth.inputs["Normal"])
        link(froth.outputs[0], white.inputs["Normal"])
        mix = new("ShaderNodeMixShader")
        link(cover, mix.inputs[0])
        link(body.outputs[0], mix.inputs[1])
        link(white.outputs[0], mix.inputs[2])
        link(mix.outputs[0], out.inputs["Surface"])
    return mat


def run(wind=8.0, wave_height=None, heading=0.0, extent=600.0, resolution=None, center=(0.0, 0.0),
        color=(0.006, 0.022, 0.030), foam=1.0, objects=None, contact=2.5, swell=0.0, swell_length=120.0,
        swell_heading=None, wake=None, speed=9.0, course=270.0, spray=1.0, seed=0,
        animate=False, remove=False):
    bx.object_mode()
    scene = bpy.context.scene
    if remove:
        names = [o.name for o in scene.objects if bx.owns(o, KEY)]
        _clear()
        return {"ok": True, "removed": names}
    numbers = [wind, heading, extent, *center, *color, foam, swell, swell_length, swell_heading or 0, speed, course, spray, *([wave_height] if wave_height is not None else [])]
    if not all(math.isfinite(v) for v in numbers):
        raise ValueError("all values must be finite")
    if not 1 <= wind <= 30 or not 4 <= (resolution or 16) <= 32 or not 10 <= extent <= 5000 or not 0 <= foam <= 5:
        raise ValueError("need wind 1-30 m/s, resolution 4-32, extent 10-5000 m, foam 0-5")
    if wave_height is not None and not 0.01 <= wave_height <= 20:
        raise ValueError("--wave-height is the significant height in metres, 0.01-20")
    if abs(scene.unit_settings.scale_length - 1) > 1e-6:
        raise ValueError("needs a scene where 1 unit is 1 metre")
    hulls = [bx.resolve_object(n) for n in ([objects] if isinstance(objects, str) else objects or [])]
    if any(o.type != "MESH" for o in hulls) or not 0 < contact <= 50:
        raise ValueError("--objects must be meshes and --contact 0-50 m")
    if not 0 <= swell <= 8 or not 30 <= swell_length <= 400 or not 1 <= speed <= 25 or not 0 <= spray <= 5:
        raise ValueError("need swell 0-8 m, swell length 30-400 m, speed 1-25 m/s, spray 0-5")
    ship = bx.resolve_object(wake) if wake else None
    if ship and ship.type != "MESH":
        raise ValueError("--wake must be a mesh hull")
    _clear()
    trail = _wake(ship, speed, course, seed) if ship else None
    target = wave_height if wave_height is not None else 0.0214 * wind ** 2
    peak = 0.833 * wind ** 2                                  # length of the longest common waves
    tile = float(min(max(3 * peak, 60.0), 600.0))
    repeat = max(1, math.ceil(2 * extent / tile))
    if repeat % 2 == 0:
        repeat += 1
    if resolution is None:                                    # about 2.5 million faces at most
        resolution = int(min(max(math.sqrt(1580 / repeat), 6), 20))
    if (resolution ** 2 * repeat) ** 2 > 6_000_000:
        raise ValueError(f"{repeat}x{repeat} tiles at resolution {resolution} is over 6 million faces. "
                         "Lower --extent or --resolution")

    def add(name, mesh):
        ob = bx.tag(bpy.data.objects.new(name, mesh), KEY)
        scene.collection.objects.link(ob)
        ob.location = (*center, 0)
        return ob

    mesh = bpy.data.meshes.new("Sea")
    mesh.from_pydata([(0, 0, 0)], [], [])
    sea = add("Sea", mesh)
    mod = sea.modifiers.new("Ocean", "OCEAN")
    mod.geometry_mode, mod.spectrum, mod.random_seed = "GENERATE", "PIERSON_MOSKOWITZ", seed
    mod.spatial_size, mod.resolution, mod.viewport_resolution = round(tile), resolution, resolution
    tile = float(mod.spatial_size)
    mod.wind_velocity, mod.wave_direction = wind, math.radians(heading)
    mod.wave_alignment, mod.choppiness, mod.depth = 0.3, 1.0, 200
    mod.use_foam, mod.foam_layer_name, mod.foam_coverage = foam > 0, FOAM, 0.0
    co, _, _ = _evaluated(sea)
    height = 4 * float(co[:, 2].std())
    if height < 1e-6:
        raise RuntimeError("the ocean modifier produced a flat surface")
    mod.wave_scale = target / height
    limit = None
    if foam > 0:
        mod.foam_coverage = 1.0
    co, slope, layer = _evaluated(sea)
    height = 4 * float(co[:, 2].std())
    whitecaps = min(3.84e-6 * wind ** 3.41 * foam, 0.3)
    if layer is not None and float(np.ptp(layer)) > 0:
        # The lace pattern hides roughly half of the crest mask, so select about twice the wanted area.
        a, b = np.quantile(layer, [1 - min(3.0 * whitecaps, 0.6), 1 - min(0.8 * whitecaps, 0.4)])
        limit = (float(a), float(max(b, a + 1e-3)))
    surface = 0.003 + 0.00512 * wind                          # mean square slope of a real sea
    missing = max(surface - slope, 0.002)
    cell = tile / resolution ** 2
    ripple = 6.0 * math.sqrt(missing)                         # measured: gives the shaded surface the slopes of a real sea
    lens = scene.camera.data.lens / scene.camera.data.sensor_width if scene.camera and scene.camera.type == "CAMERA" else 1.4
    reach = lens * scene.render.resolution_x * scene.render.resolution_percentage / 100     # pixels per radian
    look = dict(wind_way=math.radians(heading), reach=reach)
    mat = _water(color, math.sqrt(missing), ripple, limit, cell, contact if hulls and foam else 0.0, trail, **look)
    mod.repeat_x = mod.repeat_y = repeat
    half = tile * repeat / 2
    sea.location = (center[0] - half + tile / 2, center[1] - half + tile / 2, 0)
    mesh.materials.append(mat)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    smooth = sea.modifiers.new("Smooth", "NODES")
    smooth.node_group = _finish_group(hulls, sea.location.copy(), trail, swell, swell_length,
                                       heading if swell_heading is None else swell_heading, half, center, animate, seed)

    # A frame of flat water from the waves to the horizon, tucked just under the wave tiles.
    q, h, z = half * 0.985, HORIZON, -0.25 * target
    far = bpy.data.meshes.new("Sea far")
    ring = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    far.from_pydata([(x * q, y * q, z) for x, y in ring] + [(x * h, y * h, z) for x, y in ring], [],
                    [(i, i + 4, (i + 1) % 4 + 4, (i + 1) % 4) for i in range(4)])
    if far.polygons[0].normal.z < 0:
        far.flip_normals()
    far.materials.append(_water(color, math.sqrt(surface), ripple, None, cell, **look))
    add("Sea far", far)
    if trail and spray and foam:
        drops, group = _spray(trail, spray, seed)
        mist = bx.tag(bpy.data.objects.new("Sea spray", drops), KEY)
        scene.collection.objects.link(mist)
        mist.modifiers.new("Drops", "NODES").node_group = group
    if animate:
        fps = scene.render.fps / scene.render.fps_base
        for frame in (scene.frame_start, scene.frame_end):
            mod.time = 1 + (frame - scene.frame_start) / fps
            mod.keyframe_insert("time", frame=frame)
        for layer_ in sea.animation_data.action.layers:
            for strip in layer_.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:
                            key.interpolation = "LINEAR"
    warnings = []
    cam = scene.camera
    if cam and cam.data.clip_end < HORIZON:
        warnings.append(f"camera clip_end is {cam.data.clip_end:g} m, so the horizon is cut. Use 30000")
    if cam and cam.matrix_world.translation.z > 150:
        warnings.append("from high up the wave tiles visibly repeat: raise --extent or add haze")
    if wave_height is not None and not 0.3 < wave_height / (0.0214 * wind ** 2) < 1.5:
        warnings.append("wave height does not fit this wind: fine for sheltered water or old swell only")
    result = {"ok": True, "objects": [o.name for o in scene.objects if bx.owns(o, KEY)], "wind": wind, "significant_height_m": round(height, 3),
              "crest_m": round(float(co[:, 2].max()), 2), "peak_wavelength_m": round(peak, 1), "tile_m": tile,
              "tiles": repeat, "cell_m": round(cell, 2), "faces": (resolution ** 2 * repeat) ** 2,
              "whitecap_share": round(whitecaps, 4)}
    if trail:
        result["wake"] = {"waterline_m": round(trail["length"], 1), "bow_wave_m": round(trail["bow_wave"], 2),
                          "wavelength_m": round(2 * math.pi * speed ** 2 / 9.81, 1)}
        if animate:
            warnings.append("the wake moves with the ship: keep the hull still and move the world, or render stills")
    if warnings:
        result["warnings"] = warnings
    return result


def _finish_group(hulls, origin, wake, swell, swell_length, swell_heading, half, center, animate, seed):
    """Smooth shading, plus the distance to each floating object as an attribute for its foam line."""
    group = bx.tag(bpy.data.node_groups.new("Sea finish", "GeometryNodeTree"), KEY)
    for way in ("INPUT", "OUTPUT"):
        group.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = group.nodes.new, group.links.new
    smooth = new("GeometryNodeSetShadeSmooth")
    link(new("NodeGroupInput").outputs[0], smooth.inputs[0])
    shape = smooth.outputs[0]
    if swell or wake:
        place = new("ShaderNodeVectorMath")
        link(new("GeometryNodeInputPosition").outputs[0], place.inputs[0])
        place.inputs[1].default_value = origin

        def math_(op, a, b=0.0, c=0.0):
            n = new("ShaderNodeMath")
            n.operation = op
            for s, v in zip(n.inputs, (a, b, c)):
                if isinstance(v, bpy.types.NodeSocket):
                    link(v, s)
                else:
                    s.default_value = v
            return n.outputs[0]

        def dot(v):
            n = new("ShaderNodeVectorMath")
            n.operation = "DOT_PRODUCT"
            link(place.outputs[0], n.inputs[0])
            n.inputs[1].default_value = v
            return n.outputs["Value"]
        lift = 0.0
        rng = np.random.default_rng(seed + 5)
        if swell:                                             # a few long waves close in length give natural groups
            now = new("GeometryNodeInputSceneTime").outputs["Seconds"] if animate else 0.0
            shares = np.array([0.35, 0.9, 1.0, 0.7, 0.4])
            for share, longer in zip(shares * swell / (4 * math.sqrt(float((shares ** 2).sum()) / 2)), (1.35, 1.12, 1.0, 0.86, 0.7)):
                k = 2 * math.pi / (swell_length * longer)
                way = math.radians(swell_heading + rng.normal(0, 9))
                phase = math_("ADD", dot((k * math.cos(way), k * math.sin(way), 0)), math_("MULTIPLY_ADD", now, -math.sqrt(9.81 * k), rng.uniform(0, 6.28)))
                lift = math_("MULTIPLY_ADD", math_("SINE", phase), float(share), lift)
            gap = new("ShaderNodeVectorMath")
            gap.operation = "DISTANCE"
            link(place.outputs[0], gap.inputs[0])
            gap.inputs[1].default_value = (*center, 0)
            lift = math_("MULTIPLY", lift, math_("MINIMUM", math_("MAXIMUM", math_("DIVIDE", math_("SUBTRACT", half, gap.outputs["Value"]), 0.25 * half), 0.0), 1.0))
        if wake:
            chart = new("GeometryNodeImageTexture")
            chart.extension, chart.interpolation = "CLIP", "Cubic"
            chart.inputs["Image"].default_value = wake["image"]
            link(_frame(new, link, place.outputs[0], wake), chart.inputs["Vector"])
            part = new("FunctionNodeSeparateColor")
            link(chart.outputs["Color"], part.inputs[0])
            lift = math_("ADD", lift, part.outputs[0])
        up = new("ShaderNodeCombineXYZ")
        link(lift, up.inputs[2])
        move = new("GeometryNodeSetPosition")
        link(shape, move.inputs["Geometry"])
        link(up.outputs[0], move.inputs["Offset"])
        shape = move.outputs[0]
    if hulls:
        join = new("GeometryNodeJoinGeometry")
        for ob in hulls:
            info = new("GeometryNodeObjectInfo")
            info.transform_space = "RELATIVE"
            info.inputs["Object"].default_value = ob
            link(info.outputs["Geometry"], join.inputs[0])
        near = new("GeometryNodeProximity")
        link(join.outputs[0], near.inputs[0])
        store = new("GeometryNodeStoreNamedAttribute")
        store.inputs["Name"].default_value = NEAR
        link(shape, store.inputs["Geometry"])
        link(near.outputs["Distance"], next(s for s in store.inputs if s.name == "Value" and s.enabled))
        shape = store.outputs[0]
    link(shape, new("NodeGroupOutput").inputs[0])
    return group


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--wind", type=float, default=8.0, help="m/s at 10 m. 3 calm, 8 fresh, 14 rough, 20 gale")
    p.add_argument("--wave-height", type=float, default=None, help="significant height in metres (default: from wind)")
    p.add_argument("--heading", type=float, default=0.0, help="wave travel direction, degrees from +X")
    p.add_argument("--extent", type=float, default=600.0, help="metres of real waves around the center")
    p.add_argument("--resolution", type=int, default=None, help="4-32, cells per tile side = its square (default: fits the extent)")
    p.add_argument("--center", type=float, nargs=2, default=(0.0, 0.0))
    p.add_argument("--color", type=float, nargs=3, default=(0.006, 0.022, 0.030), help="linear RGB of the water body")
    p.add_argument("--foam", type=float, default=1.0, help="multiplier on natural whitecap cover, 0 for none")
    p.add_argument("--objects", nargs="+", default=None, help="hulls, piles or rocks that get a foam line")
    p.add_argument("--contact", type=float, default=2.5, help="width of that foam line in metres")
    p.add_argument("--swell", type=float, default=0.0, help="significant height of long swell under the wind sea, metres")
    p.add_argument("--swell-length", type=float, default=120.0, help="metres")
    p.add_argument("--swell-heading", type=float, default=None, help="degrees (default: same as the wind sea)")
    p.add_argument("--wake", default=None, help="hull object that leaves a wake, bow wave and foam")
    p.add_argument("--speed", type=float, default=9.0, help="ship speed in m/s. 9 is about 17 knots")
    p.add_argument("--course", type=float, default=270.0, help="direction of travel, degrees from +X. 270 is -Y")
    p.add_argument("--spray", type=float, default=1.0, help="amount of bow spray, 0 for none")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--animate", action="store_true", help="key wave time across the frame range")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
