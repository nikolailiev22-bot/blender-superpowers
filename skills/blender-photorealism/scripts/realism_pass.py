"""Reversible close-up realism layer for hard-surface and low-poly models: rounded-edge shading,
fine relief, plate waviness, uneven roughness and tone, run-off streaks, dirt at the foot and in corners,
and for steel structures welded plates, dished panels between ribs, repainted plates, a wet band and soot.

Sizes are metres in object space, so apply object scale first. Needs no UVs and no dense mesh, unlike
smart_material. One RP_Layers group goes in front of each Principled BSDF. Edge rounding uses the
Cycles-only Bevel node. Bake the result with blender-texture-baking before exporting to an engine.
Usage:
  blender -b f.blend -P realism_pass.py -- --objects Hull [--edge-radius 0.02] [--grain 0.0005]
      [--grain-size 0.02] [--warp 0.004] [--warp-size 2] [--breakup 0.12] [--tone 0.12]
      [--patch-size 3] [--streaks 0.3] [--streak-width 0.25] [--foot 0.4] [--foot-height 1.0]
      [--cavity 0.4] [--cavity-distance 0.3] [--streak-color R G B] [--dirt-color R G B] [--save out.blend]
      steel: [--rib-depth 0.006] [--rib-spacing 0.75] [--plate 6 2.4] [--seams 0.5] [--repaint 0.4]
      [--rough-range 0.25 0.65] [--wet 1] [--wet-level 0] [--wet-height 1.3] [--soot X Y Z [X Y Z]] [--soot-size 4]
  blender -b f.blend -P realism_pass.py -- --objects Hull --remove
  MCP: import realism_pass as rp; print(rp.run(objects=["Hull"], edge_radius=0.02))
"""
import json
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

GROUP, TAG, KEY = "RP_Layers", "RP_", "rp_layers"
WRAPPED = ("Base Color", "Roughness", "Normal")
FLOATS = ("Grain", "Grain Size", "Warp", "Warp Size", "Breakup", "Tone", "Patch Size", "Streaks",
          "Streak Width", "Foot", "Foot Height", "Cavity", "Cavity Distance", "Rib Depth", "Rib Spacing",
          "Plate Length", "Plate Height", "Seams", "Repaint", "Rough Low", "Rough High", "Rough Range",
          "Wet", "Wet Level", "Wet Height", "Soot Size")
POINTS = ("Soot A", "Soot B")
COLORS = ("Streak Color", "Dirt Color")


def _lin(c):
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c[:3]) + (1.0,)


class _G:
    def __init__(self, tree):
        self.tree = tree

    def put(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def node(self, kind, **props):
        n = self.tree.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)):
            self.put(n.inputs[i], v)
        return n.outputs[0]

    def ramp(self, v, a, b, lo=0.0, hi=1.0):
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        for i, x in enumerate((v, a, b, lo, hi)):
            self.put(n.inputs[i], x)
        return n.outputs[0]

    def noise(self, vector, size, detail, rough=0.55, seed=0.0):
        """Noise whose main blobs are about `size` metres across."""
        n = self.node("ShaderNodeTexNoise", noise_dimensions="4D")
        self.put(n.inputs["Vector"], vector)
        self.put(n.inputs["Scale"], self.math("DIVIDE", 0.5, self.math("MAXIMUM", size, 1e-5)))
        for k, v in (("W", seed), ("Detail", detail), ("Roughness", rough)):
            n.inputs[k].default_value = v
        return n.outputs["Factor"]

    def mix(self, factor, a, b):
        n = self.node("ShaderNodeMix", data_type="RGBA")
        for i, v in ((0, factor), (6, a), (7, b)):
            self.put(n.inputs[i], v)
        return n.outputs[2]

    def bump(self, height, distance, normal):
        n = self.node("ShaderNodeBump")
        n.inputs["Strength"].default_value = 1.0
        for k, v in (("Distance", distance), ("Height", height), ("Normal", normal)):
            self.put(n.inputs[k], v)
        return n.outputs["Normal"]


