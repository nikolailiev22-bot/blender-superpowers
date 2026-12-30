"""Fit human-scale naval details to a ship: hull number, draft marks, anchors, chain, bollards, breakwater, missile hatches,
doors, vents, life rafts, buoys, antennas, halyards, scuppers with streaks, navigation lights and a waving flag. Also a gun
turret, bolted wall panels, ladders, cable runs and floodlights, which break up large plain walls.

A layout file lists the items with positions in metres. Every item is dropped onto the real surface by ray
casts, so one layout can be adapted to another hull. Bow points to -Y, port is +X, Z = 0 is the waterline.
Items whose rays miss are skipped and reported. Rerunning replaces only this tool's objects.
Usage:
  blender -b ship.blend -P naval_kit.py -- --hull Hull --house Superstructure [--layout destroyer-layout.json]
      [--number F-591] [--flag flag.png] [--only number anchor] [--streaks 1] [--no-lights] [--save out.blend]
  blender -b ship.blend -P naval_kit.py -- --remove
  MCP: import naval_kit as kit; print(kit.run(hull="Hull", house=["Superstructure"], flag="/abs/flag.png"))
"""
import json
import math
import os
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

KEY = "naval_kit"
LAYOUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "destroyer-layout.json")
UP = Vector((0, 0, 1))
# name: linear colour, roughness, metallic
PAINTS = {"grey": ((0.20, 0.225, 0.25), 0.5, 0), "pale": ((0.33, 0.36, 0.385), 0.45, 0), "dark": ((0.018, 0.019, 0.021), 0.6, 0),
          "iron": ((0.060, 0.055, 0.052), 0.6, 0), "white": ((0.72, 0.73, 0.71), 0.4, 0), "orange": ((0.75, 0.12, 0.012), 0.5, 0),
          "deck": ((0.075, 0.085, 0.095), 0.8, 0), "yellow": ((0.62, 0.36, 0.015), 0.6, 0), "red": ((0.40, 0.022, 0.018), 0.5, 0),
          "black": ((0.010, 0.010, 0.011), 0.5, 0), "mark": ((0.80, 0.81, 0.80), 0.45, 0), "wire": ((0.05, 0.05, 0.05), 0.5, 0)}
SLOT = {n: i for i, n in enumerate(PAINTS)}


def _span(a, b, n, endpoint=True, shift=0.0):
    """Evenly spaced plain floats, because mathutils rejects numpy scalars."""
    return [float(v) + shift for v in np.linspace(a, b, n, endpoint=endpoint)]


class Miss(Exception):
    """A placing ray found no surface."""


