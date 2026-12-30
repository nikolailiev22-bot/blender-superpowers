"""Build a smoothly curved displacement ship hull with flare, sheer, raked stem, round bilge, transom, cambered deck and guard rails.

Use it instead of a box or a coarse block hull when a ship is seen close up. Bow points to -Y, Z = 0 is the
waterline, sizes are metres. Rerunning with the same name replaces only this tool's hull. It is a visual hull,
not a naval design: check the shape against photos or a plan of the real ship.
Usage:
  blender -b f.blend -P hull_loft.py -- [--name Hull] [--length 150] [--beam 20] [--draft 6] [--freeboard 7]
      [--bow-rise 3] [--stern-rise 0] [--rake 10] [--flare 0.35] [--transom 0.75] [--stations 120]
      [--boot 0.25 1.3] [--rails] [--rail-gap Y0 Y1] [--color R G B] [--save out.blend]
  MCP: import hull_loft as hull; print(hull.run(length=150, beam=20, rails=True))
"""
import math
import os
import sys

import bpy  # first: the pip build only finds bmesh after it
import bmesh
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "hull_loft"


class Shape:
    """Half breadth and height of the hull at station t (0 stern, 1 stem) and level u (-1 keel, 0 water, 1 deck)."""

    def __init__(self, length, beam, draft, freeboard, bow_rise, stern_rise, rake, flare, transom):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})

    def deck(self, t):
        ahead, behind = np.clip((t - 0.45) / 0.55, 0, 1), np.clip((0.3 - t) / 0.3, 0, 1)
        return self.freeboard + self.bow_rise * ahead ** 2.2 + self.stern_rise * behind ** 2

    def __call__(self, t, u):
        up, down = np.clip(u, 0, 1), np.clip(-u, 0, 1)
        # Fine entry at the water, fuller at the deck: the difference is the flare.
        full = 1.25 + 1.5 * up
        reach = 0.52 - 0.12 * up
        bow = 1 - np.clip(1 - (1 - t) / reach, 0, 1) ** full
        stern = 1 - (1 - self.transom * (1 - 0.45 * down)) * np.clip(1 - t / 0.35, 0, 1) ** 2.0
        belly = np.clip(1 - down ** 4.5, 0, 1) ** (1 / 2.4)                       # flat floor, round bilge
        side = 1 - self.flare * 0.22 * (1 - up) * (u >= 0) - self.flare * 0.22 * (u < 0)
        y = self.beam / 2 * bow * stern * belly * side
        stem = self.length / 2 - self.rake * (1 - up) - 0.25 * self.rake * down ** 2
        along = -self.length / 2 + t * (stem + self.length / 2)
        rise = 0.55 * np.clip((0.22 - t) / 0.22, 0, 1) ** 1.5                     # keel lifts toward the transom
        z = np.where(u >= 0, up * self.deck(t), -down * self.draft * (1 - rise))
        return y, -along, z


def _tube(points, radius, sides, verts, faces):
    points = np.asarray(points, float)
    way = np.gradient(points, axis=0) if len(points) > 2 else np.repeat(points[1:] - points[:1], 2, axis=0)
    way /= np.maximum(np.linalg.norm(way, axis=1), 1e-9)[:, None]
    first = len(verts)
    for p, d in zip(points, way):
        ref = (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0)
        a = np.cross(d, ref)
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        for k in range(sides):
            ang = 2 * math.pi * k / sides
            verts.append(tuple(p + radius * (math.cos(ang) * a + math.sin(ang) * b)))
    for i in range(len(points) - 1):
        for k in range(sides):
            q, r = first + i * sides, (k + 1) % sides
            faces.append((q + k, q + r, q + sides + r, q + sides + k))


def _paint(name, color, rough):
    mat = bx.tag(bpy.data.materials.new(name), KEY)
    body = mat.node_tree.nodes["Principled BSDF"]
    body.inputs["Base Color"].default_value, body.inputs["Roughness"].default_value = (*color, 1), rough
    return mat


