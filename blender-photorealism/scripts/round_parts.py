"""Make coarse domes, spheres and poles inside a low-poly mesh properly round: smooth shading plus Subdivision Surface.

Finds separate closed pieces that are ball-like (radomes, tanks, lamps) and upright round or square posts, moves them
to their own objects, clears sharp edges and custom normals, and adds Subdivision Surface at the same level for
viewport and render. Posts become round columns with firm ends. Work on a copy: pieces leave the original mesh.
Usage:
  blender -b f.blend -P round_parts.py -- --object Superstructure [--levels 2] [--posts] [--min-size 0.3]
      [--dry-run] [--save out.blend]
  MCP: import round_parts as rp; print(rp.run(object="Superstructure", posts=True))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "round_parts"


def _pieces(bm):
    seen = set()
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        faces, stack = [start], [start]
        while stack:
            for e in stack.pop().edges:
                for f in e.link_faces:
                    if f not in seen:
                        seen.add(f)
                        faces.append(f)
                        stack.append(f)
        yield faces


def _kind(faces, min_size):
    verts = {v for f in faces for v in f.verts}
    lo, hi = (Vector([pick(v.co[i] for v in verts) for i in range(3)]) for pick in (min, max))
    size, mid = hi - lo, (lo + hi) / 2
    if min(size) < min_size * 0.5 or max(size) < min_size:
        return None, lo, hi, verts
    if len(faces) >= 18 and max(size) < 1.6 * min(size):
        radii = [Vector(((v.co - mid)[i] / (size[i] / 2) for i in range(3))).length for v in verts]
        if min(radii) > 0.86 and max(radii) < 1.3:                  # a bevelled box has its corners near 1.6
            return "ball", lo, hi, verts
    if size.z > 2.5 * max(size.x, size.y) and max(size.x, size.y) < 1.35 * min(size.x, size.y) and len(faces) <= 60:
        ends = [[v.co for v in verts if abs(v.co.z - z) < 0.15 * size.z] for z in (lo.z, hi.z)]
        if all(len(e) >= 3 for e in ends) and len(ends[0]) + len(ends[1]) == len(verts):
            return "post", lo, hi, verts
    return None, lo, hi, verts


def _column(target, faces, verts, lo, hi, layer_from, layer_to, slots):
    """A round column with the radius and slant of the old post. Two close rings at each end keep the caps firm."""
    rings, sides = [], 12
    ends = []
    for z in (lo.z, hi.z):
        near = [v.co for v in verts if abs(v.co.z - z) < 0.15 * (hi.z - lo.z)]
        c = sum(near, Vector()) / len(near)
        ends.append((Vector((c.x, c.y, z)), max((p.xy - c.xy).length for p in near) * 0.86))
    for t in (0.0, 0.012, 0.5, 0.988, 1.0):
        c, r = ends[0][0].lerp(ends[1][0], t), ends[0][1] * (1 - t) + ends[1][1] * t
        rings.append([target.verts.new((c.x + r * math.cos(2 * math.pi * k / sides), c.y + r * math.sin(2 * math.pi * k / sides), c.z))
                      for k in range(sides)])
    new = []
    for a, b in zip(rings, rings[1:]):
        new += [target.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k])) for k in range(sides)]
    crease = target.edges.layers.float.get("crease_edge") or target.edges.layers.float.new("crease_edge")
    for ring, flip in ((rings[0], True), (rings[-1], False)):
        cap = target.faces.new(reversed(ring) if flip else ring)
        new.append(cap)
        for e in cap.edges:
            e[crease] = 0.9
    for f in new:
        f.material_index = slots
        if layer_from and layer_to:
            for loop in f.loops:
                loop[layer_to] = faces[0].loops[0][layer_from]


def run(object=None, levels=2, posts=False, min_size=0.3, dry_run=False):
    bx.object_mode()
    ob = bx.resolve_object(object)
    if ob is None or ob.type != "MESH":
        raise ValueError("--object must be a mesh")
    if not 1 <= levels <= 4 or not 0 < min_size < 1000:
        raise ValueError("--levels must be 1-4 and --min-size positive")
    if ob.data.users > 1 and not dry_run:
        raise ValueError("this mesh is shared by several objects. Make it single user first")
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    found = {"ball": [], "post": []}
    for faces in _pieces(bm):
        kind, lo, hi, verts = _kind(faces, min_size)
        if kind == "ball" or kind == "post" and posts:
            found[kind].append((faces, lo, hi, verts))
    result = {"ok": True, "balls": len(found["ball"]), "posts": len(found["post"]),
              "centers": [[round(v, 1) for v in ob.matrix_world @ ((lo + hi) / 2)] for k in found for _, lo, hi, _ in found[k]][:40]}
    if dry_run or not (found["ball"] or found["post"]):
        bm.free()
        return result
    color = next(iter(bm.loops.layers.color.values()), None) or next(iter(bm.loops.layers.float_color.values()), None)
    made, gone = [], []
    for kind, items in found.items():
        if not items:
            continue
        out = bmesh.new()
        layer = None
        if color:
            kinds = out.loops.layers.color if color in list(bm.loops.layers.color.values()) else out.loops.layers.float_color
            layer = kinds.new(color.name)
        for faces, lo, hi, verts in items:
            gone += faces
            if kind == "post":
                _column(out, faces, verts, lo, hi, color, layer, faces[0].material_index)
                continue
            copy = {v: out.verts.new(v.co) for v in verts}
            for f in faces:
                g = out.faces.new([copy[v] for v in f.verts])
                g.material_index = f.material_index
                if layer:
                    for a, b in zip(f.loops, g.loops):
                        b[layer] = a[color]
        # Merge triangles into larger faces first: subdivision of long thin triangles leaves dents.
        if kind == "ball":
            bmesh.ops.join_triangles(out, faces=out.faces, angle_face_threshold=0.7, angle_shape_threshold=0.7)
        bmesh.ops.recalc_face_normals(out, faces=out.faces)
        for f in out.faces:
            f.smooth = True
        for e in out.edges:
            e.smooth = True
        mesh = bpy.data.meshes.new(f"{ob.name} {'domes' if kind == 'ball' else 'poles'}")
        out.to_mesh(mesh)
        out.free()
        for s in ob.material_slots:
            mesh.materials.append(s.material)
        new = bx.tag(bpy.data.objects.new(mesh.name, mesh), KEY)
        (ob.users_collection[0] if ob.users_collection else bpy.context.scene.collection).objects.link(new)
        new.matrix_world = ob.matrix_world
        sub = new.modifiers.new("Round", "SUBSURF")
        sub.levels = sub.render_levels = levels
        made.append(new.name)
    bmesh.ops.delete(bm, geom=gone, context="FACES")
    bm.to_mesh(ob.data)
    bm.free()
    return {**result, "objects": made, "levels": levels}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True)
    p.add_argument("--levels", type=int, default=2, help="subdivision level for viewport and render")
    p.add_argument("--posts", action="store_true", help="also turn upright posts into round columns")
    p.add_argument("--min-size", type=float, default=0.3, help="ignore smaller pieces, metres")
    p.add_argument("--dry-run", action="store_true", help="only list what would change")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