def _group():
    old = next((g for g in bpy.data.node_groups if bx.owns(g, KEY)), None)
    if old:
        return old
    ng = bx.tag(bpy.data.node_groups.new(GROUP, "ShaderNodeTree"), KEY)
    face = ng.interface
    for name in WRAPPED:
        kind = {"Base Color": "NodeSocketColor", "Roughness": "NodeSocketFloat", "Normal": "NodeSocketVector"}[name]
        face.new_socket(name, in_out="INPUT", socket_type=kind)
        face.new_socket(name, in_out="OUTPUT", socket_type=kind)
    for name in FLOATS:
        face.new_socket(name, in_out="INPUT", socket_type="NodeSocketFloat")
    for name in COLORS:
        face.new_socket(name, in_out="INPUT", socket_type="NodeSocketColor")
    for name in POINTS:
        face.new_socket(name, in_out="INPUT", socket_type="NodeSocketVector")
    g = _G(ng)
    i, o = g.node("NodeGroupInput").outputs, g.node("NodeGroupOutput").inputs
    here = g.node("ShaderNodeTexCoord").outputs["Object"]
    xyz = g.node("ShaderNodeSeparateXYZ")
    g.put(xyz.inputs[0], here)
    facing = g.node("ShaderNodeSeparateXYZ")
    g.put(facing.inputs[0], g.node("ShaderNodeNewGeometry").outputs["True Normal"])
    upright = g.ramp(g.math("ABSOLUTE", facing.outputs[2]), 0.75, 0.25)
    patch = g.noise(here, i["Patch Size"], 5, seed=1)
    fine = g.noise(here, g.math("MULTIPLY", i["Patch Size"], 0.12), 6, 0.65, seed=2)
    uneven = g.math("ADD", g.math("SUBTRACT", patch, 0.5), g.math("MULTIPLY", g.math("SUBTRACT", fine, 0.5), 0.6))

    # Welded plates in brick order. `along` runs horizontally on whichever way the wall faces.
    sideways = g.math("GREATER_THAN", g.math("ABSOLUTE", facing.outputs[1]), g.math("ABSOLUTE", facing.outputs[0]))
    along = g.math("MULTIPLY_ADD", g.math("SUBTRACT", xyz.outputs[0], xyz.outputs[1]), sideways, xyz.outputs[1])
    tall, long_ = g.math("MAXIMUM", i["Plate Height"], 1e-3), g.math("MAXIMUM", i["Plate Length"], 1e-3)
    rows = g.math("DIVIDE", xyz.outputs[2], tall)
    row = g.math("FLOOR", rows)
    cols = g.math("MULTIPLY_ADD", row, 0.37, g.math("DIVIDE", along, long_))
    ribs = g.math("DIVIDE", along, g.math("MAXIMUM", i["Rib Spacing"], 1e-3))

    def pick(a, b):
        cell = g.node("ShaderNodeCombineXYZ")
        g.put(cell.inputs[0], g.math("FLOOR", a))
        g.put(cell.inputs[1], b)
        g.put(cell.inputs[2], g.math("SIGN", facing.outputs[0]))
        n = g.node("ShaderNodeTexWhiteNoise", noise_dimensions="3D")
        g.put(n.inputs["Vector"], cell.outputs[0])
        part = g.node("ShaderNodeSeparateColor")
        g.put(part.inputs[0], n.outputs["Color"])
        return part.outputs

    def border(v, size):
        f = g.math("FRACT", v)
        return g.math("MULTIPLY", g.math("MINIMUM", f, g.math("SUBTRACT", 1.0, f)), size)

    plate, panel = pick(cols, row), pick(ribs, row)
    seam = g.ramp(g.math("MINIMUM", border(cols, long_), border(rows, tall)), 0.03, 0.005)
    seam = g.math("MULTIPLY", g.math("MULTIPLY", seam, upright), i["Seams"])
    fresh = g.math("MULTIPLY", g.math("GREATER_THAN", plate[0], 0.76), g.math("SUBTRACT", plate[1], 0.4))
    fresh = g.math("MULTIPLY", g.math("MULTIPLY", fresh, upright), i["Repaint"])
    dish = g.math("MULTIPLY", g.math("POWER", g.math("SINE", g.math("MULTIPLY", g.math("FRACT", ribs), math.pi)), 2.0),
                  g.math("SINE", g.math("MULTIPLY", g.math("FRACT", rows), math.pi)))
    dish = g.math("MULTIPLY", g.math("MULTIPLY", dish, g.math("ADD", panel[0], 0.35)), upright)

    # Along the wall and down only: using depth as well would tilt the runs on sloped plating.
    scaled = g.node("ShaderNodeCombineXYZ")
    g.put(scaled.inputs[0], along)
    g.put(scaled.inputs[1], g.math("MULTIPLY", g.math("SIGN", facing.outputs[0]), 40.0))
    g.put(scaled.inputs[2], g.math("MULTIPLY", xyz.outputs[2], 0.045))
    run = g.ramp(g.noise(scaled.outputs[0], i["Streak Width"], 4, 0.6, seed=3), 0.5, 0.72)
    run = g.math("MULTIPLY", run, g.ramp(patch, 0.38, 0.62))
    run = g.math("MULTIPLY", g.math("MULTIPLY", run, upright), i["Streaks"], clamp=True)

    edge = g.math("MULTIPLY", i["Foot Height"], g.ramp(fine, 0.3, 0.7, 0.35, 1.0))
    foot = g.ramp(xyz.outputs[2], g.math("MAXIMUM", edge, 1e-4), 0.0)
    foot = g.math("MULTIPLY", foot, i["Foot"], clamp=True)
    ao = g.node("ShaderNodeAmbientOcclusion", samples=8)
    g.put(ao.inputs["Distance"], i["Cavity Distance"])
    corner = g.ramp(ao.outputs["AO"], 0.75, 0.25)
    corner = g.math("MULTIPLY", g.math("MULTIPLY", corner, g.ramp(fine, 0.25, 0.6, 0.5, 1.0)), i["Cavity"], clamp=True)
    dirt = g.math("MAXIMUM", foot, corner)

    tone = g.node("ShaderNodeVectorMath", operation="SCALE")
    g.put(tone.inputs[0], i["Base Color"])
    g.put(tone.inputs["Scale"], g.math("SUBTRACT", g.math("ADD", g.math("MULTIPLY_ADD", uneven, g.math("MULTIPLY", i["Tone"], 2.0), 1.0),
                                                     g.math("MULTIPLY", fresh, 0.7)), g.math("MULTIPLY", seam, 0.35)))
    color = g.mix(run, tone.outputs[0], i["Streak Color"])
    color = g.mix(dirt, color, i["Dirt Color"])
    soot = 0.0
    for name in POINTS:
        gap = g.node("ShaderNodeVectorMath", operation="DISTANCE")
        g.put(gap.inputs[0], here)
        g.put(gap.inputs[1], i[name])
        reach = g.math("MULTIPLY", i["Soot Size"], g.ramp(fine, 0.25, 0.75, 0.7, 1.2))
        soot = g.math("MAXIMUM", soot, g.math("MULTIPLY", g.ramp(gap.outputs["Value"], reach, g.math("MULTIPLY", reach, 0.3)),
                                               g.math("GREATER_THAN", i["Soot Size"], 0.0)))
    color = g.mix(g.math("MULTIPLY", soot, 0.85), color, (0.012, 0.011, 0.010, 1))
    # Wet band: measured in world height, so a moving hull keeps it at the waterline.
    world = g.node("ShaderNodeSeparateXYZ")
    g.put(world.inputs[0], g.node("ShaderNodeNewGeometry").outputs["Position"])
    lap = g.math("MULTIPLY", i["Wet Height"], g.ramp(g.noise(here, 3.0, 5, 0.6, seed=6), 0.3, 0.7, 0.6, 1.3))
    above = g.math("SUBTRACT", world.outputs[2], i["Wet Level"])
    wet = g.math("MULTIPLY", g.ramp(above, lap, g.math("MULTIPLY", lap, 0.75)), i["Wet"])
    damp = g.node("ShaderNodeVectorMath", operation="SCALE")
    g.put(damp.inputs[0], color)
    g.put(damp.inputs["Scale"], g.math("MULTIPLY_ADD", wet, -0.5, 1.0))
    g.put(o["Base Color"], damp.outputs[0])
    rough = g.math("MULTIPLY_ADD", uneven, g.math("MULTIPLY", i["Breakup"], 2.0), i["Roughness"])
    spread = g.math("ADD", g.math("MULTIPLY_ADD", uneven, 1.7, 0.5), g.math("MULTIPLY", g.math("SUBTRACT", plate[2], 0.5), 0.4), clamp=True)
    spread = g.math("MULTIPLY_ADD", g.math("SUBTRACT", i["Rough High"], i["Rough Low"]), spread, i["Rough Low"])
    rough = g.math("MULTIPLY_ADD", g.math("SUBTRACT", spread, rough), i["Rough Range"], rough)
    rough = g.math("ADD", rough, g.math("MULTIPLY", g.math("MAXIMUM", g.math("MAXIMUM", dirt, run), soot), 0.2))
    rough = g.math("MULTIPLY_ADD", g.math("SUBTRACT", 0.08, rough), wet, rough)
    g.put(o["Roughness"], g.math("MINIMUM", g.math("MAXIMUM", rough, 0.03), 1.0))
    waves = g.bump(g.noise(here, i["Warp Size"], 1, seed=4), i["Warp"], i["Normal"])
    waves = g.bump(g.math("MULTIPLY", dish, -1.0), i["Rib Depth"], waves)
    waves = g.bump(seam, 0.003, waves)
    g.put(o["Normal"], g.bump(g.noise(here, i["Grain Size"], 3, 0.6, seed=5), i["Grain"], waves))
    return ng