class Kit:
    def __init__(self, hull, house, seed, streaks):
        self.graph = bpy.context.evaluated_depsgraph_get()
        self.hull, self.house = self._tree([hull]), self._tree(house) if house else None
        self.any = self._tree([hull, *house])
        self.solid, self.paint, self.decal = bmesh.new(), bmesh.new(), bmesh.new()
        self.uv = self.decal.loops.layers.uv.new("UVMap")
        self.amount = self.decal.verts.layers.float.new("amount")
        self.rust = self.decal.verts.layers.float.new("rust")
        self.rng, self.streaks = np.random.default_rng(seed), streaks
        self.extra, self.lights = [], []

    def _tree(self, objects):
        bm = bmesh.new()
        for ob in objects:
            start = len(bm.verts)
            bm.from_mesh(ob.evaluated_get(self.graph).data)
            bm.verts.ensure_lookup_table()
            for v in bm.verts[start:]:
                v.co = ob.matrix_world @ v.co
        bm.normal_update()
        tree = BVHTree.FromBMesh(bm)
        bm.free()
        return tree

    # --- placing -------------------------------------------------------------------------------------------------
    def cast(self, start, way, on="any"):
        tree = getattr(self, on)
        way = Vector(way).normalized()
        hit, normal, _, _ = tree.ray_cast(Vector(start), way) if tree else (None,) * 4
        if hit is None:
            raise Miss()
        return hit, normal if normal.dot(way) < 0 else -normal

    def wall(self, side, y, z, on="any"):
        """Nearest wall seen from port (1), starboard (-1), ahead ("front") or astern ("aft"). For the last two y means x."""
        if side in ("front", "aft"):
            return self.cast((y, -400 if side == "front" else 400, z), (0, 1 if side == "front" else -1, 0), on)
        return self.cast((side * 60, y, z), (-side, 0, 0), on)

    def deck(self, x, y, on="hull", above=80.0):
        return self.cast((x, y, above), (0, 0, -1), on)

    def edge(self, side, y):
        """Deck height and half breadth at the deck edge."""
        z = self.deck(0, y)[0].z
        for lower in (0.35, 0.6, 1.0):
            try:
                x = abs(self.wall(side, y, z - lower, "hull")[0].x)
                return side * x, self.deck(side * (x - 0.4), y)[0].z
            except Miss:
                continue
        raise Miss()

    # --- shapes --------------------------------------------------------------------------------------------------
    @staticmethod
    def frame(origin, x, z):
        """Axes x and z (made square), y completes a right-handed set."""
        x = Vector(x).normalized()
        y = Vector(z).cross(x).normalized()
        m = Matrix((x, y, x.cross(y))).transposed().to_4x4()
        m.translation = origin
        return m

    def on_wall(self, side, y, z, on="any"):
        """x out of the wall, z up along it, y to the right hand of someone facing the wall."""
        p, n = self.wall(side, y, z, on)
        return self.frame(p, n, UP)

    def _slot(self, faces, paint, bm=None):
        for f in faces:
            f.material_index, f.smooth = SLOT[paint], True

    def box(self, m, at, size, paint, taper=1.0):
        """Box centred at `at` in frame m. taper scales the top end."""
        made = bmesh.ops.create_cube(self.solid, size=1)["verts"]
        for v in made:
            k = taper if v.co.z > 0 else 1.0
            v.co = m @ (Vector((v.co.x * size[0] * k, v.co.y * size[1] * k, v.co.z * size[2])) + Vector(at))
        self._slot({f for v in made for f in v.link_faces}, paint)

    def lathe(self, m, profile, paint, sides=20, cap=True):
        """Turn (radius, height) pairs around the z axis of m. paint may be one name per ring step."""
        rings = []
        for r, h in profile:
            rings.append([self.solid.verts.new(m @ Vector((r * math.cos(a), r * math.sin(a), h)))
                          for a in _span(0, 2 * math.pi, sides, endpoint=False)])
        for i in range(len(rings) - 1):
            faces = [self.solid.faces.new((rings[i][k], rings[i][(k + 1) % sides], rings[i + 1][(k + 1) % sides], rings[i + 1][k]))
                     for k in range(sides)]
            self._slot(faces, paint if isinstance(paint, str) else paint[i])
        if cap:
            names = [paint] * 2 if isinstance(paint, str) else (paint[0], paint[-1])
            self._slot([self.solid.faces.new(rings[0][::-1])], names[0])
            self._slot([self.solid.faces.new(rings[-1])], names[1])

    def tube(self, points, radius, paint, sides=8, closed=False):
        """Round bar along points. radius may be one value per point."""
        pts = [Vector(p) for p in points]
        n = len(pts)
        radii = [radius] * n if isinstance(radius, (int, float)) else radius
        rings, ref = [], None
        for i, p in enumerate(pts):
            way = (pts[(i + 1) % n] - pts[i - 1] if closed else pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            if ref is None:
                ref = way.cross(UP if abs(way.z) < 0.9 else Vector((1, 0, 0))).normalized()
            ref = (ref - way * ref.dot(way)).normalized()
            other = way.cross(ref)
            rings.append([self.solid.verts.new(p + radii[i] * (math.cos(a) * ref + math.sin(a) * other))
                          for a in _span(0, 2 * math.pi, sides, endpoint=False)])
        faces = []
        for i in range(n if closed else n - 1):
            a, b = rings[i], rings[(i + 1) % n]
            faces += [self.solid.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k])) for k in range(sides)]
        if not closed:
            faces += [self.solid.faces.new(rings[0][::-1]), self.solid.faces.new(rings[-1])]
        self._slot(faces, paint)
        return faces

    def streak(self, side, y, top, width, length, amount, rust, on="hull"):
        """Run-off stain: a thin sheet that follows the plating, faded in the shader."""
        if self.streaks <= 0:
            return
        rows, cols, grid = max(4, int(length / 0.35)), 4, []
        try:                                                       # water runs down the steepest line of the plating
            n = self.wall(side, y, top, on)[1]
        except Miss:
            return
        slope = -n.z * n.y / max(1 - n.z ** 2, 0.2) if side in (1, -1) else 0.0
        for j in range(rows + 1):
            line = []
            for i in range(cols + 1):
                try:
                    p, n = self.wall(side, y + (0.5 - i / cols) * width * (-1 if side in (1, "front") else 1) - slope * length * j / rows, top - length * j / rows, on)
                except Miss:
                    return
                if line and (p - line[-1].co).length > 3 * width or grid and (p - grid[-1][i].co).length > 1.5:
                    return
                v = self.decal.verts.new(p + n * 0.012)
                v[self.amount], v[self.rust] = min(amount * self.streaks, 1.0), rust
                line.append(v)
            grid.append(line)
        for j in range(rows):
            for i in range(cols):
                ids = [(j, i), (j + 1, i), (j + 1, i + 1), (j, i + 1)]
                f = self.decal.faces.new([grid[a][b] for a, b in ids])
                f.smooth = True
                for loop, (a, b) in zip(f.loops, ids):
                    loop[self.uv].uv = (b / cols, 1 - a / rows)

    def text(self, body, height, place, paint, lift, bold=0.02, shift=(0, 0)):
        """Flat lettering centred on (0, 0). place(u, v) returns surface point and normal."""
        curve = bpy.data.curves.new("kit text", "FONT")
        curve.body, curve.align_x, curve.align_y, curve.size, curve.space_character = body, "CENTER", "CENTER", 1.0, 1 + 4 * bold
        ob = bpy.data.objects.new("kit text", curve)
        try:
            curve.offset = bold
            mesh = ob.to_mesh()
            bm = bmesh.new()
            bm.from_mesh(mesh)
            ob.to_mesh_clear()
        finally:
            bpy.data.objects.remove(ob)
            bpy.data.curves.remove(curve)
        ys, xs = [v.co.y for v in bm.verts], [v.co.x for v in bm.verts]
        k, mx, my = height / (max(ys) - min(ys)), (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        for v in bm.verts:
            v.co = ((v.co.x - mx) * k + shift[0], (v.co.y - my) * k + shift[1], 0)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        step = max(0.3, height / 8)                               # cut finely enough to follow a curved hull
        for axis in (0, 1):
            low, high = min(v.co[axis] for v in bm.verts), max(v.co[axis] for v in bm.verts)
            for c in map(float, np.arange(low + step, high, step)):
                way = Vector((1, 0, 0)) if axis == 0 else Vector((0, 1, 0))
                bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], plane_co=way * c, plane_no=way)
        made = {}
        for v in bm.verts:
            p, n = place(v.co.x, v.co.y)
            made[v] = self.paint.verts.new(p + n * lift)
        for f in bm.faces:
            if f.calc_area() > 1e-8:
                g = self.paint.faces.new([made[v] for v in f.verts])
                g.material_index = SLOT[paint]
                g.normal_update()
                want = place(*f.calc_center_median().xy)[1]
                if g.normal.dot(want) < 0:
                    g.normal_flip()
        bm.free()

    def strip(self, points, width, paint, on="any", above=80.0, lift=0.012):
        """Painted line on a deck."""
        pts = []
        for a, b in zip(points, points[1:]):
            a, b = Vector(a), Vector(b)
            n = max(1, int((b - a).length / 0.4))
            pts += [a.lerp(b, i / n) for i in range(n)]
        pts.append(Vector(points[-1]))
        rows = []
        for i, p in enumerate(pts):
            way = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            off = Vector((-way.y, way.x)) * width / 2
            rows.append([self.paint.verts.new(self.deck(q.x, q.y, on, above)[0] + UP * lift) for q in (p + off, p - off)])
        for a, b in zip(rows, rows[1:]):
            if abs(a[0].co.z - b[0].co.z) < 0.5 and abs(a[0].co.z - a[1].co.z) < 0.5:
                f = self.paint.faces.new((a[0], a[1], b[1], b[0]))
                f.material_index = SLOT[paint]
                f.normal_update()
                if f.normal.z < 0:
                    f.normal_flip()

    # --- items ---------------------------------------------------------------------------------------------------
    def hull_text(self, side, y, z, view=90.0):
        """Placing function for lettering on the ship's side that reads correctly from outside.

        On a flared bow, letters projected straight across lean when seen from ahead. The strokes are slanted so that
        they stand upright for a viewer `view` degrees off the bow (90 is abeam: no correction)."""
        n = self.wall(side, y, z, "hull")[1]
        out, along = -n.z / max(abs(n.x), 0.2), -n.y / max(abs(n.x), 0.2)      # how x grows with height and going aft
        a = math.radians(view)
        lean = -math.cos(a) * out / (math.cos(a) * along + math.sin(a))
        return lambda u, v: self.wall(side, y + side * u + v * lean, z + v, "hull")

    def number(self, side, y, z, text="F-591", height=2.7, shade=0.0, view=55.0):
        place = self.hull_text(side, y, z, view)
        if shade:
            self.text(text, height, place, "black", 0.010, 0.05, (shade, -shade))
        self.text(text, height, place, "mark", 0.018, 0.05)

    def draft(self, side, y=None, draft=6.0, low=-1.0, high=2.4, follow=None, offset=0.9):
        """Six-inch numerals one foot apart, whose lower edge marks the draft, as on real hulls."""
        for foot in range(math.ceil((draft + low) / 0.3048), int((draft + high) / 0.3048) + 1):
            z = foot * 0.3048 - draft
            at = y
            if follow == "stem":
                at = self.cast((0.03, -400, max(z, -0.9 * draft)), (0, 1, 0), "hull")[0].y + offset
            self.text(str(foot), 0.1524, self.hull_text(side, at, z + 0.076), "mark", 0.012, 0.03)

    def anchor(self, side, y, below_deck=2.6, size=2.2, rust=0.45):
        z = self.deck(0, y)[0].z - below_deck
        m = self.on_wall(side, y, z, "hull")
        ring = m @ Matrix.Rotation(math.pi / 2, 4, "Y")            # z axis now points out of the hull
        r, s = 0.19 * size, size / 2.2
        self.lathe(ring, [(1.75 * r, -0.25), (1.70 * r, 0.04), (1.50 * r, 0.16), (1.22 * r, 0.17), (1.02 * r, 0.10), (0.92 * r, 0.015), (0.5 * r, 0.012)],
                   ["grey", "grey", "grey", "grey", "dark", "black"], 32)
        # Stockless anchor, housed: shank up the pipe, crown hard against the lower lip, flukes either side of the ring.
        drop = -1.70 * r - 0.10 * s
        self.box(m, (0.17 * s, 0, 0.42 * drop), (0.20 * s, 0.24 * s, -1.05 * drop), "iron", 0.85)
        self.tube([m @ Vector((0.13 * s, 0, 0.10 * s)), m @ Vector((0.02, 0, 0.26 * s))], 0.10 * s, "iron", 12)
        self.box(m, (0.17 * s, 0, drop - 0.05 * s), (0.38 * s, 1.30 * s, 0.40 * s), "iron", 0.94)
        self.tube([m @ Vector((0.19 * s, k * 0.98 * s, drop)) for k in (-1, -0.7, 0.7, 1)], [0.13 * s, 0.17 * s, 0.17 * s, 0.13 * s], "iron", 12)
        for k in (-1, 1):
            tilt = m @ Matrix.Translation((0.15 * s, k * 0.86 * s, drop)) @ Matrix.Rotation(0.06 * k, 4, "X")
            self.box(tilt, (0, 0, 0.30 * s), (0.22 * s, 0.34 * s, 0.70 * s), "iron", 0.82)
            self.box(tilt, (0, 0, 0.90 * s), (0.17 * s, 0.28 * s, 0.52 * s), "iron", 0.25)
        if rust:
            low = z + drop - 0.20 * s
            self.streak(side, y, low, 1.1 * s, min(3.6, low - 0.3), rust, 0.9)
            self.streak(side, y + 0.15 * s, low, 0.35 * s, min(4.4, low - 0.3), rust, 1.0)

    def capstan(self, x, y, height=1.05):
        p, _ = self.deck(x, y)
        m = Matrix.Translation(p)
        self.lathe(m, [(0.62, -0.1), (0.62, 0.12), (0.50, 0.16), (0.40, 0.34), (0.34, 0.55), (0.38, 0.78), (0.47, 0.90), (0.47, 0.98),
                       (0.30, height)], "grey", 24)
        for a in _span(0, 2 * math.pi, 8, endpoint=False):
            c = Vector((0.42 * math.cos(a), 0.42 * math.sin(a), 0.42))
            self.box(m @ Matrix.Translation(c) @ Matrix.Rotation(a, 4, "Z"), (-0.02, 0, 0), (0.07, 0.05, 0.42), "iron")

    def chain(self, start, end, bar=0.065):
        """Studded links lying on the deck, every second one on edge, from a deck pipe to the windlass."""
        a, b = Vector(start), Vector(end)
        length, pitch, points = (b - a).length, 4 * bar, []
        n = max(2, int(length / pitch))
        half, bend = bar, 1.3 * bar                     # straight half length, bend radius to the bar centre
        for i in range(n + 1):
            q = a.lerp(b, i / n)
            p, normal = self.deck(q.x, q.y)
            sway = 0.05 * math.sin(i * 0.55)
            points.append((p, normal, sway))
        for i in range(n):
            p, normal, sway = points[i]
            way = (points[i + 1][0] - p).normalized()
            across = normal.cross(way).normalized()
            centre = p + way * pitch / 2 + across * sway + normal * (1.35 * bar if i % 2 == 0 else 1.75 * bar)
            wide = (across + normal * 0.35).normalized() if i % 2 == 0 else (normal + across * 0.45).normalized()
            loop = [centre + way * ((half if math.cos(t) >= 0 else -half) + bend * math.cos(t)) + wide * bend * math.sin(t)
                    for t in _span(0, 2 * math.pi, 14, endpoint=False, shift=0.224)]
            self.tube(loop, bar / 2, "iron", 8, closed=True)
        p, normal = points[0][:2]
        self.lathe(self.frame(p, normal.cross(Vector((0, 1, 0))), normal), [(0.42, -0.1), (0.42, 0.14), (0.34, 0.20), (0.26, 0.16), (0.24, 0.03)],
                   ["grey", "grey", "dark", "black"], 20)

    def bollard(self, side, y, inset=1.1, x=None):
        if x is None:
            ex, _ = self.edge(side, y)
            x = ex - side * inset
        p, n = self.deck(x, y)
        m = self.frame(p, Vector((1, 0, 0)) - n * n.x, n)
        self.box(m, (0, 0, 0.01), (0.62, 1.55, 0.14), "grey")
        for k in (-1, 1):
            self.lathe(m @ Matrix.Translation((0, 0.45 * k, 0)), [(0.17, 0), (0.17, 0.56), (0.215, 0.60), (0.215, 0.67), (0.12, 0.71)], "grey", 18)

    def fairlead(self, side, y):
        ex, z = self.edge(side, y)
        m = Matrix.Translation((ex - side * 0.22, y, z))
        self.box(m, (0, 0, 0.03), (0.42, 1.1, 0.12), "grey")
        for k in (-1, 1):                                          # two horns with a gap for the rope
            pts = [Vector((0, 0.46 * k, 0.05)), Vector((0, 0.46 * k, 0.15)), Vector((0, 0.40 * k, 0.23)), Vector((0, 0.24 * k, 0.26)), Vector((0, 0.12 * k, 0.24))]
            self.tube([m @ q for q in pts], [0.08, 0.075, 0.07, 0.065, 0.045], "grey", 10)

    def breakwater(self, y, half=5.4, sweep=2.6, height=1.05):
        """V-shaped plate, point forward, with brackets on the sheltered side."""
        for side in (-1, 1):
            n, prev = 8, None
            for i in range(n + 1):
                t = i / n
                p = self.deck(side * half * t, y + sweep * t)[0]
                h = height * (1.0 - 0.35 * t ** 3)
                ring = [self.solid.verts.new(p + Vector((0, dy, dz))) for dy, dz in ((-0.02, -0.1), (0.02, -0.1), (-0.16, h), (-0.20, h))]
                if prev:
                    faces = [self.solid.faces.new((prev[a], prev[b], ring[b], ring[a])) for a, b in ((0, 1), (1, 2), (2, 3), (3, 0))]
                    self._slot(faces, "grey")
                if i in (0, n):
                    self._slot([self.solid.faces.new(ring)], "grey")
                if i % 2 == 1:
                    m = Matrix.Translation(p)
                    pts = [m @ Vector((dx, dy, dz)) for dx in (-0.015, 0.015) for dy, dz in ((0, -0.05), (0.65, -0.05), (-0.12, 0.85 * h))]
                    v = [self.solid.verts.new(q) for q in pts]
                    self._slot([self.solid.faces.new([v[k] for k in ids]) for ids in ((0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5))], "grey")
                prev = ring

    def vls(self, y, across=4, along=2, x=0.0, height=0.28):
        """Launcher hatches in eight-cell modules, two cells wide and four long, with the exhaust strip between them."""
        w, l = 2.15, 3.55
        half, deep = across * w / 2, along * l / 2
        front, rear = self.deck(x, y - deep)[0], self.deck(x, y + deep)[0]
        m = self.frame((front + rear) / 2, Vector((1, 0, 0)), Vector((0, front.z - rear.z, rear.y - front.y)))
        self.box(m, (0, 0, height / 2 - 0.35), (2 * half + 0.5, 2 * deep + 0.5, height + 0.7), "deck")
        for i in range(across):
            for j in range(along):
                c = Vector(((i + 0.5) * w - half, (j + 0.5) * l - deep, height))
                self.box(m, c + Vector((0, 0, 0.02)), (w - 0.10, l - 0.10, 0.06), "grey")
                self.box(m, c + Vector((0, 0, 0.06)), (0.26, l - 0.5, 0.05), "dark")
                for a in (-1, 1):
                    for b in range(4):
                        h = c + Vector((a * 0.60, (b - 1.5) * 0.83, 0.085))
                        self.box(m, h, (0.70, 0.70, 0.09), "pale", 0.94)
                        self.box(m, h + Vector((a * 0.375, 0, 0.0)), (0.08, 0.34, 0.08), "iron")
        return m, half, deep

    def door(self, side, y, z, width=0.78, height=1.70, on="house"):
        """Watertight door. z is the walking level, the sill sits 0.25 m above it."""
        m = self.on_wall(side, y, z + 0.25 + height / 2, on)
        w, h = width / 2 + 0.06, height / 2 + 0.06
        for at, size in (((0.0, w, 0), (0.16, 0.08, 2 * h + 0.08)), ((0.0, -w, 0), (0.16, 0.08, 2 * h + 0.08)),
                         ((0.0, 0, h), (0.16, 2 * w, 0.08)), ((0.0, 0, -h), (0.16, 2 * w, 0.08))):
            self.box(m, at, size, "pale")
        self.box(m, (0.0, 0, 0), (0.09, width, height), "grey")
        for k in (-1, 1):                                          # stiffeners pressed into the panel
            self.box(m, (0.05, 0, 0.42 * k * height / 1.7), (0.025, 0.72 * width, 0.10), "grey")
        for zz in (-0.62, -0.2, 0.2, 0.62):
            self.box(m, (0.085, width / 2 - 0.03, zz * height / 1.7), (0.05, 0.17, 0.045), "iron")
        for zz in (-0.55, 0.55):
            self.box(m, (0.075, -width / 2, zz * height / 1.7), (0.05, 0.14, 0.12), "iron")

    def vent(self, side, y, z, width=1.1, height=0.8, slats=9, on="house"):
        m = self.on_wall(side, y, z, on)
        for at, size in (((0.03, width / 2, 0), (0.18, 0.06, height + 0.06)), ((0.03, -width / 2, 0), (0.18, 0.06, height + 0.06)),
                         ((0.03, 0, height / 2), (0.18, width, 0.06)), ((0.03, 0, -height / 2), (0.18, width, 0.06))):
            self.box(m, at, size, "pale")
        self.box(m, (0.0, 0, 0), (0.04, width, height), "black")
        for i in range(slats):
            zz = ((i + 0.5) / slats - 0.5) * height
            self.box(m @ Matrix.Translation((0.065, 0, zz)) @ Matrix.Rotation(0.75, 4, "Y"), (0, 0, 0), (0.11, width - 0.03, 0.012), "pale")

    def raft(self, side, y, count=1, pitch=1.95, inset=0.62, lift=0.62, on="hull", x=None):
        for i in range(count):
            at = y + i * pitch
            if x is None:
                ex, z = self.edge(side, at)
                cx = ex - side * inset
            else:
                cx = side * x
                z = self.deck(cx, at, on)[0].z
            m = self.frame((cx, at, z + lift), Vector((1, 0, 0)), Vector((0, 1, 0)))
            r, half = 0.34, 0.76
            self.lathe(m, [(0.16, -half), (0.29, -half + 0.05), (r, -half + 0.16), (r, -0.03), (r + 0.02, -0.03), (r + 0.02, 0.03), (r, 0.03),
                           (r, half - 0.16), (0.29, half - 0.05), (0.16, half)], "white", 24)
            for k in (-0.42, 0.42):
                self.lathe(m, [(r - 0.02, k - 0.03), (r + 0.012, k - 0.03), (r + 0.012, k + 0.03), (r - 0.02, k + 0.03)], "dark", 24, cap=False)
                base = Matrix.Translation((cx, at + k, z))
                for s in (-1, 1):
                    self.tube([base @ Vector((s * 0.34, 0, -0.08)), base @ Vector((s * 0.24, 0, lift - 0.245))], 0.028, "grey")
                self.tube([base @ Vector((-0.30, 0, lift - 0.40)), base @ Vector((0.30, 0, lift - 0.40))], 0.025, "grey")

    def buoy(self, side, y, z, radius=0.30, on="house"):
        m = self.on_wall(side, y, z, on)
        c = m @ Vector((0.10, 0, 0))
        _, right, up = (m.col[i].to_3d() for i in range(3))
        n = 32
        faces = self.tube([c + radius * (math.cos(t) * right + math.sin(t) * up) for t in _span(0, 2 * math.pi, n, endpoint=False)],
                          0.062, "orange", 10, closed=True)
        for i, f in enumerate(faces):
            if (i // 10) % 8 < 2:
                f.material_index = SLOT["white"]
        self.box(m, (0.02, 0, radius), (0.18, 0.12, 0.06), "grey")
        self.box(m, (0.02, 0, -radius - 0.02), (0.18, 0.22, 0.05), "grey")

    def whip(self, x, y, height=8.0, lean=0.05, on="any", above=80.0):
        p = self.deck(x, y, on, above)[0]
        m = Matrix.Translation(p)
        self.lathe(m, [(0.16, -0.05), (0.16, 0.05), (0.07, 0.10), (0.10, 0.18), (0.06, 0.24), (0.10, 0.32), (0.06, 0.38), (0.06, 0.55)], "pale", 12)
        t = _span(0, 1, 9)
        away = math.copysign(1, x) if x else 1
        self.tube([p + Vector((away * lean * height * s, 0.10 * height * s ** 2.2, 0.5 + height * s)) for s in t], [0.030 - 0.020 * s for s in t], "wire")

    def sensor(self, x, y, kind="dome", on="any", above=80.0, size=1.0):
        p = self.deck(x, y, on, above)[0]
        m = Matrix.Translation(p) @ Matrix.Scale(size, 4)
        self.lathe(m, [(0.24, -0.05), (0.24, 0.06), (0.12, 0.10), (0.11, 0.85), (0.20, 0.92), (0.20, 0.98)], "pale", 16)
        top = m @ Matrix.Translation((0, 0, 0.98))
        if kind == "dome":
            self.lathe(top, [(0.30, 0), (0.33, 0.10), (0.33, 0.28)] + [(0.33 * math.cos(a), 0.28 + 0.33 * math.sin(a)) for a in _span(0.25, 1.45, 6)], "white", 24)
        elif kind == "camera":                                     # electro-optical sight: yoke with two windows
            self.box(top, (0, 0, 0.0), (0.72, 0.24, 0.07), "pale")
            self.box(top, (0, 0, 0.30), (0.54, 0.40, 0.46), "grey")
            for k in (-1, 1):
                self.box(top, (k * 0.31, 0, 0.22), (0.10, 0.22, 0.52), "pale")
                self.lathe(top @ Matrix.Translation((k * 0.12, -0.19, 0.32)) @ Matrix.Rotation(math.pi / 2, 4, "X"),
                           [(0.095, 0), (0.095, 0.05), (0.075, 0.05), (0.07, 0.02)], ["pale", "pale", "black"], 16)
        else:                                                      # signal lamp
            self.box(top, (0, 0, 0.0), (0.58, 0.10, 0.07), "grey")
            self.lathe(top @ Matrix.Translation((0, 0.18, 0.28)) @ Matrix.Rotation(math.pi / 2, 4, "X"),
                       [(0.10, 0), (0.24, 0.08), (0.25, 0.36), (0.22, 0.36), (0.20, 0.30)], ["grey", "grey", "grey", "white"], 20)
            for k in (-1, 1):
                self.box(top, (k * 0.27, 0, 0.15), (0.04, 0.08, 0.34), "grey")

    def halyard(self, start, end, sag=0.006, radius=0.012, land=True, flags=0):
        a, b = Vector(start), Vector(end)
        if land:
            b = self.deck(b.x, b.y, "any", b.z)[0]
        drop = sag * (b - a).length
        pts = [a.lerp(b, t) - UP * drop * 4 * t * (1 - t) for t in _span(0, 1, 12)]
        self.tube(pts, radius, "wire", 6)
        if land:
            self.box(Matrix.Translation(b), (0, 0, 0.0), (0.16, 0.16, 0.12), "grey")

    def scupper(self, side, y, below_deck=0.75, rust=None, length=None):
        z = self.edge(side, y)[1] - below_deck
        m = self.on_wall(side, y, z, "hull")
        self.box(m, (0.0, 0, 0.09), (0.12, 0.42, 0.04), "grey")
        self.box(m, (0.0, 0, 0), (0.03, 0.34, 0.13), "black")
        length = length or float(self.rng.uniform(1.6, 4.6))
        self.streak(side, y, z - 0.05, float(self.rng.uniform(0.35, 0.8)), min(length, z - 0.4), float(self.rng.uniform(0.5, 1.0)),
                    rust if rust is not None else float(self.rng.choice((0.1, 0.35, 0.9))))

    def stain(self, side, y, z, width=0.5, length=2.5, amount=0.5, rust=0.2, on="any"):
        self.streak(side, y, z, width, length, amount, rust, on)

    def ring(self, x, y, radius, width=0.12, paint="yellow", start=0.0, end=360.0):
        self.strip([(x + radius * math.cos(math.radians(a)), y + radius * math.sin(math.radians(a))) for a in _span(start, end, 65)],
                   width, paint, "hull")

    def line(self, points, width=0.10, paint="white", on="hull", dashes=0.0):
        pts = [tuple(p) for p in points]
        if not dashes:
            return self.strip(pts, width, paint, on)
        for a, b in zip(pts, pts[1:]):
            a, b = Vector(a), Vector(b)
            n = max(1, int((b - a).length / (2 * dashes)))
            for i in range(n):
                self.strip([a.lerp(b, i / n), a.lerp(b, (i + 0.55) / n)], width, paint, on)

    def label(self, x, y, text, height=0.5, paint="yellow", turn=0.0, on="hull"):
        """Lettering painted on a deck. turn 0 reads from aft looking forward."""
        a = math.radians(turn + 180)
        self.text(text, height, lambda u, v: (self.deck(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a), on)[0], UP), paint, 0.014)

    def light(self, color, at, way, power=6.0, screen=True, on="any"):
        """Navigation light: lens, housing and for sidelights the screen that hides them from the other side."""
        p, n = self.cast(at, way, on)
        flat = Vector((n.x, n.y, 0)).normalized() if abs(n.z) < 0.95 else Vector((0, -1, 0))
        m = self.frame(p, flat, UP)
        rgb = {"red": (1.0, 0.03, 0.02), "green": (0.02, 1.0, 0.25), "white": (1.0, 0.86, 0.66)}[color]
        self.box(m, (0.10, 0, -0.14), (0.40, 0.34, 0.06), "grey")
        self.lathe(m @ Matrix.Translation((0.20, 0, -0.12)), [(0.09, 0), (0.09, 0.05)], "dark", 14)
        self.lathe(m @ Matrix.Translation((0.20, 0, 0.13)), [(0.09, 0), (0.09, 0.05), (0.03, 0.08)], "dark", 14)
        self.tube([m @ Vector((0.10, 0, -0.13)), m @ Vector((0.095, 0, 0.16)), m @ Vector((0.20, 0, 0.17))], 0.014, "grey", 8)
        if screen:                                                 # wall behind the lamp, so it shines ahead and abeam only
            aft = 1 if m.col[1].y > 0 else -1
            self.box(m, (0.14, aft * 0.22, 0.03), (0.46, 0.03, 0.44), "black")
        self.lights.append((m @ Vector((0.20, 0, 0.03)), rgb, power, color))

    def gun(self, y, x=0.0, scale=1.0, elevation=9.0, train=0.0):
        """Medium naval gun in a faceted low-reflection shield, about 127 mm at scale 1. Points ahead at train 0."""
        p, _ = self.deck(x, y)
        m = Matrix.Translation(p) @ Matrix.Rotation(math.radians(train), 4, "Z") @ Matrix.Scale(scale, 4)
        self.lathe(m, [(2.05, -0.25), (2.05, 0.10), (1.88, 0.14), (1.80, 0.34)], "grey", 48)
        for a in _span(0, 2 * math.pi, 28, endpoint=False):
            self.lathe(m @ Matrix.Translation((1.965 * math.cos(a), 1.965 * math.sin(a), 0.10)), [(0.035, 0), (0.035, 0.045)], "grey", 6)
        # Plan rings from deck to roof: front half width and y, forward side corner, rear side corner, rear half width and y.
        plan = [(0.30, 0.95, -2.00, 1.72, -1.00, 1.72, 1.15, 1.10, 1.95), (0.95, 1.00, -2.30, 1.92, -1.05, 1.92, 1.25, 1.25, 2.20),
                (2.25, 0.66, -1.25, 1.42, -0.45, 1.42, 1.00, 0.95, 1.70), (2.62, 0.50, -0.70, 1.10, -0.12, 1.10, 0.80, 0.72, 1.30)]
        shell, rings = bmesh.new(), []
        for z, fx, fy, ax, ay, bx_, by, rx, ry in plan:
            half = [(fx, fy), (ax, ay), (bx_, by), (rx, ry)]
            rings.append([Vector((u, v, z)) for u, v in half + [(-u, v) for u, v in reversed(half)]])
        verts = [[shell.verts.new(q) for q in ring] for ring in rings]
        for low, high in zip(verts, verts[1:]):
            for k in range(8):
                shell.faces.new((low[k], low[(k + 1) % 8], high[(k + 1) % 8], high[k]))
        shell.faces.new(verts[0][::-1])
        shell.faces.new(verts[-1])
        bmesh.ops.bevel(shell, geom=list(shell.edges), offset=0.055, segments=3, profile=0.5, affect="EDGES")
        copy = {v: self.solid.verts.new(m @ v.co) for v in shell.verts}
        self._slot([self.solid.faces.new([copy[v] for v in f.verts]) for f in shell.faces], "pale")
        shell.free()

        def face(i, k):
            """Frame on shield face k between rings i and i + 1: x outward, z up the slope."""
            a, b, c, d = rings[i][k], rings[i][(k + 1) % 8], rings[i + 1][(k + 1) % 8], rings[i + 1][k]
            n = (b - a).cross(d - a).normalized()
            mid = (a + b + c + d) / 4
            return m @ self.frame(mid, n if n.dot(mid - Vector((0, 0, 1.4))) > 0 else -n, UP)
        front = face(1, 7)
        self.box(front, (0.0, 0, 0.0), (0.05, 0.62, 1.36), "black")                     # slot the barrel moves in
        for k in (-1, 1):
            self.box(front, (0.02, 0.36 * k, 0), (0.10, 0.09, 1.50), "pale")
        for k in (-1, 1):
            self.box(front, (0.02, 0, 0.72 * k), (0.10, 0.70, 0.09), "pale")
        tilt = m @ Matrix.Translation((0, -0.95, 1.52)) @ Matrix.Rotation(math.pi / 2 - math.radians(elevation), 4, "X")
        drum = m @ Matrix.Translation((-0.27, -1.28, 1.52)) @ Matrix.Rotation(math.pi / 2, 4, "Y")
        self.lathe(drum, [(0.44, 0), (0.44, 0.54)], "grey", 28)
        self.lathe(tilt, [(0.27, 0.2), (0.27, 1.05), (0.235, 1.12), (0.225, 1.95), (0.175, 2.10), (0.165, 3.1), (0.150, 3.14), (0.118, 5.6),
                          (0.112, 6.55), (0.150, 6.62), (0.150, 7.05), (0.135, 7.10), (0.066, 7.10), (0.064, 6.95)],
                   ["grey"] * 12 + ["black"], 28)
        for h in (0.75, 1.55, 2.05):
            self.lathe(tilt, [(0.16, h), (0.285 if h < 1 else 0.245 if h < 2 else 0.2, h), (0.285 if h < 1 else 0.245 if h < 2 else 0.2, h + 0.05), (0.16, h + 0.05)], "grey", 28, cap=False)
        rear = face(1, 3)                                                                # crew door, dogs and hinges
        for at, size in (((0.03, 0, 0), (0.07, 0.80, 1.05)), ((0.065, 0, 0), (0.05, 0.68, 0.93))):
            self.box(rear, at, size, "pale")
        for z in (-0.32, 0.0, 0.32):
            self.box(rear, (0.105, 0.29, z), (0.05, 0.16, 0.045), "iron")
            self.box(rear, (0.09, -0.36, z), (0.05, 0.10, 0.12), "iron")
        for k in (1, 5):                                                                 # both flanks: service covers, louvre, rail
            f = face(1, k)
            for y_, w in ((-0.40, 0.50), (0.27, 0.72)):
                self.box(f, (0.012, y_, -0.12), (0.05, w, 0.72), "pale")
                for a in (-1, 1):
                    for b in (-1, 1):
                        self.lathe(f @ Matrix.Translation((0.03, y_ + a * (w / 2 - 0.05), -0.12 + b * 0.31)) @ Matrix.Rotation(math.pi / 2, 4, "Y"), [(0.02, 0), (0.02, 0.025)], "iron", 6)
            self.tube([f @ Vector(q) for q in ((0, -0.55, 0.44), (0.10, -0.55, 0.44), (0.10, 0.55, 0.44), (0, 0.55, 0.44))], 0.016, "grey", 8)
            low = face(0, k)
            self.box(low, (0.01, 0.35, 0.0), (0.05, 0.80, 0.34), "black")
            for i in range(5):
                self.box(low @ Matrix.Translation((0.045, 0.35, -0.13 + 0.065 * i)) @ Matrix.Rotation(0.7, 4, "Y"), (0, 0, 0), (0.07, 0.80, 0.010), "pale")
        for a in (-0.75, 0.75):                                                          # roof: lifting eyes, hatch, vent cowl
            for b in (0.05, 0.62):
                self.tube([m @ Vector((a + dx, b, 2.60 + dz)) for dx, dz in ((-0.07, 0), (-0.06, 0.09), (0, 0.13), (0.06, 0.09), (0.07, 0))], 0.018, "grey", 8)
        self.lathe(m @ Matrix.Translation((0.30, 0.38, 2.60)), [(0.31, -0.03), (0.31, 0.05), (0.27, 0.08), (0.05, 0.09)], "pale", 28)
        self.lathe(m @ Matrix.Translation((-0.42, 0.45, 2.60)), [(0.13, -0.03), (0.13, 0.14), (0.20, 0.16), (0.20, 0.23), (0.10, 0.28)], "pale", 20)

    def panel(self, side, y, z, width=6.0, height=2.6, depth=0.26, tiles=0.62, on="house"):
        """Equipment panel or flat radar face: rounded body, bolted border, tiled front, hinges, handles and lugs."""
        m = self.on_wall(side, y, z, on)
        for k, l in ((-1, -1), (-1, 1), (1, -1), (1, 1)):                                # stand on the wall even if it bends
            q = m @ Vector((3.0, k * width * 0.45, l * height * 0.45))
            self.cast(q, -m.col[0].to_3d(), on)
        self.box(m, (depth / 2 - 0.15, 0, 0), (depth + 0.30, width, height), "grey")
        for k in (-1, 1):
            self.box(m, (depth, 0, k * (height / 2 - 0.09)), (0.07, width - 0.02, 0.16), "pale")
            self.box(m, (depth, k * (width / 2 - 0.09), 0), (0.07, 0.16, height - 0.34), "pale")
        bolt = m @ Matrix.Translation((depth + 0.03, 0, 0))
        turn = Matrix.Rotation(math.pi / 2, 4, "Y")
        spots = [(u, k * (height / 2 - 0.09)) for k in (-1, 1) for u in _span(-width / 2 + 0.09, width / 2 - 0.09, max(3, round(width / 0.34)))]
        spots += [(k * (width / 2 - 0.09), v) for k in (-1, 1) for v in _span(-height / 2 + 0.40, height / 2 - 0.40, max(2, round(height / 0.34) - 1))]
        for u, v in spots:
            self.lathe(bolt @ Matrix.Translation((0, u, v)) @ turn, [(0.026, 0), (0.026, 0.022)], "grey", 6)
        w, h = width - 0.40, height - 0.40
        nx, nz = max(1, round(w / tiles)), max(1, round(h / tiles))
        for i in range(nx):
            for j in range(nz):
                self.box(m, (depth + 0.004, (i + 0.5) / nx * w - w / 2, (j + 0.5) / nz * h - h / 2), (0.035, w / nx - 0.022, h / nz - 0.022), "pale")
        for u in _span(-0.36 * width, 0.36 * width, max(2, round(width / 2))):
            self.box(m, (depth * 0.55, u, height / 2 + 0.03), (0.16, 0.22, 0.10), "iron")
            self.tube([m @ Vector((depth * 0.55 + 0.05, u - 0.15, height / 2 + 0.06)), m @ Vector((depth * 0.55 + 0.05, u + 0.15, height / 2 + 0.06))], 0.028, "iron", 10)
        for k in (-1, 1):
            u = k * 0.30 * width
            self.tube([m @ Vector(q) for q in ((depth * 0.4, u - 0.14, -height / 2), (depth * 0.4, u - 0.14, -height / 2 - 0.10), (depth * 0.4, u + 0.14, -height / 2 - 0.10),
                                              (depth * 0.4, u + 0.14, -height / 2))], 0.014, "iron", 8)

    def _along(self, side, path, off, on, step=0.4):
        """Points a fixed distance off a wall, following (y, z) corners."""
        out = []
        for (y0, z0), (y1, z1) in zip(path, path[1:]):
            n = max(1, math.ceil(math.hypot(y1 - y0, z1 - z0) / step))
            for i in range(n + (1 if (y1, z1) == tuple(path[-1]) else 0)):
                p, normal = self.wall(side, y0 + (y1 - y0) * i / n, z0 + (z1 - z0) * i / n, on)
                if out and (p - out[-1][0]).length > 3 * step:
                    raise Miss()                                                         # the wall ends or steps back here
                out.append((p, normal))
        return [(p + n * off, n) for p, n in out]

    def ladder(self, side, y, low, high, width=0.40, on="house"):
        """Fixed rung ladder on a wall between two heights."""
        path = self._along(side, [(y, low), (y, high)], 0.0, on, 0.3)
        m = self.on_wall(side, y, (low + high) / 2, on)
        right = m.col[1].to_3d()
        for k in (-1, 1):
            self.tube([p + n * 0.17 + right * k * width / 2 for p, n in path], 0.022, "pale", 8)
            for p, n in path[1::6]:
                foot = p + right * k * width / 2
                self.tube([foot - n * 0.03, foot + n * 0.17], 0.018, "pale", 6)
        for p, n in path:
            self.tube([p + n * 0.17 - right * width / 2, p + n * 0.17 + right * width / 2], 0.014, "pale", 6)

    def conduit(self, side, path, count=3, pitch=0.075, radius=0.022, on="house"):
        """Bundle of cable pipes along (y, z) corners of a wall, with clamps and a junction box at each end."""
        line = self._along(side, [tuple(q) for q in path], 0.05, on)
        for i in range(count):
            pts = []
            for j, (p, n) in enumerate(line):
                way = (line[min(j + 1, len(line) - 1)][0] - line[max(j - 1, 0)][0]).normalized()
                pts.append(p + n.cross(way).normalized() * (i - (count - 1) / 2) * pitch)
            self.tube(pts, radius, "grey", 8)
        for j in range(1, len(line) - 1, 3):
            p, n = line[j]
            way = (line[j + 1][0] - line[j - 1][0]).normalized()
            self.box(self.frame(p, n, way), (-0.012, 0, 0), (0.085, count * pitch + 0.07, 0.045), "pale")
        for p, n in (line[0], line[-1]):
            self.box(self.frame(p, n, UP), (0.03, 0, 0), (0.20, 0.36, 0.44), "pale")
            self.box(self.frame(p, n, UP), (0.135, 0, 0), (0.02, 0.30, 0.38), "grey")

    def flood(self, side, y, z, on="house"):
        """Working light on a bracket, switched off."""
        m = self.on_wall(side, y, z, on)
        self.box(m, (0.0, 0, 0), (0.06, 0.16, 0.22), "grey")
        self.tube([m @ Vector(q) for q in ((0.0, 0, 0.04), (0.34, 0, 0.10), (0.42, 0, 0.02))], 0.022, "grey", 8)
        lamp = m @ Matrix.Translation((0.44, 0, -0.08)) @ Matrix.Rotation(0.7, 4, "Y")
        self.box(lamp, (0, 0, 0), (0.18, 0.38, 0.26), "grey")
        self.box(lamp, (0.095, 0, 0), (0.02, 0.32, 0.20), "white")

    def flag(self, top, size=(3.3, 2.2), fly=(0.7, 0.7), image=None, seed=0):
        length, height = size
        nu, nv = 60, 40
        way = Vector((*fly, 0)).normalized()
        side = way.cross(UP)
        u, v = np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1))
        grow = u ** 0.75
        wave = 0.17 * grow * np.sin(2 * math.pi * (1.35 * u - 0.28 * v) + 0.6 + seed) + 0.055 * grow * np.sin(2 * math.pi * (3.1 * u + 0.35 * v) + 1.9)
        wave += 0.05 * u * np.sin(2 * math.pi * (0.8 * v + 0.5 * u))
        run_ = length * (0.955 * u - 0.012 * np.sin(4 * math.pi * 1.35 * u))
        drop = -height * v - length * (0.10 * u ** 1.6 + 0.02 * u * np.sin(2 * math.pi * 1.35 * u + 0.4)) + 0.03 * height * np.sin(math.pi * v) * (1 - u)
        base, a, b = np.array(top, float), np.array(way), np.array(side)
        co = base + run_[..., None] * a + (wave * length / 3.3)[..., None] * b + drop[..., None] * np.array((0, 0, 1.0))
        mesh = bpy.data.meshes.new("Naval kit flag")
        w = nu + 1
        faces = [(j * w + i, (j + 1) * w + i, (j + 1) * w + i + 1, j * w + i + 1) for j in range(nv) for i in range(nu)]
        mesh.from_pydata(co.reshape(-1, 3).tolist(), [], faces)
        uv = mesh.uv_layers.new(name="UVMap")
        crop = 1.0                                                 # fill the cloth without stretching the design
        if image and os.path.isfile(os.path.abspath(bpy.path.abspath(image))):
            picture = bpy.data.images.load(os.path.abspath(bpy.path.abspath(image)), check_existing=True)
            crop = (picture.size[0] / max(picture.size[1], 1)) / (length / height)
        flat = np.stack([0.5 + (u - 0.5) * min(1 / crop, 1), 0.5 + (0.5 - v) * min(crop, 1)], -1).reshape(-1, 2)
        uv.data.foreach_set("uv", flat[np.array(faces).ravel()].ravel().astype(np.float32))
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        mesh.materials.append(_cloth(image))
        self.extra.append(mesh)
        for v_ in (0.02, 0.98):                                    # snap hooks to the halyard on the staff
            p = Vector(base) - UP * height * v_
            self.tube([p - way * 0.10, p + way * 0.02], 0.014, "iron", 6)


