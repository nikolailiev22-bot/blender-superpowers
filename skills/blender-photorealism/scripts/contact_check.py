"""Find fittings that float in the air or are swallowed by the surface they should stand on. Read-only.

Splits the fittings into separate closed pieces and tests which touch the base surface, directly or through other
pieces. Run it after placing many small parts, because a gap of a few centimetres is hard to see in a render.
Usage:
  blender -b f.blend -P contact_check.py -- --parts "Naval kit" --base Hull House [--gap 0.025] [--limit 12]
  MCP: import contact_check as cc; print(cc.run(parts=["Naval kit"], base=["Hull", "House"]))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402


def _pieces(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)                                         # before modifiers: a bevel would only multiply the points
    bm.transform(ob.matrix_world)
    seen = set()
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        faces, stack = [], [start]
        while stack:
            f = stack.pop()
            faces.append(f)
            for v in f.verts:
                for g in v.link_faces:
                    if g not in seen:
                        seen.add(g)
                        stack.append(g)
        index, points = {}, []
        for f in faces:
            for v in f.verts:
                if v not in index:
                    index[v] = len(points)
                    points.append(v.co.copy())
        yield ob.name, points, [[index[v] for v in f.verts] for f in faces]
    bm.free()


def _gap(points, tree):
    return min((d for d in (tree.find_nearest(p)[3] for p in points) if d is not None), default=math.inf)


def run(parts=None, base=None, gap=0.025, limit=12):
    bx.object_mode()
    fittings, ground = ([bx.resolve_object(n) for n in ([v] if isinstance(v, str) else v or [])] for v in (parts, base))
    if not fittings or not ground or any(o.type != "MESH" for o in fittings + ground):
        raise ValueError("--parts and --base each need at least one mesh")
    if set(fittings) & set(ground):
        raise ValueError("an object cannot be in both --parts and --base")
    if not math.isfinite(gap) or not 0 <= gap <= 10 or limit < 1:
        raise ValueError("--gap is 0-10 metres, --limit 1 or more")
    if abs(bpy.context.scene.unit_settings.scale_length - 1) > 1e-6:
        raise ValueError("contact_check expects 1 Blender unit = 1 metre")
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    points, faces = [], []
    for ob in ground:
        mesh, start = ob.evaluated_get(graph).data, len(points)
        points += [ob.matrix_world @ v.co for v in mesh.vertices]
        faces += [[start + i for i in p.vertices] for p in mesh.polygons]
    if not faces:
        raise ValueError("--base has no evaluated faces")
    floor = BVHTree.FromPolygons(points, faces)
    items = [p for ob in fittings for p in _pieces(ob)]
    if not items:
        raise ValueError("--parts has no faces")
    trees = [BVHTree.FromPolygons(v, f) for _, v, f in items]
    low = np.array([np.min([tuple(p) for p in v], 0) for _, v, _ in items])
    high = np.array([np.max([tuple(p) for p in v], 0) for _, v, _ in items])
    distance = [_gap(v, floor) for _, v, _ in items]
    if not all(map(math.isfinite, distance)):
        raise ValueError("no finite distance to --base. Check degenerate or invalid geometry")
    held = {i for i in range(len(items)) if distance[i] <= gap or trees[i].overlap(floor)}
    direct, fresh = len(held), list(held)
    while fresh:                                                  # contact spreads from piece to piece
        i = fresh.pop()
        close = np.flatnonzero(((low <= high[i] + gap) & (high >= low[i] - gap)).all(1))
        for j in map(int, close):
            if j not in held and (trees[i].overlap(trees[j]) or min(_gap(items[j][1], trees[i]), _gap(items[i][1], trees[j])) <= gap):
                held.add(j)
                fresh.append(j)

    def inside(points_):
        for p in points_:
            hit, normal, _, _ = floor.find_nearest(p)
            if hit is None or (p - hit).dot(normal) > -0.002:
                return False
        return True

    def spot(i):
        return {"object": items[i][0], "center": [round(float(v), 2) for v in (low[i] + high[i]) / 2],
                "size": [round(float(v), 2) for v in high[i] - low[i]], "gap_m": round(distance[i], 3)}
    sunk = [i for i in range(len(items)) if inside(items[i][1])]     # a swallowed piece may touch nothing at all
    loose = sorted(set(range(len(items))) - held - set(sunk), key=lambda i: -distance[i])
    return {"ok": True, "pass": not loose and not sunk, "pieces": len(items), "touch_base": direct,
            "held_by_others": len(held) - direct, "floating": len(loose), "buried": len(sunk),
            "floating_list": [spot(i) for i in loose[:limit]], "buried_list": [spot(i) for i in sunk[:limit]]}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--parts", nargs="+", required=True, help="objects made of small fittings")
    p.add_argument("--base", nargs="+", required=True, help="surfaces they stand on")
    p.add_argument("--gap", type=float, default=0.025, help="largest distance that still counts as contact, metres")
    p.add_argument("--limit", type=int, default=12, help="pieces to list per fault")
    bx.cli(run, p)