def _source(sock):
    if sock.is_linked:
        lk = sock.links[0]
        return {"node": lk.from_node.name, "out": lk.from_socket.identifier}
    v = sock.default_value
    return {"value": list(v) if hasattr(v, "__len__") else v}


def _apply(mat, group, values, radius):
    tree = mat.node_tree
    record = json.loads(mat.get(KEY, "{}"))
    for bsdf in [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"]:
        name, x, y = TAG + bsdf.name, bsdf.location.x - 300, bsdf.location.y
        if tree.nodes.get(name) is None:
            record[bsdf.name] = {k: _source(bsdf.inputs[k]) for k in WRAPPED}
        layer = bx.layer_node(tree, name, "ShaderNodeGroup", KEY)
        layer.node_tree, layer.label, layer.location = group, "Realism pass", (x, y)
        for k in ("Base Color", "Roughness"):
            src = record[bsdf.name][k]
            if "node" in src:
                tree.links.new(bx.output_socket(tree.nodes[src["node"]], src["out"]), layer.inputs[k])
            else:
                layer.inputs[k].default_value = src["value"]
        src = record[bsdf.name]["Normal"]
        normal = bx.output_socket(tree.nodes[src["node"]], src["out"]) if "node" in src else None
        helper = tree.nodes.get(name + "_edge")
        if helper and (helper.bl_idname == "ShaderNodeBevel") != (radius > 0):
            tree.nodes.remove(helper)
        if radius > 0:
            edge = bx.layer_node(tree, name + "_edge", "ShaderNodeBevel", KEY)
            edge.samples, edge.location = 8, (x - 220, y - 300)
            edge.inputs["Radius"].default_value = radius
            if normal:
                tree.links.new(normal, edge.inputs["Normal"])
            normal = edge.outputs["Normal"]
        elif normal is None:
            plain = bx.layer_node(tree, name + "_edge", "ShaderNodeNewGeometry", KEY)
            plain.location = (x - 220, y - 300)
            normal = plain.outputs["Normal"]
        tree.links.new(normal, layer.inputs["Normal"])
        for k, v in values.items():
            layer.inputs[k].default_value = v
        for k in WRAPPED:
            tree.links.new(layer.outputs[k], bsdf.inputs[k])
    mat[KEY] = json.dumps(record)


def run(objects=None, edge_radius=0.01, grain=0.0003, grain_size=0.02, warp=0.0, warp_size=2.0, breakup=0.12,
        tone=0.12, patch_size=1.5, streaks=0.0, streak_width=0.2, foot=0.0, foot_height=0.5, cavity=0.3,
        cavity_distance=0.2, streak_color=(0.27, 0.2, 0.15), dirt_color=(0.24, 0.21, 0.18), rib_depth=0.0,
        rib_spacing=0.75, plate=(6.0, 2.4), seams=0.0, repaint=0.0, rough_range=None, wet=0.0, wet_level=0.0,
        wet_height=1.3, soot=None, soot_size=4.0, remove=False):
    bx.object_mode()
    obs = [o for o in bx.objects(objects) if o.type == "MESH"]
    if not obs:
        raise ValueError("choose at least one mesh")
    unit = bpy.context.scene.unit_settings.scale_length or 1.0
    metres = {"Grain": grain, "Grain Size": grain_size, "Warp": warp, "Warp Size": warp_size, "Patch Size": patch_size,
              "Streak Width": streak_width, "Foot Height": foot_height, "Cavity Distance": cavity_distance,
              "Rib Depth": rib_depth, "Rib Spacing": rib_spacing, "Plate Length": plate[0], "Plate Height": plate[1],
              "Wet Height": wet_height, "Soot Size": soot_size if soot else 0.0}
    shares = {"Breakup": breakup, "Tone": tone, "Streaks": streaks, "Foot": foot, "Cavity": cavity, "Seams": seams,
              "Repaint": repaint, "Wet": wet}
    low, high = rough_range or (0.0, 1.0)
    spots = list(soot or [])
    if len(spots) not in (0, 3, 6) or not all(math.isfinite(v) for v in [*spots, wet_level]) or not 0 <= low <= high <= 1:
        raise ValueError("--soot takes one or two X Y Z points in object space, --rough-range two values from 0 to 1")
    if any(not math.isfinite(v) or v < 0 for v in [edge_radius, *metres.values(), *shares.values()]):
        raise ValueError("all amounts and sizes must be finite and not negative")
    if any(v > 1 for v in shares.values()):
        raise ValueError(f"{', '.join(shares)} are shares from 0 to 1")
    mats = bx.layer_materials(obs, KEY, remove)
    bx.check_layer_links(mats, KEY, TAG)
    names = sorted(m.name for m in mats)
    if remove:
        for m in mats:
            bx.remove_layer(m, KEY)
        return {"ok": True, "removed": names, "objects": [o.name for o in obs]}
    values = {**{k: v / unit for k, v in metres.items()}, **shares,
              "Streak Color": _lin(streak_color), "Dirt Color": _lin(dirt_color), "Rough Low": low, "Rough High": high,
              "Rough Range": 1.0 if rough_range else 0.0, "Wet Level": wet_level / unit,
              "Soot A": spots[:3] or (0, 0, 0), "Soot B": spots[3:] or spots[:3] or (0, 0, 0)}
    group, done = _group(), []
    for m in mats:
        if any(n.type == "BSDF_PRINCIPLED" for n in m.node_tree.nodes):
            _apply(m, group, values, edge_radius / unit)
            done.append(m.name)
    result, warnings = {"ok": True, "objects": [o.name for o in obs], "materials": sorted(done)}, []
    skipped = sorted(set(names) - set(done))
    if skipped or not done:
        warnings.append(f"no top-level Principled BSDF, unchanged: {skipped or 'every object'}")
    scaled = [o.name for o in obs if any(abs(abs(s) - 1) > 1e-3 for s in o.matrix_world.to_scale())]
    if scaled:
        warnings.append(f"sizes are in object space, apply scale on: {scaled[:8]}")
    if edge_radius and bpy.context.scene.render.engine != "CYCLES":
        warnings.append("rounded edges only render in Cycles. Use a Bevel modifier or bake for other engines")
    if warnings:
        result["warnings"] = warnings
    return result


if __name__ == "__main__":
    p = bx.add_common(bx.parser(__doc__))
    for flag, default, text in (
            ("edge-radius", 0.01, "metres, 0 turns rounding off"), ("grain", 0.0003, "fine relief height, metres"),
            ("grain-size", 0.02, "metres"), ("warp", 0.0, "plate waviness height, metres"), ("warp-size", 2.0, "metres"),
            ("breakup", 0.12, "roughness variation, 0-1"), ("tone", 0.12, "brightness variation, 0-1"),
            ("patch-size", 1.5, "size of tone and roughness patches, metres"), ("streaks", 0.0, "vertical run-off, 0-1"),
            ("streak-width", 0.2, "metres"), ("foot", 0.0, "dirt above object Z = 0, 0-1"), ("foot-height", 0.5, "metres"),
            ("cavity", 0.3, "dirt in corners, 0-1"), ("cavity-distance", 0.2, "metres"),
            ("rib-depth", 0.0, "dishing of plates between ribs, metres. 0.003-0.008 on ships"), ("rib-spacing", 0.75, "metres"),
            ("seams", 0.0, "weld lines between plates, 0-1"), ("repaint", 0.0, "tone of freshly painted plates, 0-1"),
            ("wet", 0.0, "wet band near the water, 0-1"), ("wet-level", 0.0, "world Z of the water"),
            ("wet-height", 1.3, "metres"), ("soot-size", 4.0, "reach around each soot point, metres")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text)
    p.add_argument("--streak-color", type=float, nargs=3, default=(0.27, 0.2, 0.15), help="sRGB 0-1")
    p.add_argument("--dirt-color", type=float, nargs=3, default=(0.24, 0.21, 0.18), help="sRGB 0-1")
    p.add_argument("--plate", type=float, nargs=2, default=(6.0, 2.4), help="plate length and height, metres")
    p.add_argument("--rough-range", type=float, nargs=2, default=None, help="replace roughness by patches between two values")
    p.add_argument("--soot", type=float, nargs="+", default=None, help="one or two X Y Z exhaust openings, object space")
    p.add_argument("--remove", action="store_true")
    bx.cli(run, p)