def _cloth(image):
    mat = bx.tag(bpy.data.materials.new("Naval flag"), KEY)
    tree, body = mat.node_tree, mat.node_tree.nodes["Principled BSDF"]
    new, link = tree.nodes.new, tree.links.new
    body.inputs["Roughness"].default_value = 0.85
    body.inputs["Sheen Weight"].default_value, body.inputs["Sheen Roughness"].default_value = 0.35, 0.4
    through, mix = new("ShaderNodeBsdfTranslucent"), new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.32                            # light bunting lets about a third of the light through
    if image:
        path = os.path.abspath(bpy.path.abspath(image))
        if not os.path.isfile(path):
            raise ValueError(f"flag image not found: {path}")
        tex = new("ShaderNodeTexImage")
        tex.image, tex.extension = bpy.data.images.load(path, check_existing=True), "EXTEND"
        dull = new("ShaderNodeVectorMath")                        # dyed cloth never reaches the pure white of a screen file
        dull.operation = "MULTIPLY_ADD"
        dull.inputs[1].default_value, dull.inputs[2].default_value = (0.70, 0.70, 0.68), (0.012, 0.012, 0.012)
        link(tex.outputs["Color"], dull.inputs[0])
        link(dull.outputs[0], body.inputs["Base Color"])
        link(dull.outputs[0], through.inputs["Color"])
    else:
        body.inputs["Base Color"].default_value = through.inputs["Color"].default_value = (0.7, 0.7, 0.68, 1)
    weave, bump = new("ShaderNodeTexNoise"), new("ShaderNodeBump")
    weave.inputs["Scale"].default_value = 60
    link(new("ShaderNodeTexCoord").outputs["Object"], weave.inputs["Vector"])
    link(weave.outputs["Factor"], bump.inputs["Height"])
    bump.inputs["Distance"].default_value = 0.002
    link(bump.outputs[0], body.inputs["Normal"])
    out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    link(body.outputs[0], mix.inputs[1])
    link(through.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])
    return mat


