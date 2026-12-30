"""Add a reversible camera finish: lens falloff, colour fringing, softness, highlight glow, halation and sensor grain.

Works on the scene-linear image before the view transform and sits last in the 5.3 effect stack.
Defaults suit a modern camera. Falloff is computed from the camera's real field of view. Grain changes every
frame and is strongest in the shadows, like photon noise.
Usage:
  blender -b shot.blend -P camera_finish.py -- [--look modern|phone|vintage|none] [--falloff 0.5]
      [--distort 0.01] [--fringe 0.004] [--soften 0.25] [--glow 0.03] [--glow-type bloom|fog] [--halation 0.0] [--threshold 2] [--grain 0.02]
      [--grain-size 1.5] [--save finished.blend]
  blender -b shot.blend -P camera_finish.py -- --remove
  MCP: import camera_finish as cf; print(cf.run(look="modern"))
"""
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY, NAME = "camera_finish", "Camera finish"
BLUR_KEEPS = ((1, 1.5, 2, 3, 4, 6), (0.957, 0.642, 0.435, 0.285, 0.215, 0.145))  # noise left after blurring, measured
CONTROLS = ("falloff", "distort", "fringe", "soften", "glow", "halation", "grain")
LOOKS = {"none": dict.fromkeys(CONTROLS, 0.0),
         "modern": dict(falloff=0.5, distort=0.0, fringe=0.002, soften=0.25, glow=0.03, halation=0.0, grain=0.004),
         "phone": dict(falloff=0.3, distort=0.0, fringe=0.004, soften=0.15, glow=0.08, halation=0.0, grain=0.03),
         "vintage": dict(falloff=1.0, distort=0.01, fringe=0.010, soften=0.7, glow=0.08, halation=0.10, grain=0.04)}


def _half_diagonal(scene):
    """Tangent of the half angle of view at the frame corner, or None without a perspective camera."""
    cam = scene.camera
    if not cam or cam.type != "CAMERA" or cam.data.type != "PERSP":
        return None
    corner = cam.data.view_frame(scene=scene)[0]
    return math.hypot(corner.x, corner.y) / abs(corner.z)


def _build(group, v, corner, threshold, grain_size, width, height, glow_type):
    new, link = group.nodes.new, group.links.new

    def math_(op, *args):
        n = new("ShaderNodeMath")
        n.operation = op
        for s, a in zip(n.inputs, args):
            if isinstance(a, bpy.types.NodeSocket):
                link(a, s)
            else:
                s.default_value = a
        return n.outputs[0]

    def vector(op, a, b=None, scale=None):
        n = new("ShaderNodeVectorMath")
        n.operation = op
        link(a, n.inputs[0])
        if isinstance(b, bpy.types.NodeSocket):
            link(b, n.inputs[1])
        elif b is not None:
            n.inputs[1].default_value = b
        if scale is not None:
            if isinstance(scale, bpy.types.NodeSocket):
                link(scale, n.inputs["Scale"])
            else:
                n.inputs["Scale"].default_value = scale
        return n.outputs["Value"] if op in {"LENGTH", "DOT_PRODUCT"} else n.outputs[0]

    def blur(image, size):
        n = new("CompositorNodeBlur")
        link(image, n.inputs["Image"])
        n.inputs["Size"].default_value = [size] * len(n.inputs["Size"].default_value)
        return n.outputs["Image"]

    def glare(image, strength, size, tint):
        n = new("CompositorNodeGlare")
        for k, x in (("Type", glow_type), ("Quality", "High"), ("Threshold", threshold), ("Strength", strength),
                     ("Size", size), ("Tint", (*tint, 1))):
            n.inputs[k].default_value = x
        link(image, n.inputs["Image"])
        return n.outputs["Image"]

    group.interface.new_socket("Image", in_out="INPUT", socket_type="NodeSocketColor")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    source = new("NodeGroupInput").outputs[0]
    image = source
    if v["glow"]:
        image = glare(image, v["glow"], 0.6, (1, 1, 1))
    if v["halation"]:
        image = glare(image, v["halation"], 0.35, (1.0, 0.25, 0.08))
    if v["fringe"] or v["distort"]:
        n = new("CompositorNodeLensdist")
        n.inputs["Dispersion"].default_value, n.inputs["Distortion"].default_value = v["fringe"], v["distort"]
        n.inputs["Fit"].default_value = True
        link(image, n.inputs["Image"])
        image = n.outputs["Image"]
    if v["soften"]:                                      # Blur ignores sizes up to 1 px, this filter does not
        n = new("CompositorNodeFilter")
        n.inputs["Type"].default_value, n.inputs["Factor"].default_value = "Soften", v["soften"]
        link(image, n.inputs["Image"])
        image = n.outputs["Image"]
    spot = new("CompositorNodeImageCoordinates")
    link(source, spot.inputs["Image"])
    if v["falloff"] and corner:
        # cos^4 of the ray angle: 1 / (1 + tan^2)^2, with tan growing linearly from the centre.
        centred = vector("SUBTRACT", spot.outputs["Pixel"], ((width - 1) / 2, (height - 1) / 2, 0))
        tan = math_("MULTIPLY", vector("LENGTH", vector("MULTIPLY", centred, (1, 1, 0))),
                    corner / math.hypot(width / 2, height / 2))
        light = math_("DIVIDE", 1.0, math_("POWER", math_("MULTIPLY_ADD", tan, tan, 1.0), 2.0))
        image = vector("SCALE", image, scale=math_("MULTIPLY_ADD", light, v["falloff"], 1 - v["falloff"]))
    if v["grain"]:
        time = new("CompositorNodeSceneTime").outputs["Frame"]
        layers = []
        for i in range(3):                               # three uniform noises add up to a near-Gaussian
            n = new("ShaderNodeTexWhiteNoise")
            n.noise_dimensions = "4D"
            link(spot.outputs["Pixel"], n.inputs["Vector"])
            link(math_("ADD", time, 1000.0 * i + 0.5), n.inputs["W"])
            layers.append(n.outputs["Color"])
        noise = vector("ADD", vector("ADD", layers[0], layers[1]), layers[2])
        noise = vector("SUBTRACT", noise, (1.5, 1.5, 1.5))
        # Mostly brightness noise with a little colour, as after a camera's own processing.
        grey = vector("DOT_PRODUCT", noise, (0.45, 0.45, 0.45))
        flat = new("ShaderNodeCombineXYZ")
        for s in flat.inputs:
            link(grey, s)
        noise = vector("ADD", flat.outputs[0], vector("SCALE", noise, scale=0.35))
        gain = 1.96                                      # brings the summed noise to unit deviation
        if grain_size > 1:
            noise = blur(noise, grain_size)
            gain /= float(np.interp(grain_size, *BLUR_KEEPS))
        level = math_("SQRT", math_("ADD", math_("MAXIMUM", vector("DOT_PRODUCT", image, (0.2126, 0.7152, 0.0722)),
                                                 0.0), 0.002))
        noise = vector("SCALE", noise, scale=math_("MULTIPLY", level, v["grain"] * gain))
        image = vector("MAXIMUM", vector("ADD", image, noise), (0, 0, 0))
    alpha = new("CompositorNodeSetAlpha")
    part = new("CompositorNodeSeparateColor")
    link(source, part.inputs[0])
    link(image, alpha.inputs["Image"])
    link(part.outputs["Alpha"], alpha.inputs["Alpha"])
    if "Type" in alpha.inputs:
        alpha.inputs["Type"].default_value = "Replace Alpha"
    link(alpha.outputs[0], new("NodeGroupOutput").inputs[0])


