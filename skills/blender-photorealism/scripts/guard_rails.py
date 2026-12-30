"""Add guard rails along the walkable edges of decks, roofs, platforms and balconies, found from the mesh itself.

An edge qualifies when it borders a flat upward face, has a real drop outside it and headroom above it.
Rails give a structure human scale. The result is a separate object, parented to the source. Sizes are metres.
Usage:
  blender -b f.blend -P guard_rails.py -- --objects Superstructure [--height 1.05] [--spacing 1.5] [--inset 0.12]
      [--drop 1.5] [--min-area 8] [--lines 3] [--post-radius 0.022] [--color R G B] [--save out.blend]
  blender -b f.blend -P guard_rails.py -- --objects Superstructure --remove
  MCP: import guard_rails as gr; print(gr.run(objects=["Superstructure"]))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "guard_rails"


def tube(a, b, radius, sides, verts, faces):
    """Append an open cylinder from a to b."""
    axis = (b - a).normalized()
    side = axis.cross(Vector((0, 0, 1)) if abs(axis.z) < 0.9 else Vector((1, 0, 0))).normalized()
    other, first = axis.cross(side), len(verts)
    for p in (a, b):
        for k in range(sides):
            ang = 2 * math.pi * k / sides
            verts.append(tuple(p + radius * (math.cos(ang) * side + math.sin(ang) * other)))
    for k in range(sides):
        r = (k + 1) % sides
        faces.append((first + k, first + r, first + sides + r, first + sides + k))


def _runs(bm, tree, height, inset, drop, min_area):
    """Yield (start, end) world-space rail lines."""
    decks = [f for f in bm.faces if f.normal.z > 0.985]
    done = set()
    for seed in decks:                                                  # flood coplanar neighbours into one deck
        if seed in done:
            continue
        stack, deck = [seed], []
        done.add(seed)
        while stack:
            f = stack.pop()
            deck.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g not in done and g.normal.z > 0.985:
                        done.add(g)
                        stack.append(g)
        if sum(f.calc_area() for f in deck) < min_area:
            continue
        members = set(deck)
        for f in deck:
            for loop in f.loops:
                e = loop.edge
                if any(g in members for g in e.link_faces if g is not f) or e.calc_length() < 0.8:
                    continue
                a, b = loop.vert.co.copy(), loop.link_loop_next.vert.co.copy()
                out = (b - a).cross(Vector((0, 0, 1))).normalized()     # faces wind counter-clockwise, so this is outward
                a2, b2 = a - out * inset, b - out * inset
                clear = 0
                for part in (0.15, 0.5, 0.85):
                    p = a.lerp(b, part)
                    down = tree.ray_cast(p + out * 0.25 + Vector((0, 0, 0.5)), Vector((0, 0, -1)))[0]
                    fall = down is None or p.z - down.z > drop
                    inner = p - out * inset + Vector((0, 0, 0.05))
                    head = tree.ray_cast(inner, Vector((0, 0, 1)), height + 0.8)[0] is None
                    wall = tree.ray_cast(inner + Vector((0, 0, height * 0.6)), out, 0.6)[0] is None
                    clear += fall and head and wall
                if clear == 3:
                    yield a2, b2


def run(objects=None, height=1.05, spacing=1.5, inset=0.12, drop=1.5, min_area=8.0, lines=3, post_radius=0.022,
        color=(0.32, 0.35, 0.38), remove=False):
    bx.object_mode()
    obs = [o for o in bx.objects(objects) if o.type == "MESH" and not bx.owns(o, KEY)]
    if not obs:
        raise ValueError("choose at least one mesh")
    if not remove:
        if not all(math.isfinite(v) and v > 0 for v in (height, spacing, drop, min_area, post_radius)) or not 0 <= inset < math.inf:
            raise ValueError("sizes must be finite and positive, inset zero or more")
        if not 1 <= lines <= 6 or len(color) != 3 or any(not 0 <= x <= 1 for x in color):
            raise ValueError("--lines must be 1-6 and --color three linear RGB channels in 0-1")
    old = [c for o in obs for c in o.children if bx.owns(c, KEY)]
    if any(len(o.users_scene) > 1 or o.children for o in old):
        raise ValueError("remove dependent children or other scene links before rebuilding the rails")
    names = [o.name for o in old]
    for o in old:
        mesh = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    if remove:
        return {"ok": True, "removed": names}
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    whole = bmesh.new()                                                 # obstacles: every chosen object together
    parts = []
    for ob in obs:
        bm = bmesh.new()
        bm.from_mesh(ob.data)                                           # before bevels, so deck edges are single lines
        bm.transform(ob.matrix_world)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
        bmesh.ops.dissolve_limit(bm, angle_limit=0.01, verts=bm.verts, edges=bm.edges)
        bm.normal_update()
        parts.append((ob, bm))
        mesh = ob.evaluated_get(graph).data
        start = len(whole.verts)
        whole.from_mesh(mesh)
        whole.verts.ensure_lookup_table()
        for v in whole.verts[start:]:
            v.co = ob.matrix_world @ v.co
    tree = BVHTree.FromBMesh(whole)
    whole.free()
    mat = next((m for m in bpy.data.materials if bx.owns(m, KEY)), None)
    if mat is None:
        mat = bx.tag(bpy.data.materials.new("Guard rails"), KEY)
    body = mat.node_tree.nodes.get("Principled BSDF")
    if body:
        body.inputs["Base Color"].default_value, body.inputs["Roughness"].default_value = (*color, 1), 0.45
    made, total = [], 0.0
    for ob, bm in parts:
        verts, faces, posts = [], [], set()
        for a, b in _runs(bm, tree, height, inset, drop, min_area):
            length = (b - a).length
            total += length
            count = max(1, round(length / spacing))
            for i in range(count + 1):
                p = a.lerp(b, i / count)
                spot = tuple(round(v / 0.3) for v in p)                 # neighbours share the corner post
                if spot not in posts:
                    posts.add(spot)
                    tube(p, p + Vector((0, 0, height)), post_radius, 6, verts, faces)
            for i in range(lines):
                up = Vector((0, 0, height * (lines - i) / lines))
                tube(a + up, b + up, post_radius * (0.8 if i == 0 else 0.45), 5, verts, faces)
        bm.free()
        if not faces:
            continue
        mesh = bpy.data.meshes.new(ob.name + " rails")
        mesh.from_pydata(verts, [], faces)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        mesh.materials.append(mat)
        rail = bx.tag(bpy.data.objects.new(mesh.name, mesh), KEY)
        (ob.users_collection[0] if ob.users_collection else bpy.context.scene.collection).objects.link(rail)
        rail.parent, rail.matrix_parent_inverse = ob, ob.matrix_world.inverted()
        made.append({"object": rail.name, "posts": len(posts), "faces": len(faces)})
    result = {"ok": True, "rails": made, "length_m": round(total, 1)}
    if not made:
        result["warnings"] = ["no edge had a flat deck, a drop and headroom. Try a lower --drop or --min-area"]
    return result


if __name__ == "__main__":
    p = bx.add_common(bx.parser(__doc__))
    for flag, default, text in (("height", 1.05, "metres"), ("spacing", 1.5, "between posts, metres"),
                                ("inset", 0.12, "distance from the edge, metres"), ("drop", 1.5, "least fall outside the edge, metres"),
                                ("min-area", 8.0, "smallest deck that gets rails, square metres"), ("post-radius", 0.022, "metres")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text)
    p.add_argument("--lines", type=int, default=3)
    p.add_argument("--color", type=float, nargs=3, default=(0.32, 0.35, 0.38), help="linear RGB")
    p.add_argument("--remove", action="store_true")
    bx.cli(run, p)
