"""Replace a flat painted window strip by real windows: recessed tinted glass, posts, sill, header and a dark furnished room behind.

Works on one closed block of a mesh, such as a ship's bridge band, a control tower cab or a storefront strip.
Pick the block with a point on it. The block is cut out of the mesh, so work on a copy. Sizes are metres.
Usage:
  blender -b f.blend -P window_band.py -- --object Superstructure --at 0 -38.9 21 [--pane 1.3] [--post 0.12]
      [--recess 0.10] [--room 2.5] [--glow 0.4] [--wipers] [--skip-back] [--color R G B] [--save out.blend]
  MCP: import window_band as wb; print(wb.run(object="Superstructure", at=(0, -38.9, 21)))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
from mathutils import Matrix, Vector
from mathutils.geometry import convex_hull_2d

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "window_band"


def _materials(color, glow):
    def principled(name, rgb, rough):
        m = bx.tag(bpy.data.materials.new(name), KEY)
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*rgb, 1), rough
        return m, b
    frame, _ = principled("Window frame", color, 0.45)
    room, _ = principled("Window room", (0.05, 0.052, 0.055), 0.7)
    lamp, body = principled("Window lamps", (0.1, 0.1, 0.1), 0.5)
    body.inputs["Emission Color"].default_value = (1.0, 0.62, 0.30, 1)
    body.inputs["Emission Strength"].default_value = glow
    glass = bx.tag(bpy.data.materials.new("Window glass"), KEY)
    tree = glass.node_tree
    tree.nodes.clear()
    new, link = tree.nodes.new, tree.links.new
    # A single sheet: see-through with a tint, mirror by Fresnel. A solid glass shader would bend the view as if the room were full of glass.
    clear, shine, mix = new("ShaderNodeBsdfTransparent"), new("ShaderNodeBsdfGlossy"), new("ShaderNodeMixShader")
    clear.inputs[0].default_value = (0.07, 0.19, 0.21, 1)
    shine.inputs["Roughness"].default_value = 0.02
    shine.inputs["Color"].default_value = (0.42, 0.72, 0.80, 1)     # coated glass: keeps a warm sky from turning it tan
    facing = new("ShaderNodeFresnel")
    facing.inputs["IOR"].default_value = 1.6                      # both surfaces of a pane reflect, plus the coating
    link(facing.outputs[0], mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(shine.outputs[0], mix.inputs[2])
    link(mix.outputs[0], new("ShaderNodeOutputMaterial").inputs[0])
    return [frame, glass, room, lamp]


def _outline(points):
    """Ordered corners of the block's plan, without the tiny edges that old bevels leave."""
    flat = [p.xy for p in points]
    ring = [flat[i] for i in convex_hull_2d(flat)]
    span = max((a - b).length for a in ring for b in ring)
    out = []
    for i, p in enumerate(ring):
        prev, nxt = out[-1] if out else ring[i - 1], ring[(i + 1) % len(ring)]
        if (p - prev).length > 0.03 * span and abs((p - prev).normalized().cross((nxt - p).normalized())) > 0.02:
            out.append(p)
    return out