def run(look="modern", falloff=None, distort=None, fringe=None, soften=None, glow=None, halation=None, grain=None,
        threshold=2.0, grain_size=1.5, glow_type="bloom", remove=False):
    scene = bpy.context.scene
    stack = getattr(scene, "compositor_effects", None)
    if stack is None:
        raise ValueError("needs the Blender 5.3 compositor effect stack")
    mine = [fx for fx in stack if bx.owns(fx.node_group, KEY)]
    if remove:
        for fx in mine:
            group = fx.node_group
            stack.remove(fx)
            if not group.users:
                bpy.data.node_groups.remove(group)
        return {"ok": True, "removed": len(mine)}
    if look not in LOOKS:
        raise ValueError(f"look must be one of {sorted(LOOKS)}")
    values = dict(LOOKS[look])
    given = dict(falloff=falloff, distort=distort, fringe=fringe, soften=soften, glow=glow, halation=halation, grain=grain)
    values.update({k: v for k, v in given.items() if v is not None})
    if glow_type not in ("bloom", "fog"):
        raise ValueError("glow type must be bloom or fog")
    if any(not math.isfinite(v) or v < 0 for v in [*values.values(), threshold]):
        raise ValueError("all amounts must be finite and not negative")
    if values["falloff"] > 1 or values["soften"] > 1 or values["fringe"] > 0.05 or values["distort"] > 0.2 or values["grain"] > 0.3 or not 1 <= grain_size <= 6:
        raise ValueError("need falloff and soften 0-1, fringe 0-0.05, distort 0-0.2, grain 0-0.3, grain size 1-6 px")
    if any(fx.name == NAME and fx not in mine for fx in stack):
        raise ValueError(f"{NAME!r} belongs to another effect. Rename it first")
    share = scene.render.resolution_percentage / 100
    width, height = (int(v * share) for v in (scene.render.resolution_x, scene.render.resolution_y))
    corner = _half_diagonal(scene)
    group = bx.tag(bpy.data.node_groups.new(NAME, "CompositorNodeTree"), KEY)
    try:
        _build(group, values, corner, threshold, grain_size, width, height, "Bloom" if glow_type == "bloom" else "Fog Glow")
    except Exception:
        bpy.data.node_groups.remove(group)
        raise
    for fx in mine:
        old = fx.node_group
        stack.remove(fx)
        if not old.users:
            bpy.data.node_groups.remove(old)
    stack.new(NAME).node_group = group
    scene.render.use_compositing = True
    warnings = []
    if corner is None and values["falloff"]:
        warnings.append("no perspective camera: lens falloff skipped")
    if values["fringe"] > 0.01:
        warnings.append("fringe above 0.01 reads as an effect, not a lens")
    result = {"ok": True, "effect": NAME, "values": values, "built_for": [width, height],
              "corner_light": round(1 - values["falloff"] * (1 - 1 / (1 + corner ** 2) ** 2), 3) if corner else None,
              "note": "rerun after changing the lens, resolution or percentage"}
    if warnings:
        result["warnings"] = warnings
    return result


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--look", default="modern", choices=sorted(LOOKS))
    for flag, text in (("falloff", "share of the physical cos^4 corner darkening, 0-1"),
                       ("distort", "barrel distortion, 0.005-0.02"), ("fringe", "lateral colour fringing, 0.002-0.01"), ("soften", "optical softness, 0-1. Counters pixel-perfect edges"),
                       ("glow", "bloom strength around bright sources"), ("halation", "red film glow strength"),
                       ("grain", "noise level at white, 0.004 clean, 0.02 high ISO")):
        p.add_argument(f"--{flag}", type=float, default=None, help=text)
    p.add_argument("--threshold", type=float, default=2.0, help="scene-linear level where glow starts")
    p.add_argument("--glow-type", default="bloom", choices=("bloom", "fog"))
    p.add_argument("--grain-size", type=float, default=1.5, help="pixels")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