def _paints():
    made = []
    for name, (rgb, rough, metal) in PAINTS.items():
        m = bx.tag(bpy.data.materials.new("Kit " + name), KEY)
        tree, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
        b.inputs["Metallic"].default_value = metal
        new, link = tree.nodes.new, tree.links.new
        # Slightly uneven paint, so new parts do not look cleaner than an aged ship.
        n, tone, gloss = new("ShaderNodeTexNoise"), new("ShaderNodeVectorMath"), new("ShaderNodeMapRange")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 1.3, 6
        link(new("ShaderNodeNewGeometry").outputs["Position"], n.inputs["Vector"])
        amount = new("ShaderNodeMapRange")
        for r, lo, hi in ((amount, *((0.92, 1.04) if name == "mark" else (0.78, 1.18))), (gloss, max(rough - 0.12, 0.05), min(rough + 0.14, 1.0))):
            link(n.outputs["Factor"], r.inputs[0])
            for i, v in ((1, 0.3), (2, 0.7), (3, lo), (4, hi)):
                r.inputs[i].default_value = v
        tone.operation = "SCALE"
        tone.inputs[0].default_value = rgb
        link(amount.outputs[0], tone.inputs["Scale"])
        link(tone.outputs[0], b.inputs["Base Color"])
        link(gloss.outputs[0], b.inputs["Roughness"])
        made.append(m)
    return made