def run(name="Hull", length=150.0, beam=20.0, draft=6.0, freeboard=7.0, bow_rise=3.0, stern_rise=0.0, rake=10.0,
        flare=0.35, transom=0.75, stations=120, boot=(0.25, 1.3), rails=False, rail_gap=None, color=(0.21, 0.235, 0.26)):
    bx.object_mode()
    scene = bpy.context.scene
    sizes = (length, beam, draft, freeboard, bow_rise, stern_rise, rake, flare, transom, *color)
    if not all(math.isfinite(v) for v in sizes) or min(length, beam, draft, freeboard) <= 0:
        raise ValueError("length, beam, draft and freeboard must be positive")
    if min(bow_rise, stern_rise, rake) < 0 or not 0 <= flare <= 1 or not 0 <= transom <= 1 or rake > length / 4:
        raise ValueError("need rises and rake of 0 or more, rake up to a quarter of the length, flare and transom 0-1")
    if not 3 <= length / beam <= 14 or not 24 <= stations <= 600:
        raise ValueError("length / beam must be 3-14 and stations 24-600")
    if not 0 <= boot[0] < boot[1] < 0.6 * freeboard:
        raise ValueError("--boot is two rising heights above the waterline, below 0.6 of the freeboard")
    if not name or len(color) != 3 or min(color) < 0 or max(color) > 1:
        raise ValueError("use a non-empty name and three linear RGB channels in 0-1")
    if rail_gap is not None and (len(rail_gap) != 2 or not all(math.isfinite(x) for x in rail_gap)):
        raise ValueError("--rail-gap needs two finite positions")
    if rails and beam <= 1.3:
        raise ValueError("beam is too small for the 0.25 m rail inset and deck clearance")
    names = [name, name + " rails"]
    old_set = [bpy.data.objects[n] for n in names if n in bpy.data.objects]
    # Check every name before unlinking anything. Leave fitted doors and rigging intact.
    for old in old_set:
        if not bx.owns(old, KEY) or tuple(old.users_scene) != (scene,) or old.type != "MESH":
            raise ValueError(f"{old.name!r} is not a local generated hull part. Choose another --name")
        if any(c not in old_set for c in old.children):
            raise ValueError(f"remove or unparent fittings on {old.name} before rebuilding, or choose another --name")

    hull = Shape(length, beam, draft, freeboard, bow_rise, stern_rise, rake, flare, transom)
    # Closer stations at the ends, where the curvature is.
    t = (1 - np.cos(np.linspace(0, math.pi, stations))) / 2 * 0.6 + np.linspace(0, 1, stations) * 0.4
    # Paint lines stay level, so rows up to the boot top are set by height and the rest by share of the side.
    lows = [0.0, *([boot[0]] if boot[0] else []), boot[1]]
    below = -np.sin(np.linspace(math.pi / 2, 0, 15))[:-1]
    u = np.concatenate([below, lows, np.full(13, boot[1] + 1.0)])
    T, U = np.meshgrid(t, u, indexing="ij")
    top = hull.deck(t)[:, None]
    U[:, 14:14 + len(lows)] = np.array(lows) / top
    U[:, 14 + len(lows):] = boot[1] / top + (1 - boot[1] / top) * np.linspace(0, 1, 14)[1:]
    y, along, z = hull(T, U)
    y[-1] = 0.0
    y[:, 0] = 0.0
    ns, nl = T.shape
    port = np.stack([y, along, z], -1).reshape(-1, 3)
    star = port * (-1, 1, 1)
    deck_n = 6                                                                    # deck strips per half, cambered
    verts, faces, slots = list(map(tuple, port)) + list(map(tuple, star)), [], []
    band = [2 if u[j + 1] <= boot[0] + 1e-9 else 1 if u[j + 1] <= boot[1] + 1e-9 else 0 for j in range(nl - 1)]
    off = ns * nl
    for i in range(ns - 1):
        for j in range(nl - 1):
            a, b, c, d = i * nl + j, i * nl + j + 1, (i + 1) * nl + j + 1, (i + 1) * nl + j
            faces += [(a, d, c, b), (off + a, off + b, off + c, off + d)]
            slots += [band[j]] * 2
    for j in range(nl - 1):                                                       # transom
        faces.append((j, j + 1, off + j + 1, off + j))
        slots.append(band[j])
    base, camber = len(verts), beam * 0.012
    lines = np.linspace(-1, 1, 2 * deck_n + 1)
    for i in range(ns):
        for v in lines:
            verts.append((y[i, -1] * v, along[i, -1], z[i, -1] + camber * (y[i, -1] * 2 / beam) * (1 - v * v)))
    row = len(lines)
    faces.append(tuple(base + k for k in reversed(range(row))))                    # sliver between transom and camber
    slots.append(0)
    for i in range(ns - 1):
        for k in range(row - 1):
            a = base + i * row + k
            faces.append((a, a + 1, a + row + 1, a + row))
            slots.append(3)
    for old in reversed(old_set):
        old_mesh = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        if not old_mesh.users and bx.owns(old_mesh, KEY):
            bpy.data.meshes.remove(old_mesh)
    for m in list(bpy.data.materials):
        if bx.owns(m, KEY) and not m.users:
            bpy.data.materials.remove(m)
    mesh = bx.tag(bpy.data.meshes.new(name), KEY)
    mesh.from_pydata(verts, [], faces)
    for m in (_paint("Hull paint", color, 0.5), _paint("Hull boot top", (0.022, 0.024, 0.027), 0.55),
              _paint("Hull antifouling", (0.16, 0.035, 0.028), 0.7), _paint("Hull deck", tuple(c * 0.5 for c in color), 0.8)):
        mesh.materials.append(m)
    mesh.polygons.foreach_set("material_index", slots)
    ob = bx.tag(bpy.data.objects.new(name, mesh), KEY)
    scene.collection.objects.link(ob)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    open_edges = sum(not e.is_manifold for e in bm.edges)
    for e in bm.edges:
        e.smooth = len(e.link_faces) != 2 or e.calc_face_angle(0) < math.radians(38)
    for f in bm.faces:
        f.smooth = True
    volume = bm.calc_volume()
    bm.to_mesh(mesh)
    bm.free()
    round_ = ob.modifiers.new("Edge radius", "BEVEL")
    round_.limit_method, round_.angle_limit = "ANGLE", math.radians(38)
    round_.width, round_.segments, round_.use_clamp_overlap = 0.06, 3, True

    made = [name]
    if rails:
        vs, fs = [], []
        edge = np.stack([y[:, -1] - 0.25, along[:, -1], z[:, -1]], -1)
        edge = edge[(edge[:, 0] > 0.4)]
        span = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(edge, axis=0), axis=1))])
        marks = np.linspace(0, span[-1], max(2, int(span[-1] / 1.5)) + 1)
        posts = np.stack([np.interp(marks, span, edge[:, i]) for i in range(3)], -1)
        gap = sorted(rail_gap) if rail_gap else (1.0, 0.0)
        keep = ~((posts[:, 1] >= gap[0]) & (posts[:, 1] <= gap[1]))
        for side in (1, -1):
            p = posts * (side, 1, 1)
            for k in np.flatnonzero(keep):
                _tube([p[k] - (0, 0, 0.03), p[k] + (0, 0, 1.05)], 0.022, 6, vs, fs)
            for k in range(len(p) - 1):
                if keep[k] and keep[k + 1]:
                    for h, r in ((1.05, 0.016), (0.7, 0.009), (0.35, 0.009)):
                        _tube([p[k] + (0, 0, h), p[k + 1] + (0, 0, h)], r, 5, vs, fs)
        rail = bx.tag(bpy.data.meshes.new(names[1]), KEY)
        rail.from_pydata(vs, [], fs)
        rail.polygons.foreach_set("use_smooth", [True] * len(rail.polygons))
        rail.materials.append(_paint("Hull rails", tuple(min(c * 1.5, 0.8) for c in color), 0.45))
        line = bx.tag(bpy.data.objects.new(names[1], rail), KEY)
        scene.collection.objects.link(line)
        line.parent = ob
        made.append(names[1])
    for m in list(bpy.data.materials):
        if bx.owns(m, KEY) and not m.users:
            bpy.data.materials.remove(m)
    bpy.context.view_layer.update()
    under = y[:, :15]
    result = {"ok": True, "objects": made, "size_m": [round(v, 2) for v in ob.dimensions], "faces": len(mesh.polygons),
              "open_edges": open_edges, "closed_volume_m3": round(volume), "deck_height_mid_bow": [
                  round(float(hull.deck(0.5)), 2), round(float(hull.deck(1.0)), 2)],
              "waterline_beam": round(float(2 * under.max()), 2)}
    if rails and length / 1.5 > 150:
        result["note"] = "rails are thinner than a pixel beyond about 150 m at 50 mm and full HD"
    return result


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--name", default="Hull")
    for flag, default, text in (("length", 150.0, "overall"), ("beam", 20.0, "at the deck"), ("draft", 6.0, "keel depth"),
                                ("freeboard", 7.0, "deck height amidships"), ("bow-rise", 3.0, "extra deck height at the bow"),
                                ("stern-rise", 0.0, "extra deck height at the stern"), ("rake", 10.0, "stem overhang past the waterline"),
                                ("flare", 0.35, "0 wall sided, 1 strongly narrowed at the water"), ("transom", 0.75, "stern width, share of beam")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text)
    p.add_argument("--stations", type=int, default=120)
    p.add_argument("--boot", type=float, nargs=2, default=(0.25, 1.3), help="heights where the red paint ends and the dark band ends")
    p.add_argument("--rails", action="store_true", help="add stanchions and three lines along the deck edge")
    p.add_argument("--rail-gap", type=float, nargs=2, default=None, help="Y range without rails")
    p.add_argument("--color", type=float, nargs=3, default=(0.21, 0.235, 0.26), help="linear RGB of the paint")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
