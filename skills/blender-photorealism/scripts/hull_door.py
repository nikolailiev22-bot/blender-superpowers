"""Cut a recessed shutter door into a curved hull or wall: a real opening, a thin frame border and vertical shutter slats.

Use it for boat bays, side ports and hangar shutters instead of a box stuck on the surface. The opening follows the
curve of the surface. Side walls face +X or -X. Rerunning with the same name replaces only this door. Sizes are metres.
Usage:
  blender -b f.blend -P hull_door.py -- --object Hull --y -18 -11 --z 2.8 5.7 [--side both] [--name "Boat bay"]
      [--recess 0.12] [--frame 0.12] [--slat 0.45] [--color R G B] [--save out.blend]
  blender -b f.blend -P hull_door.py -- --object Hull --name "Boat bay" --remove
  MCP: import hull_door as hd; print(hd.run(object="Hull", y=(-18, -11), z=(2.8, 5.7)))
"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "hull_door"


def _slab(grid, inner, outer, verts, faces):
    """Closed block between two offsets of a surface patch given as rows of (point, normal)."""
    first, rows, cols = len(verts), len(grid), len(grid[0])
    for depth in (outer, inner):
        verts += [tuple(p + n * depth) for row in grid for p, n in row]
    top = lambda r, c: first + r * cols + c  # noqa: E731
    low = lambda r, c: first + rows * cols + r * cols + c  # noqa: E731
    for r in range(rows - 1):
        for c in range(cols - 1):
            faces.append((top(r, c), top(r, c + 1), top(r + 1, c + 1), top(r + 1, c)))
            faces.append((low(r, c), low(r + 1, c), low(r + 1, c + 1), low(r, c + 1)))
    edge = [(0, c) for c in range(cols)] + [(r, cols - 1) for r in range(1, rows)]
    edge += [(rows - 1, c) for c in range(cols - 2, -1, -1)] + [(r, 0) for r in range(rows - 2, 0, -1)]
    for a, b in zip(edge, edge[1:] + edge[:1]):
        faces.append((top(*b), top(*a), low(*a), low(*b)))


def _mesh(name, verts, faces, material):
    import bmesh
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    if material:
        mesh.materials.append(material)
    return mesh


def run(object=None, y=None, z=None, side="both", name="Side door", recess=0.12, frame=0.12, slat=0.45,
        color=(0.19, 0.215, 0.24), remove=False):
    bx.object_mode()
    ob = bx.resolve_object(object)
    if ob is None or ob.type != "MESH":
        raise ValueError("--object must be a mesh")
    # Two hulls may each have a door named "Side door". Scope replacement to the parent.
    old = [o for o in ob.children if bx.owns(o, KEY) and o.get("door") == name]
    if any(len(o.users_scene) > 1 or o.children for o in old):
        raise ValueError("remove dependent children or other scene links before rebuilding the door")

    def discard(objects):
        for m in [m for m in ob.modifiers if m.type == "BOOLEAN" and m.object in objects]:
            ob.modifiers.remove(m)
        for o in objects:
            mesh = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        for mat in list(bpy.data.materials):
            if bx.owns(mat, KEY) and not mat.users:
                bpy.data.materials.remove(mat)

    if remove:
        discard(old)
        return {"ok": True, "removed": len(old)}
    if y is None or z is None or side not in ("both", "+x", "-x"):
        raise ValueError("--y and --z need a low and a high value, --side is both, +x or -x")
    (y0, y1), (z0, z1) = sorted(y), sorted(z)
    if not all(math.isfinite(v) for v in (y0, y1, z0, z1, recess, frame, slat)) or min(recess, frame, slat) <= 0 or min(y1 - y0, z1 - z0) < 4 * frame:
        raise ValueError("sizes must be positive and the opening at least four frame widths across")
    if len(color) != 3 or any(not 0 <= v <= 1 for v in color):
        raise ValueError("--color must contain three linear RGB channels in 0-1")
    if min(slat, y1 - y0) <= 0.024:
        raise ValueError("allow room for the 24 mm gaps between slats")
    # Keep the original in place until the new opening passes the ray tests.
    previous = [(m, m.show_viewport) for m in ob.modifiers if m.type == "BOOLEAN" and m.object in old]
    created = []
    try:
        for modifier, _ in previous:
            modifier.show_viewport = False
        result = _build(ob, y0, y1, z0, z1, side, name, recess, frame, slat, color, created)
    except Exception:
        discard(created)
        for modifier, visible in previous:
            modifier.show_viewport = visible
        bpy.context.view_layer.update()
        raise
    discard(old)
    for o, requested in zip(created, result.pop("_names")):
        o.name = requested
        bx.tag(o, KEY)
    result["doors"] = [o.name for o in created if not o.hide_render]
    bpy.context.view_layer.update()
    return result


def _build(ob, y0, y1, z0, z1, side, name, recess, frame, slat, color, created):
    bpy.context.view_layer.update()
    ev, back = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()), ob.matrix_world.inverted()
    turn = ob.matrix_world.to_3x3().inverted().transposed()
    far = max((ob.matrix_world @ Vector(c)).length for c in ob.bound_box) * 2 + 10

    def patch(way, a0, a1, b0, b1, step=0.5):
        """Surface points over a rectangle, seen from the side."""
        cols, rows = max(2, math.ceil((a1 - a0) / step) + 1), max(2, math.ceil((b1 - b0) / step) + 1)
        grid = []
        for r in range(rows):
            line = []
            for c in range(cols):
                p = Vector((way * far, a0 + (a1 - a0) * c / (cols - 1), b0 + (b1 - b0) * r / (rows - 1)))
                ok, hit, n, _ = ev.ray_cast(back @ p, back.to_3x3() @ Vector((-way, 0, 0)))
                n = (turn @ n).normalized() if ok else None
                if not ok or n.x * way < 0.35:
                    raise ValueError(f"no side wall at y={p.y:.1f} z={p.z:.1f}. Move or shrink the opening")
                line.append((ob.matrix_world @ hit, Vector((way, 0, 0))))
            grid.append(line)
        return grid

    ways = {"both": (1, -1), "+x": (1,), "-x": (-1,)}[side]
    paint = next((s.material for s in ob.material_slots if s.material), None)
    parts = []
    for way in ways:                                              # measure everything before cutting
        cut, solid, count = ([], []), ([], []), 0
        _slab(patch(way, y0, y1, z0, z1), -recess, 1.0, *cut)
        n = max(2, round((y1 - y0) / slat))
        wide = (y1 - y0) / n
        for i in range(n):                                        # slats with an open seam between them
            lo, hi = y0 + wide * i + 0.012, y0 + wide * (i + 1) - 0.012
            _slab(patch(way, lo, hi, z0 + 0.01, z1 - 0.01), -recess - 0.01, -recess + 0.045, *solid)
            count += 1
        for a0, a1, b0, b1 in ((y0 - frame, y1 + frame, z1, z1 + frame), (y0 - frame, y1 + frame, z0 - frame, z0),
                               (y0 - frame, y0, z0, z1), (y1, y1 + frame, z0, z1)):
            _slab(patch(way, a0, a1, b0, b1), -0.02, 0.025, *solid)
        spot = Vector((way * far, (y0 + y1) / 2 + 0.25 * wide, (z0 + z1) / 2))
        whole = ob.matrix_world @ ev.ray_cast(back @ spot, back.to_3x3() @ Vector((-way, 0, 0)))[1]
        parts.append((way, cut, solid, count, spot, whole))
    mat = bx.tag(bpy.data.materials.new("Side door"), KEY)
    body = mat.node_tree.nodes.get("Principled BSDF")
    if body and not body.inputs["Base Color"].is_linked:
        body.inputs["Base Color"].default_value, body.inputs["Roughness"].default_value = (*color, 1), 0.5
    made, requested = [], []
    for way, cut, solid, count, _, _ in parts:
        tail = " port" if way > 0 else " starboard"
        cutter = bpy.data.objects.new(name + tail + " cut", _mesh(name + " cut", *cut, paint))
        door = bpy.data.objects.new(name + tail, _mesh(name + tail, *solid, mat))
        created.extend((cutter, door))
        requested.extend((name + tail + " cut", name + tail))
        for o in (cutter, door):
            bx.tag(o, KEY)["door"] = name
            (ob.users_collection[0] if ob.users_collection else bpy.context.scene.collection).objects.link(o)
        cutter.hide_render, cutter.display_type = True, "WIRE"
        cutter.hide_set(True)
        cutter.parent, cutter.matrix_parent_inverse = ob, back
        door.parent, door.matrix_parent_inverse = ob, back
        soft = door.modifiers.new("Edge radius", "BEVEL")
        soft.width, soft.segments, soft.limit_method = 0.008, 2, "ANGLE"
        hole = ob.modifiers.new(name + tail, "BOOLEAN")
        hole.operation, hole.solver, hole.object = "DIFFERENCE", "EXACT", cutter
        ob.modifiers.move(len(ob.modifiers) - 1, 0)               # cut first, so a later bevel also rounds the opening
        made.append(door.name)
    bpy.context.view_layer.update()
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    depth = []
    for way, _, _, _, spot, whole in parts:                       # prove that the hull really opens
        ok, hit, _, _ = ev.ray_cast(back @ spot, back.to_3x3() @ Vector((-way, 0, 0)))
        depth.append(round((whole - ob.matrix_world @ hit).length, 3) if ok else None)
    if any(d is None or abs(d - recess) > 0.02 for d in depth):
        raise RuntimeError(f"the opening was not cut cleanly (depth {depth}). The hull must be a closed mesh")
    return {"ok": True, "_names": requested, "doors": made, "slats_each": parts[0][3], "recess_measured_m": depth}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True)
    p.add_argument("--y", type=float, nargs=2, default=None, help="opening along the ship, world metres")
    p.add_argument("--z", type=float, nargs=2, default=None, help="opening height range, world metres")
    p.add_argument("--side", default="both", choices=("both", "+x", "-x"))
    p.add_argument("--name", default="Side door")
    for flag, default, text in (("recess", 0.12, "depth of the door behind the surface"), ("frame", 0.12, "border width"),
                                ("slat", 0.45, "distance between shutter seams")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text + ", metres")
    p.add_argument("--color", type=float, nargs=3, default=(0.19, 0.215, 0.24), help="linear RGB")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