def run(object=None, at=None, pane=1.3, post=0.12, recess=0.10, room=2.5, glow=0.4, wipers=False, skip_back=False,
        color=(0.16, 0.18, 0.20)):
    bx.object_mode()
    ob = bx.resolve_object(object)
    if ob is None or ob.type != "MESH" or at is None:
        raise ValueError("--object must be a mesh and --at a point on the window strip")
    if not all(math.isfinite(v) and v > 0 for v in (pane, post, recess, room)) or glow < 0 or post * 2 > pane:
        raise ValueError("sizes must be positive, glow 0 or more and panes at least twice the post width")
    if ob.data.users > 1:
        raise ValueError("this mesh is shared by several objects. Make it single user first")
    world, back = ob.matrix_world, ob.matrix_world.inverted()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.faces.ensure_lookup_table()
    spot = back @ Vector(at)
    # Faces may be split at every edge, so grow blocks by shared positions, not by shared vertices.
    where, blocks, seen = {}, [], set()
    for f in bm.faces:
        for v in f.verts:
            where.setdefault(tuple(round(c, 3) for c in v.co), []).append(f)
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        block, stack = [start], [start]
        while stack:
            for v in stack.pop().verts:
                for f in where[tuple(round(c, 3) for c in v.co)]:
                    if f not in seen:
                        seen.add(f)
                        block.append(f)
                        stack.append(f)
        cos = [v.co for f in block for v in f.verts]
        blocks.append((block, Vector(map(min, zip(*cos))), Vector(map(max, zip(*cos)))))
    near = [b for b in blocks if all(b[1][i] - 0.3 <= spot[i] <= b[2][i] + 0.3 for i in range(3))]
    if not near:
        bm.free()
        raise ValueError("no block of the mesh lies within 0.3 m of --at")
    # The strip is the widest block there. Loose bars painted on it go with it.
    block, lo, hi = max(near, key=lambda b: (b[2] - b[1]).length)
    loose = [b for b in blocks if b[0] is not block and (b[2] - b[1]).length < 0.6 * (hi - lo).length and len(b[0]) <= 30
             and all(b[1][i] >= lo[i] - 0.35 and b[2][i] <= hi[i] + 0.35 for i in range(3))]
    points = [world @ v.co for f in block for v in f.verts]
    z0, z1 = min(p.z for p in points), max(p.z for p in points)
    if len(block) > 400 or z1 - z0 < 0.4:
        bm.free()
        raise ValueError(f"the block at that point has {len(block)} faces and is {z1 - z0:.2f} m high: not a window strip")
    ring = _outline(points)
    bmesh.ops.delete(bm, geom=[f for b in [block, *(b[0] for b in loose)] for f in b], context="FACES")
    bm.to_mesh(ob.data)
    bm.free()

    out = bmesh.new()

    def box(origin, x, y, size, mat):
        """Box centred at origin with x along the wall, y outward and z up."""
        m = Matrix((x.to_3d(), y.to_3d(), Vector((0, 0, 1)))).transposed().to_4x4()
        m.translation = origin
        made = bmesh.ops.create_cube(out, size=1, matrix=m @ Matrix.Diagonal((*size, 1)))["verts"]
        for f in {f for v in made for f in v.link_faces}:
            f.material_index = mat

    count, sill, head = 0, 0.18 * (z1 - z0), 0.10 * (z1 - z0)
    between, clear = (z0 + sill + z1 - head) / 2, z1 - z0 - sill - head + 0.002
    for i, a in enumerate(ring):
        b = ring[(i + 1) % len(ring)]
        run_, x = (b - a).length, (b - a).normalized()
        y = Vector((x.y, -x.x))                                   # hull order is counter-clockwise, so this points outward
        mid = (a + b) / 2
        depth = 0.30
        # Sill and header stand slightly proud, so posts end cleanly against them instead of cutting through.
        for z, h in ((z0 + sill / 2, sill), (z1 - head / 2, head)):
            box((mid - y * (depth / 2 - 0.02)).to_3d() + Vector((0, 0, z)), x, y, (run_ + 0.03, depth + 0.04, h), 0)
        if skip_back and y.y > 0.7 or run_ < 2 * pane * 0.6:
            box((mid - y * depth / 2).to_3d() + Vector((0, 0, between)), x, y, (run_, depth, clear), 0)
            continue
        n = max(1, round(run_ / pane))
        for k in range(n + 1):
            wide = post * (2.0 if k in (0, n) else 1.0)
            p = a + x * min(max(run_ * k / n, wide / 2), run_ - wide / 2) - y * depth / 2
            box(p.to_3d() + Vector((0, 0, between)), x, y, (wide, depth, clear), 0)
            if wipers and k < n and k % 2 == 0:
                # Arm from the header, blade resting on the glass.
                slot = a + x * run_ * (k + 0.5) / n - y * (recess - 0.03)
                box(slot.to_3d() + Vector((0, 0, z1 - head - 0.05)), x, y, (0.12, 0.08, 0.10), 0)
                for shift, low, tall, thick in ((0.0, 0.30 * clear, 0.60 * clear, 0.022), (0.05, 0.50 * clear, 0.62 * clear, 0.03)):
                    box((slot + x * shift).to_3d() + Vector((0, 0, z1 - head - low)), x, y, (thick, 0.02, tall), 2)

        g = mid - y * recess
        corners = [(g + x * s * run_ / 2).to_3d() + Vector((0, 0, z)) for s, z in ((-1, z0 + sill), (1, z0 + sill), (1, z1 - head), (-1, z1 - head))]
        face = out.faces.new([out.verts.new(c) for c in corners])
        face.material_index = 1
        # Consoles below the windows and a few dim lamps under the ceiling give the glass something to show.
        box((mid - y * 0.9).to_3d() + Vector((0, 0, z0 + 0.45 * (z1 - z0) / 2)), x, y, (max(run_ - 2.2, 0.5), 0.6, 0.45 * (z1 - z0)), 2)
        for k in range(1, n, 4):
            box((a + x * run_ * k / n - y * 1.6).to_3d() + Vector((0, 0, z1 - 0.06)), x, y, (0.5, 0.15, 0.04), 3)
        count += n
    centre = sum(ring, Vector((0, 0))) / len(ring)
    inner = [p + (centre - p).normalized() * min(room, 0.45 * (centre - p).length) for p in ring]
    for i, a in enumerate(inner):
        b = inner[(i + 1) % len(inner)]
        f = out.faces.new([out.verts.new((*p, z)) for p, z in ((a, z0), (b, z0), (b, z1), (a, z1))])
        f.material_index = 2
    for z in (z0 + 0.01, z1 - 0.01):
        out.faces.new([out.verts.new((*p, z)) for p in ring]).material_index = 2
    mesh = bpy.data.meshes.new(ob.name + " windows")
    out.to_mesh(mesh)
    out.free()
    for m in _materials(color, glow):
        mesh.materials.append(m)
    made = bx.tag(bpy.data.objects.new(mesh.name, mesh), KEY)
    (ob.users_collection[0] if ob.users_collection else bpy.context.scene.collection).objects.link(made)
    made.parent, made.matrix_parent_inverse = ob, world.inverted()
    soft = made.modifiers.new("Edge radius", "BEVEL")
    soft.width, soft.segments, soft.limit_method = 0.012, 2, "ANGLE"
    return {"ok": True, "object": made.name, "panes": count, "corners": len(ring), "height_m": [round(z0, 2), round(z1, 2)],
            "faces_removed": len(block), "bars_removed": len(loose)}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True)
    p.add_argument("--at", type=float, nargs=3, required=True, help="world point on the strip")
    for flag, default, text in (("pane", 1.3, "width of one window, metres"), ("post", 0.12, "post width, metres"),
                                ("recess", 0.10, "glass depth behind the wall face, metres"), ("room", 2.5, "depth of the visible room, metres"),
                                ("glow", 0.4, "emission of the ceiling lamps. 0.4 suits golden hour, 0 is off")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text)
    p.add_argument("--wipers", action="store_true", help="one wiper on every second pane")
    p.add_argument("--skip-back", action="store_true", help="close the wall that faces +Y")
    p.add_argument("--color", type=float, nargs=3, default=(0.16, 0.18, 0.20), help="linear RGB of the frames")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