def _stain():
    mat = bx.tag(bpy.data.materials.new("Kit streaks"), KEY)
    tree, body = mat.node_tree, mat.node_tree.nodes["Principled BSDF"]
    new, link = tree.nodes.new, tree.links.new

    def math_(op, a, b=0.0, c=0.0):
        n = new("ShaderNodeMath")
        n.operation, n.use_clamp = op, True
        for s, v in zip(n.inputs, (a, b, c)):
            if isinstance(v, bpy.types.NodeSocket):
                link(v, s)
            else:
                s.default_value = v
        return n.outputs[0]

    def attribute(name):
        n = new("ShaderNodeAttribute")
        n.attribute_name = name
        return n.outputs["Fac"]
    uv = new("ShaderNodeSeparateXYZ")
    link(new("ShaderNodeUVMap").outputs[0], uv.inputs[0])
    squash = new("ShaderNodeVectorMath")
    squash.operation = "MULTIPLY"
    link(new("ShaderNodeNewGeometry").outputs["Position"], squash.inputs[0])
    squash.inputs[1].default_value = (9.0, 9.0, 0.30)             # long vertical runs
    runs = new("ShaderNodeTexNoise")
    runs.inputs["Detail"].default_value, runs.inputs["Scale"].default_value = 3, 1.0
    link(squash.outputs[0], runs.inputs["Vector"])
    side = math_("MULTIPLY", math_("MULTIPLY", uv.outputs[0], math_("SUBTRACT", 1.0, uv.outputs[0])), 4.0)
    side = math_("POWER", side, 0.8)
    fade = math_("POWER", uv.outputs[1], 1.1)
    start = math_("MULTIPLY", math_("SUBTRACT", 1.0, uv.outputs[1]), 25.0)  # soft first centimetres
    lines = new("ShaderNodeMapRange")
    link(runs.outputs["Factor"], lines.inputs[0])
    for i, v in ((1, 0.36), (2, 0.60)):
        lines.inputs[i].default_value = v
    alpha = math_("MULTIPLY", math_("MULTIPLY", side, fade), math_("MULTIPLY_ADD", lines.outputs[0], 0.85, 0.15))
    link(math_("MULTIPLY", math_("MULTIPLY", alpha, start), attribute("amount")), body.inputs["Alpha"])
    tint = new("ShaderNodeMix")
    tint.data_type = "RGBA"
    link(attribute("rust"), tint.inputs[0])
    tint.inputs[6].default_value, tint.inputs[7].default_value = (0.030, 0.028, 0.026, 1), (0.13, 0.042, 0.014, 1)
    link(tint.outputs[2], body.inputs["Base Color"])
    body.inputs["Roughness"].default_value = 0.8
    return mat


