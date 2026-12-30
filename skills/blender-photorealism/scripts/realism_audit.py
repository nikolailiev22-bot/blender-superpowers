"""Find the usual signs of computer graphics in a scene, measured from its camera: razor edges, impossible colours,
flat roughness, wrong map colour spaces, point-sized lights, lens blur that contradicts the scale and more.

Read-only. `findings` lists tells first, then hints. pass = no tells. It cannot judge proportions, composition or
taste: look at the render too.
Usage:
  blender -b shot.blend -P realism_audit.py -- [--objects Hull Deck] [--min-pixels 40]
  MCP: import realism_audit as ra; print(ra.run())
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

SHARP = math.cos(math.radians(60))
DATA = ("Roughness", "Metallic", "Alpha", "Specular IOR Level", "Coat Weight", "Coat Roughness", "Normal")


def _nodes(tree, seen=None):
    seen = seen if seen is not None else set()
    if tree and tree not in seen:
        seen.add(tree)
        for n in tree.nodes:
            yield n
            if n.type == "GROUP":
                yield from _nodes(n.node_tree, seen)


def _sources(sock, seen=None):
    """Walk shared shader subgraphs once per input, through reroutes and math."""
    seen = set() if seen is None else seen
    todo = [sock]
    while todo:
        for lk in todo.pop().links:
            if lk.from_socket in seen:
                continue
            seen.add(lk.from_socket)
            yield lk.from_node, lk.from_socket
            todo.extend(lk.from_node.inputs)


def _screen(corners, projection, scene):
    """Conservative projected bounds. Keep near-plane crossings at full size."""
    clip = [projection @ c.to_4d() for c in corners]
    if any(all(side * c[i] > c.w for c in clip) for i in range(3) for side in (-1, 1)):
        return None
    r = scene.render
    scale = r.resolution_percentage / 100
    if any(c.w < 1e-6 or c.z < -c.w for c in clip):
        return max(r.resolution_x, r.resolution_y) * scale
    def extent(axis):
        coords = [c[axis] / c.w for c in clip]
        return max(0, min(1, max(coords)) - max(-1, min(coords)))
    return 0.5 * scale * max(r.resolution_x * extent(0), r.resolution_y * extent(1))


def _razor_edges(mesh):
    """Count convex edges of 60 degrees or more. Welds by position, since flat-shaded imports split vertices."""
    n = len(mesh.polygons)
    if not n:
        return 0, 0
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    span = max(float(np.ptp(co, axis=0).max()), 1e-9)
    ids = np.unique(np.round(co / span * 1e6).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)
    loops, starts, sizes = np.empty(len(mesh.loops), np.int64), np.empty(n, np.int64), np.empty(n, np.int64)
    mesh.loops.foreach_get("vertex_index", loops)
    mesh.polygons.foreach_get("loop_start", starts)
    mesh.polygons.foreach_get("loop_total", sizes)
    normals, centers = np.empty(n * 3), np.empty(n * 3)
    mesh.polygons.foreach_get("normal", normals)
    mesh.polygons.foreach_get("center", centers)
    normals, centers = normals.reshape(-1, 3), centers.reshape(-1, 3)
    face = np.repeat(np.arange(n), sizes)
    follow = np.arange(len(loops)) + 1
    follow[starts + sizes - 1] = starts
    a, b = ids[loops], ids[loops[follow]]
    key = np.minimum(a, b) * (int(ids.max()) + 1) + np.maximum(a, b)
    order = np.argsort(key, kind="stable")
    key, face = key[order], face[order]
    pair = np.flatnonzero(key[1:] == key[:-1])
    f, g = face[pair], face[pair + 1]
    sharp = (normals[f] * normals[g]).sum(1) <= SHARP
    convex = (normals[f] * (centers[g] - centers[f])).sum(1) < 0
    return int((sharp & convex).sum()), len(pair)


def _view(scene, cam):
    """Return pixels per metre as a function of depth."""
    share = scene.render.resolution_percentage / 100
    width = scene.render.resolution_x * share
    corners = cam.data.view_frame(scene=scene)
    wide = max(c.x for c in corners) - min(c.x for c in corners)
    if cam.data.type == "ORTHO":
        return lambda depth: width / wide
    near = abs(corners[0].z)
    return lambda depth: width / (wide * max(depth, 1e-4) / near)


def _material(mat, tell, hint):
    tree = mat.node_tree
    if not tree:
        return
    for node in (n for n in _nodes(tree) if n.type == "BSDF_PRINCIPLED"):
        get = node.inputs.get
        glass = get("Transmission Weight").default_value > 0.5 or get("Emission Strength").default_value > 0.5
        base, rough, metal = get("Base Color"), get("Roughness"), get("Metallic")
        is_metal = not metal.is_linked and metal.default_value > 0.5
        if not metal.is_linked and 0.05 < metal.default_value < 0.95:
            tell("half_metal", mat.name, "Metallic is a mask: use 0 or 1 and blend with a map")
        if not base.is_linked and not glass:
            r, g, b = base.default_value[:3]
            light = 0.2126 * r + 0.7152 * g + 0.0722 * b
            if not is_metal and light > 0.85:
                tell("colour_too_bright", mat.name, "nothing ordinary reflects over 0.85 (linear). Fresh snow is about 0.8")
            elif light < 0.012:
                tell("colour_too_dark", mat.name, "black paint and rubber stay above about 0.02 (linear)")
            elif max(r, g, b) > 0.3 and min(r, g, b) < 0.004 and not is_metal:
                hint("pure_hue", mat.name, "a fully saturated paint looks synthetic: raise the lowest channel")
        if not rough.is_linked and not glass:
            hint("flat_roughness", mat.name, "vary roughness with a map or realism_pass")
        if not rough.is_linked and rough.default_value < 0.005 and get("Transmission Weight").default_value < 0.5:
            tell("perfect_mirror", mat.name, "use 0.02 or more")
        if get("Transmission Weight").default_value > 0.5 and get("IOR").default_value < 1.2:
            tell("wrong_ior", mat.name, "water 1.33, glass 1.45 to 1.6")
        for name in DATA:
            for src, out in _sources(get(name)):
                if src.type == "TEX_IMAGE" and src.image and out.name == "Color" and not src.image.colorspace_settings.is_data:
                    tell("data_map_in_colour_space", f"{mat.name}: {src.image.name}", f"{name} map must be Non-Color")
        for lk in get("Normal").links:
            if lk.from_node.type == "TEX_IMAGE":
                tell("normal_map_unconverted", mat.name, "put a Normal Map node between image and Normal")


def run(objects=None, min_pixels=40.0):
    scene, view = bpy.context.scene, bpy.context.view_layer
    view.update()
    if not math.isfinite(min_pixels) or min_pixels < 0:
        raise ValueError("--min-pixels must be finite and at least zero")
    found, locations = {}, set()

    def report(severity):
        def add(check, where, fix):
            entry = found.setdefault(check, {"severity": severity, "check": check, "where": [], "count": 0, "fix": fix})
            if (check, where) not in locations:
                locations.add((check, where))
                entry["count"] += 1
                if len(entry["where"]) < 6:
                    entry["where"].append(where)
        return add

    tell, hint = report("tell"), report("hint")
    cam = scene.camera
    if cam and cam.type != "CAMERA":
        cam = None
    if not cam:
        tell("no_camera", scene.name, "realism is judged from a camera: add one first")
    elif cam.data.type not in {"PERSP", "ORTHO"}:
        raise ValueError("use a perspective or orthographic camera for screen-space checks")
    names = {objects} if isinstance(objects, str) else set(objects) if objects is not None else None
    if names == set():
        raise ValueError("pass one or more mesh names or omit objects")
    if names and names - set(scene.objects.keys()):
        raise KeyError(f"objects not found: {sorted(names - set(scene.objects.keys()))}")
    ppm = _view(scene, cam) if cam else None
    into = cam.matrix_world.normalized().inverted() if cam else None
    graph, seen, nearest, groups, mats = bpy.context.evaluated_depsgraph_get(), {}, [], {}, set()
    perspective = cam and cam.data.type == "PERSP"
    if cam:
        r = scene.render
        projection = cam.calc_matrix_camera(graph, x=r.resolution_x, y=r.resolution_y,
                                            scale_x=r.pixel_aspect_x, scale_y=r.pixel_aspect_y) @ into
    unit = scene.unit_settings.scale_length
    outside, small, audited = [], [], set()
    for ob in scene.objects:
        if ob.type != "MESH" or ob.hide_render or not ob.visible_get() or (names and ob.name not in names):
            continue
        evaluated = ob.evaluated_get(graph)
        corners = [evaluated.matrix_world @ Vector(c) for c in evaluated.bound_box]
        depth, pixels = None, None
        if cam:
            depths = [-(into @ c).z for c in corners]
            pixels = _screen(corners, projection, scene)
            if pixels is None:
                outside.append(ob.name)
                continue
            depth = max(min(depths), cam.data.clip_start)
            middle = max(sum(depths) / 8, cam.data.clip_start)
            if min(depths) > 0:                              # ground and sky pass behind the camera
                nearest.append((depth, max(depths), pixels, ob.name))
            if pixels < min_pixels:
                small.append(ob.name)
                continue
        used = [s.material for s in ob.material_slots if s.material]
        if not used and any(m.type == "NODES" and m.show_render for m in ob.modifiers):
            continue                                              # geometry nodes may assign the material themselves
        if not used:
            tell("no_material", ob.name, "assign a material")
        audited.add(ob.name)
        mats.update(used)
        rounded = used and all(any(n.type == "BEVEL" for n in _nodes(m.node_tree)) for m in used)
        if not rounded:
            key = evaluated.data.as_pointer()
            if key not in seen:
                seen[key] = _razor_edges(evaluated.data)
            razor, total = seen[key]
            if razor >= 4:
                where, pixel = f"{ob.name}: {razor} of {total} edges", unit / ppm(middle) if ppm else 0.0
                if ppm:
                    where += f", 1 px = {1000 * pixel:.3g} mm"
                if pixel <= 0.02:
                    tell("razor_edges", where, "round them with a Bevel modifier or realism_pass")
                elif pixel <= 0.06:
                    hint("razor_edges_far", where, "ordinary roundings are below a pixel here: "
                         "only round large cast or poured edges")
        spin = tuple(round(v, 3) for v in (*ob.matrix_world.to_euler(), *ob.matrix_world.to_scale()))
        groups.setdefault((ob.data.name, spin), []).append(ob.name)
    if not audited:
        tell("empty_scope", scene.name, "no meshes assessed. Check the camera, visibility, selection and --min-pixels")
    if names:
        for name in sorted(names - audited):
            hint("skipped_object", name, "check mesh type, render visibility, framing, size or procedural geometry")
    for (mesh, _), members in groups.items():
        if len(members) >= 8:
            hint("identical_copies", f"{mesh} x{len(members)}",
                 "vary rotation, scale and tone, unless the real thing is a machine-made row")
    for mat in sorted(mats, key=lambda m: m.name):
        _material(mat, tell, hint)

    suns = []
    for ob in scene.objects:
        if ob.type != "LIGHT" or ob.hide_render or not ob.visible_get():
            continue
        light = ob.data
        if light.type == "SUN":
            suns.append(ob)
            if light.angle < math.radians(0.2):
                tell("point_light", ob.name, "the real sun is 0.53 degrees wide")
            elif light.angle > math.radians(6):
                hint("huge_sun", ob.name, "over about 6 degrees reads as haze or cloud, not sun")
        elif light.type in {"POINT", "SPOT"} and light.shadow_soft_size * unit < 0.002:
            tell("point_light", ob.name, "give it the radius of the real lamp, 0.03 m for a bulb")
    world = scene.world
    if suns and world and world.node_tree and any(
            n.type == "OUTPUT_WORLD" and n.inputs["Volume"].is_linked for n in world.node_tree.nodes):
        tell("world_volume_blocks_sun", world.name, "use a closed fog box around scene and camera")
    if scene.view_settings.view_transform in {"Standard", "Raw"}:
        tell("clipping_view_transform", scene.view_settings.view_transform, "use AgX for a photographic highlight roll-off")

    lens = None
    if perspective and nearest:
        data, dof = cam.data, cam.data.dof
        big = max(nearest, key=lambda n: min(n[2], 1e5))
        focus = dof.focus_distance
        if dof.use_dof and dof.focus_object:
            focus = -(into @ dof.focus_object.matrix_world.translation).z
        elif not dof.use_dof:
            focus = (big[0] + big[1]) / 2
        focal = data.lens / 1000
        # Derive pixels per metre at the virtual sensor from Blender's actual frame,
        # including sensor fit, aspect and output rotation between portrait and landscape.
        px_per_sensor_m = ppm(1) / focal
        width = scene.render.resolution_x * scene.render.resolution_percentage / 100

        def blur(depth, stop):
            return focal ** 2 / (stop * max(focus * unit - focal, 1e-3)) * abs(depth - focus) / max(depth, 1e-3) * px_per_sensor_m

        far, near = max(n[1] for n in nearest), min(n[0] for n in nearest)
        stop = dof.aperture_fstop if dof.use_dof else 8.0
        lens = {"focal_mm": round(data.lens, 1), "focus_m": round(focus * unit, 2), "f_stop": round(stop, 2) if dof.use_dof else None,
                "blur_px_near": round(blur(near, stop), 1), "blur_px_far": round(blur(far, stop), 1)}
        if dof.use_dof and focus * unit > 20 and max(lens["blur_px_far"], lens["blur_px_near"]) > 0.004 * width and stop < 1.2:
            tell("miniature_blur", cam.name, "this much blur at this distance makes the scene look like a toy: raise the f-stop")
        if not dof.use_dof and max(lens["blur_px_far"], lens["blur_px_near"]) > 2:
            hint("no_depth_of_field", cam.name, "a real lens at f/8 would blur parts of this view. Turn on depth of field")
        if dof.use_dof and dof.aperture_blades in (0, 1, 2) and lens["blur_px_far"] > 6:
            hint("round_bokeh", cam.name, "set 6 to 9 aperture blades")
        if far > data.clip_end * 1.001:
            hint("clipped_distance", cam.name, f"clip_end {data.clip_end * unit:g} m cuts geometry at {far * unit:.0f} m")
    moving = [o.name for o in scene.objects if (o.name in audited or o == cam)
              and o.animation_data and (o.animation_data.action or o.animation_data.drivers)]
    if moving and scene.frame_end > scene.frame_start and not scene.render.use_motion_blur:
        hint("no_motion_blur", moving[0], "if the subject visibly moves, compare a 0.5-frame shutter against a sharp frame")
    order = sorted(found.values(), key=lambda f: (f["severity"] != "tell", -f["count"]))
    result = {"ok": True, "pass": not any(f["severity"] == "tell" for f in order), "findings": order,
              "tells": sum(f["severity"] == "tell" for f in order), "checked": {"objects": len(audited), "materials": len(mats)},
              "outside_camera": len(outside), "below_min_pixels": len(small)}
    if lens:
        result["lens"] = lens
    return result


if __name__ == "__main__":
    p = bx.add_common(bx.parser(__doc__), save=False)
    p.add_argument("--min-pixels", type=float, default=40.0, help="ignore objects smaller than this on screen")
    bx.cli(run, p)
