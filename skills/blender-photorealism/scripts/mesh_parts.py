"""List the separate pieces inside one mesh with their position and size, and remove chosen ones.

Low-poly models often come as one mesh made of many loose blocks. List them, then remove the crude ones that a
better part will replace. Positions are world metres. Removing cannot be undone, so work on a copy.
Usage:
  blender -b f.blend -P mesh_parts.py -- --object House [--box X0 Y0 Z0 X1 Y1 Z1] [--min-size 1] [--limit 60]
  blender -b f.blend -P mesh_parts.py -- --object House --box X0 Y0 Z0 X1 Y1 Z1 --delete --save out.blend
  MCP: import mesh_parts as mp; print(mp.run(object="House", min_size=2))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402


def run(object=None, box=None, min_size=0.0, limit=60, delete=False):
    bx.object_mode()
    ob = bx.resolve_object(object)
    if ob is None or ob.type != "MESH":
        raise ValueError("--object must be a mesh")
    if box is not None and (len(box) != 6 or not all(math.isfinite(v) for v in box)):
        raise ValueError("--box needs two opposite corners: X0 Y0 Z0 X1 Y1 Z1")
    if delete and box is None:
        raise ValueError("--delete needs --box")
    if delete and ob.data.users > 1:
        raise ValueError("this mesh is shared by several objects. Make it single user first")
    if min_size < 0 or limit < 1:
        raise ValueError("--min-size is 0 or more, --limit 1 or more")
    bpy.context.view_layer.update()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    # Importers split vertices at hard edges, so pieces are joined by position without changing the mesh.
    where = {}
    for v in bm.verts:
        where.setdefault(tuple(round(c, 4) for c in v.co), []).append(v)
    seen, found = set(), []
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        faces, stack = [], [start]
        while stack:
            f = stack.pop()
            faces.append(f)
            for v in f.verts:
                for twin in where[tuple(round(c, 4) for c in v.co)]:
                    for g in twin.link_faces:
                        if g not in seen:
                            seen.add(g)
                            stack.append(g)
        points = [ob.matrix_world @ v.co for f in faces for v in f.verts]
        lo, hi = Vector(map(min, zip(*points))), Vector(map(max, zip(*points)))
        found.append((faces, lo, hi))
    total = len(found)
    if box is not None:                                           # only pieces that lie completely inside
        a, b = [min(p) for p in zip(box[:3], box[3:])], [max(p) for p in zip(box[:3], box[3:])]
        found = [p for p in found if all(a[i] <= p[1][i] and p[2][i] <= b[i] for i in range(3))]
    found = [p for p in found if max(p[2] - p[1]) >= min_size]
    found.sort(key=lambda p: -(p[2] - p[1]).length)
    rows = [{"center": [round(v, 2) for v in (lo + hi) / 2], "size": [round(v, 2) for v in hi - lo], "faces": len(faces)}
            for faces, lo, hi in found[:limit]]
    result = {"ok": True, "pieces": total, "matching": len(found), "listed": rows}
    if delete:
        if not found:
            bm.free()
            raise ValueError("no piece lies completely inside --box")
        bmesh.ops.delete(bm, geom=[f for p in found for f in p[0]], context="FACES")
        bm.to_mesh(ob.data)
        ob.data.update()
        result["deleted"] = len(found)
    bm.free()
    return result


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True)
    p.add_argument("--box", type=float, nargs=6, default=None, help="two opposite corners, world metres")
    p.add_argument("--min-size", type=float, default=0.0, help="ignore pieces whose longest side is shorter, metres")
    p.add_argument("--limit", type=int, default=60, help="pieces to list, largest first")
    p.add_argument("--delete", action="store_true", help="remove the matching pieces")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