ITEMS = ("number", "draft", "anchor", "capstan", "chain", "bollard", "fairlead", "breakwater", "vls", "door", "vent", "raft", "buoy", "whip",
         "sensor", "gun", "panel", "ladder", "conduit", "flood", "halyard", "scupper", "stain", "ring", "line", "label", "light", "flag")


def run(hull="Hull", house=None, layout=None, number=None, flag=None, only=None, streaks=1.0, lights=True, seed=0, remove=False):
    bx.object_mode()
    scene = bpy.context.scene
    if remove:
        names = [o.name for o in scene.objects if bx.owns(o, KEY)]
        bx.clear_generated(KEY)
        return {"ok": True, "removed": names}
    if not math.isfinite(streaks) or not 0 <= streaks <= 2:
        raise ValueError("streaks must be 0-2")
    if abs(scene.unit_settings.scale_length - 1) > 1e-6:
        raise ValueError("needs a scene where 1 unit is 1 metre")
    body = bx.resolve_object(hull)
    parts = [bx.resolve_object(n) for n in ([house] if isinstance(house, str) else house or [])]
    if any(o.type != "MESH" or bx.owns(o, KEY) for o in [body, *parts]):
        raise ValueError("hull and house must be meshes that this tool did not make")
    if layout is None or isinstance(layout, str):
        path = os.path.abspath(bpy.path.abspath(layout or LAYOUT))
        if not os.path.isfile(path):
            raise ValueError(f"layout not found: {path}")
        with open(path, encoding="utf-8") as f:
            layout = json.load(f)
    items = layout.get("items") if isinstance(layout, dict) else layout
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ValueError('the layout needs a list "items" of objects')
    unknown = sorted({str(i.get("item")) for i in items} - set(ITEMS) | set(only or []) - set(ITEMS))
    if unknown:
        raise ValueError(f"unknown items {unknown}. Use {', '.join(ITEMS)}")
    bpy.context.view_layer.update()
    kit = Kit(body, parts, seed, streaks)
    placed, missed = {}, []
    try:
        for item in items:
            args = {k: v for k, v in item.items() if k not in ("item", "side", "at_y", "note")}
            kind, side = item["item"], item.get("side")
            if only and kind not in only or kind == "light" and not lights:
                continue
            if kind == "number" and number is not None:
                args["text"] = str(number)
            if kind == "flag" and flag:
                args["image"] = flag
            sides = (1, -1) if side == "both" else (side,)
            if side not in (None, 1, -1, "both", "front", "aft"):
                raise ValueError(f"{kind}: side must be 1 (port), -1 (starboard), both, front or aft")
            for s in sides:
                for y in item.get("at_y", [None]):
                    call = dict(args)
                    if y is not None:
                        call["y"] = y
                    if s is not None:
                        call["side"] = s
                        # mirror free positions for items that take x instead of a side
                        if kind in ("whip", "sensor", "capstan", "chain", "halyard", "light", "line"):
                            call.pop("side")
                            _mirror(call, s)
                            if kind == "light" and side == "both":
                                call["color"] = "red" if s == 1 else "green"
                    try:
                        getattr(kit, kind)(**call)
                        placed[kind] = placed.get(kind, 0) + 1
                    except Miss:
                        missed.append({"item": kind, **({"side": s} if s else {}), **({"y": y} if y is not None else {})})
                    except TypeError as e:
                        raise ValueError(f"{kind}: {e}") from None
        made = _finish(kit, scene, body)
    finally:
        for bm in (kit.solid, kit.paint, kit.decal):
            bm.free()
    result = {"ok": True, "objects": made, "placed": placed, "faces": sum(len(bpy.data.objects[n].data.polygons) for n in made
                                                                          if bpy.data.objects[n].type == "MESH")}
    warnings = []
    if missed:
        warnings.append({"no surface found, skipped": missed})
    if placed.get("flag") and not any(i.get("item") == "flag" and i.get("image") for i in items) and not flag:
        warnings.append("the flag is plain cloth: pass --flag with an image")
    if warnings:
        result["warnings"] = warnings
    return result


def _mirror(call, s):
    for k in ("x",):
        if k in call:
            call[k] = s * call[k]
    for k in ("start", "end", "at", "way"):
        if k in call:
            call[k] = [s * call[k][0], *call[k][1:]]
    if "points" in call:
        call["points"] = [[s * p[0], p[1]] for p in call["points"]]


def _finish(kit, scene, hull):
    bx.clear_generated(KEY)
    names = []

    def add(name, data, parent=True):
        ob = bx.tag(bpy.data.objects.new(name, data), KEY)
        (hull.users_collection[0] if hull.users_collection else scene.collection).objects.link(ob)
        if parent:
            ob.parent, ob.matrix_parent_inverse = hull, hull.matrix_world.inverted()
        names.append(ob.name)
        return ob
    paints = _paints()
    if kit.solid.faces:
        kit.solid.normal_update()
        bmesh.ops.recalc_face_normals(kit.solid, faces=kit.solid.faces)
        for e in kit.solid.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0) < math.radians(50)
        mesh = bpy.data.meshes.new("Naval kit")
        kit.solid.to_mesh(mesh)
        for m in paints:
            mesh.materials.append(m)
        soft = add("Naval kit", mesh).modifiers.new("Edge radius", "BEVEL")
        soft.width, soft.segments, soft.limit_method, soft.angle_limit = 0.010, 2, "ANGLE", math.radians(50)
    if kit.paint.faces:
        mesh = bpy.data.meshes.new("Naval kit markings")
        kit.paint.to_mesh(mesh)
        for m in paints:
            mesh.materials.append(m)
        add("Naval kit markings", mesh)
    if kit.decal.faces:
        mesh = bpy.data.meshes.new("Naval kit streaks")
        kit.decal.to_mesh(mesh)
        mesh.materials.append(_stain())
        add("Naval kit streaks", mesh).visible_shadow = False
    for mesh in kit.extra:                                         # built before the old kit was cleared, so rename now
        mesh.name = "Naval kit flag"
        add("Naval kit flag", mesh)
    for at, rgb, power, color in kit.lights:
        glow = next((m for m in bpy.data.materials if m.name.startswith("Kit lens " + color) and bx.owns(m, KEY)), None)
        if glow is None:
            glow = bx.tag(bpy.data.materials.new("Kit lens " + color), KEY)
            b = glow.node_tree.nodes["Principled BSDF"]
            b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*[c * 0.3 for c in rgb], 1), 0.1
            b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (*rgb, 1), 25.0
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.085, matrix=Matrix.Diagonal((1, 1, 1.25, 1)))
        for f in bm.faces:
            f.smooth = True
        mesh = bpy.data.meshes.new(f"Naval kit {color} lens")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(glow)
        lens = add(mesh.name, mesh)
        lens.matrix_world = Matrix.Translation(at)
        lens.visible_shadow = False
        lamp = bpy.data.lights.new(f"Naval kit {color} lamp", "POINT")
        lamp.energy, lamp.color, lamp.shadow_soft_size = power, rgb, 0.08
        add(lamp.name, lamp).matrix_world = Matrix.Translation(at)
    for m in list(bpy.data.materials):
        if bx.owns(m, KEY) and not m.users:
            bpy.data.materials.remove(m)
    bpy.context.view_layer.update()
    return names


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--hull", default="Hull")
    p.add_argument("--house", nargs="+", default=None, help="superstructure meshes")
    p.add_argument("--layout", default=None, help="JSON file (default: references/destroyer-layout.json)")
    p.add_argument("--number", default=None, help="replace the hull number")
    p.add_argument("--flag", default=None, help="image for the flag")
    p.add_argument("--only", nargs="+", default=None, help="build only these kinds of item")
    p.add_argument("--streaks", type=float, default=1.0, help="strength of rust and grime runs, 0-2")
    p.add_argument("--no-lights", dest="lights", action="store_false")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
