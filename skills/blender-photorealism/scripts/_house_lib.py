"""Realistic town buildings for eye-level stills: real bricks, cut openings, furnished rooms, laid tiles.

make_building(name, seed, width, depth, floors, style="brick"|"plaster", collection, party_left, party_right) -> parent Empty.
Metres. Front faces -Y, ground at Z = 0, front centre at the parent's origin. Cycles, Blender 5.3.
In a terrace, tell each house what stands wall to wall with it: party_right=dict(style="plaster", floors=4, depth=12).
Left and right are seen from the street. The house with the higher eaves builds the shared parapet inside its own plot,
the other one ends its roof at the plot line and dresses lead up the wall. Both houses must be told.
"""
import math

import bpy
import numpy as np

BL, BH, BZ, J = 0.215, 0.1025, 0.065, 0.010          # stretcher, header, height, joint
UNIT, ROW = BL + BH + 2 * J, BZ + J                   # Flemish bond repeat and course height
PI = math.pi


# ---------------------------------------------------------------- mesh collector
PARTS = []                                            # (kind, low corner, high corner, tag) of the last house, for collision checks


class Geo:
    def __init__(self):
        self.log, self.spouts = [], []
        self.v, self.n, self.f = [], 0, []
        self.g, self.d = [], []

    def add(self, v, f, mat, tint=(1, 1, 1), grime=0.0, damp=0.0, smooth=False):
        v, f = np.asarray(v, float).reshape(-1, 3), np.asarray(f, np.int64)
        if not len(f):
            return
        t = np.asarray(tint, float)
        t = np.broadcast_to(t, (len(f), 3)) if t.ndim == 1 else t
        self.v.append(v)
        self.g.append(np.broadcast_to(np.asarray(grime, float), (len(v),)))
        self.d.append(np.broadcast_to(np.asarray(damp, float), (len(v),)))
        self.f.append((f + self.n, mat, t, smooth))
        self.n += len(v)

    def mesh(self, name, mats, bend):
        v = bend(np.concatenate(self.v))
        PARTS.extend((kind, v[a:b].min(0), v[a:b].max(0), tag) for kind, a, b, tag in self.log)
        me = bpy.data.meshes.new(name)
        names = list(dict.fromkeys(m for _, m, _, _ in self.f))
        counts = np.concatenate([np.full(len(f), f.shape[1]) for f, *_ in self.f])
        loops = np.concatenate([f.ravel() for f, *_ in self.f])
        me.vertices.add(len(v))
        me.vertices.foreach_set("co", v.astype(np.float32).ravel())
        me.loops.add(len(loops))
        me.loops.foreach_set("vertex_index", loops.astype(np.int32))
        me.polygons.add(len(counts))
        me.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int32))
        me.polygons.foreach_set("material_index", np.concatenate([np.full(len(f), names.index(m)) for f, m, _, _ in self.f]).astype(np.int32))
        me.polygons.foreach_set("use_smooth", np.concatenate([np.full(len(f), s) for f, _, _, s in self.f]))
        me.update(calc_edges=True)
        a = me.attributes.new("tint", "FLOAT_COLOR", "FACE")
        t = np.concatenate([t for _, _, t, _ in self.f])
        a.data.foreach_set("color", np.c_[t, np.ones(len(t))].astype(np.float32).ravel())
        for key, arr in (("grime", self.g), ("damp", self.d)):
            a = me.attributes.new(key, "FLOAT", "POINT")
            a.data.foreach_set("value", np.concatenate(arr).astype(np.float32))
        for m in names:
            me.materials.append(mats[m])
        return me


CUBE = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)


def _chamfer_box():
    """24 vertices and 26 faces: box with every edge cut. Index = corner * 3 + axis whose face the vertex lies on."""
    def cid(s):
        return (s[0] > 0) * 4 + (s[1] > 0) * 2 + (s[2] > 0)
    quads, tris = [], []
    for ax in range(3):
        b, c = (ax + 1) % 3, (ax + 2) % 3
        for s in (-1, 1):
            q = []
            for p, r in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                k = [0, 0, 0]
                k[ax], k[b], k[c] = s, p, r
                q.append(cid(k) * 3 + ax)
            quads.append(q if s > 0 else q[::-1])
        for s in (-1, 1):                                          # edges parallel to ax
            for t in (-1, 1):
                e = []
                for along in (-1, 1):
                    k = [0, 0, 0]
                    k[ax], k[b], k[c] = along, s, t
                    e.append(cid(k) * 3)
                q = [e[0] + b, e[1] + b, e[1] + c, e[0] + c]
                quads.append(q if s * t < 0 else q[::-1])
    for i, s in enumerate(CUBE):
        q = [i * 3, i * 3 + 1, i * 3 + 2]
        tris.append(q if s.prod() > 0 else q[::-1])
    return np.array(quads), np.array(tris)


CQ, CT = _chamfer_box()


class Wall:
    """Flat frame: u to the right seen from outside, n outward, z up."""

    def __init__(self, o, u, n, length=0.0):
        self.o, self.u, self.n, self.L = np.array(o, float), np.array(u, float), np.array(n, float), length
        self.z = np.cross(self.n, self.u)

    def P(self, u, n, z):
        u, n, z = np.broadcast_arrays(np.asarray(u, float), np.asarray(n, float), np.asarray(z, float))
        return self.o + u[..., None] * self.u + n[..., None] * self.n + z[..., None] * self.z

    def at(self, u=0.0, n=0.0, z=0.0, lean=0.0, turn=0.0):
        """New frame at a point, leaned back about u by `lean`, turned about z by `turn` (radians)."""
        c, s = math.cos(turn), math.sin(turn)
        uu, nn = self.u * c + self.n * s, self.n * c - self.u * s
        c, s = math.cos(lean), math.sin(lean)
        return Wall(self.P(u, n, z), uu, nn * c + self.z * s)

    def box(self, geo, u0, u1, n0, n1, z0, z1, mat, bev=0.004, tint=(1, 1, 1), **kw):
        arr = [np.atleast_1d(np.asarray(a, float)) for a in (u0, u1, n0, n1, z0, z1)]
        u0, u1, n0, n1, z0, z1 = np.broadcast_arrays(*arr)
        k = len(u0)
        # local axes in the order u, n, z would be left-handed, so use n, u, z
        mid = np.stack([(n0 + n1) / 2, (u0 + u1) / 2, (z0 + z1) / 2], -1)
        half = np.abs(np.stack([n1 - n0, u1 - u0, z1 - z0], -1)) / 2
        b = np.minimum(bev, half.min(1) * 0.8)
        co = np.empty((k, 24, 3))
        for i, s in enumerate(CUBE):
            for ax in range(3):
                h = half - b[:, None]
                h[:, ax] = half[:, ax]
                co[:, i * 3 + ax] = mid + s * h
        v = self.P(co[..., 1], co[..., 0], co[..., 2]).reshape(-1, 3)
        off = np.arange(k)[:, None, None] * 24
        t = np.asarray(tint, float)
        tq = t if t.ndim == 1 else np.repeat(t, len(CQ), 0)
        tt = t if t.ndim == 1 else np.repeat(t, len(CT), 0)
        base = geo.n
        kw = {q: x(co[..., 1].ravel(), co[..., 2].ravel()) if callable(x) else x for q, x in kw.items()}
        geo.add(v, (CQ[None] + off).reshape(-1, 4), mat, tq, **kw)
        f = (CT[None] + off).reshape(-1, 3)                        # second face set on the same vertices
        geo.f.append((f + base, mat, np.broadcast_to(tt, (len(f), 3)) if tt.ndim == 1 else tt, kw.get("smooth", False)))

    def tube(self, geo, pts, r, mat, sides=8, tint=(1, 1, 1), caps=True):
        pts = np.asarray(pts, float)
        p = self.P(pts[:, 0], pts[:, 1], pts[:, 2])
        way = np.gradient(p, axis=0)
        way /= np.linalg.norm(way, axis=1)[:, None]
        ref = np.cross(way[0], (0, 0, 1) if abs(way[0][2]) < 0.9 else (1, 0, 0))
        rings = []
        rr = np.broadcast_to(np.asarray(r, float), (len(p),))
        a = np.arange(sides) * 2 * PI / sides
        for q, w, rad in zip(p, way, rr):
            ref = ref - w * ref.dot(w)
            ref /= np.linalg.norm(ref)
            other = np.cross(w, ref)
            rings.append(q + rad * (np.cos(a)[:, None] * ref + np.sin(a)[:, None] * other))
        i, k = np.meshgrid(np.arange(len(p) - 1), np.arange(sides), indexing="ij")
        q = np.stack([i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k], -1)
        base = geo.n
        geo.add(np.concatenate(rings), q.reshape(-1, 4), mat, tint, smooth=True)
        if caps:
            ends = np.array([np.arange(sides)[::-1], np.arange(sides) + (len(p) - 1) * sides])
            geo.f.append((ends + base, mat, np.broadcast_to(np.asarray(tint, float), (2, 3)), False))

    def lathe(self, geo, prof, mat, sides=20, tint=(1, 1, 1), axis="z", smooth=True):
        """(radius, height) pairs turned about the frame's z or n axis, centred on the frame origin."""
        prof, a = np.asarray(prof, float), np.arange(sides) * 2 * PI / sides
        c, s = np.cos(a), np.sin(a)
        r, h = prof[:, 0][:, None], np.repeat(prof[:, 1][:, None], sides, 1)
        v = self.P(r * c, -r * s, h) if axis == "z" else self.P(r * c, h, r * s)
        i, k = np.meshgrid(np.arange(len(prof) - 1), np.arange(sides), indexing="ij")
        q = np.stack([i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k], -1)
        q = q[..., ::-1] if axis == "z" else q
        geo.add(v.reshape(-1, 3), q.reshape(-1, 4), mat, tint, smooth=smooth)

    def strip(self, geo, prof, u0, u1, mat, tint=(1, 1, 1), smooth=False, step=1.0, **kw):
        """Profile of (n, z) points pushed along u, with closed ends."""
        prof = np.asarray(prof, float)
        us = np.linspace(u0, u1, max(2, int((u1 - u0) / step) + 1))
        m, k = len(us), len(prof)
        v = self.P(us[:, None], prof[None, :, 0], prof[None, :, 1]).reshape(-1, 3)
        i, j = np.meshgrid(np.arange(m - 1), np.arange(k - 1), indexing="ij")
        q = np.stack([i * k + j, i * k + j + 1, (i + 1) * k + j + 1, (i + 1) * k + j], -1).reshape(-1, 4)
        area = 0.5 * np.sum(prof[:-1, 0] * prof[1:, 1] - prof[1:, 0] * prof[:-1, 1])
        if area > 0:
            q = q[:, ::-1]
        base = geo.n
        geo.add(v, q, mat, tint, smooth=smooth, **kw)
        ends = np.array([np.arange(k), (np.arange(k) + (m - 1) * k)[::-1]])
        geo.f.append((ends + base, mat, np.broadcast_to(np.asarray(tint, float), (2, 3)), False))


def around(geo, x0, x1, y0, y1, prof, mat, tint=(1, 1, 1), step=1.0, stop=(None, None), **kw):
    """Moulding with mitred corners round a rectangle. prof runs from bottom to top as (outward, z).
    stop: for the left and right side, None or how far before a neighbour the moulding ends with a flat face."""
    prof = np.asarray(prof, float)
    k = len(prof)
    corners = [((x0, y0), (-1, -1), 0), ((x1, y0), (1, -1), 1), ((x1, y1), (1, 1), 1), ((x0, y1), (-1, 1), 0)]
    for i in range(4):
        (a, da, sa), (b, db, sb) = corners[i], corners[(i + 1) % 4]
        if i % 2 and stop[sa] is not None:
            continue
        a, b, da, db = (np.array(q, float) for q in (a, b, da, db))
        mid, way = (da + db) / 2, (b - a) / math.dist(a, b)
        if i % 2 == 0:
            if stop[sa] is not None:
                a, da = a + way * stop[sa], mid
            if stop[sb] is not None:
                b, db = b - way * stop[sb], mid
        m = max(1, int(math.dist(a, b) / step)) + 1
        q = a + (b - a) * np.linspace(0, 1, m)[:, None]
        d = np.repeat(mid[None], m, 0)
        d[0], d[-1] = da, db
        v = np.empty((m, k, 3))
        v[..., :2] = q[:, None] + d[:, None] * prof[None, :, :1]
        v[..., 2] = prof[None, :, 1]
        e, j = np.meshgrid(np.arange(m - 1), np.arange(k - 1), indexing="ij")
        f = np.stack([e * k + j, (e + 1) * k + j, (e + 1) * k + j + 1, e * k + j + 1], -1).reshape(-1, 4)
        geo.add(v.reshape(-1, 3), f, mat, tint, **kw)
        geo.add(v[[0, -1]].reshape(-1, 3), [tuple(range(k))[::-1], tuple(range(k, 2 * k))], mat, tint)


# ---------------------------------------------------------------- walls
def grime_at(u, z, holes, top, foot):
    """Dirt by cause: water runs off both ends of a sill, soot stays dry under eaves and ledges. Returns grime and rising damp."""
    g = 0.75 * np.exp(-np.maximum(top - z, 0) / 0.40)
    for h in holes:
        if h["kind"] == "ledge":
            under = np.exp(-np.maximum(h["z0"] - z, 0) / h["reach"]) * (z < h["z0"] + .01)
            g = np.maximum(g, h.get("dirt", .6) * under * (u > h["u0"]) * (u < h["u1"]))
        if h["kind"] != "window":
            continue
        c, w = (h["u0"] + h["u1"]) / 2, (h["u1"] - h["u0"]) / 2 + h.get("ear", .09) - .02
        fall = np.clip(1 - (h["z0"] - z) / h.get("run", 1.3), 0, 1) * (z < h["z0"])
        off = np.abs(u - c)
        corner = np.exp(-((off - w) / .11) ** 2)
        g = np.maximum(g, h.get("dirt", 0.8) * fall * np.maximum(2.3 * corner, .38 * (off < w)))
    return np.minimum(g, 1.1), np.exp(-np.maximum(z - foot, 0) / 0.35)


def sheet(geo, W, z0, z1, holes, n, mat, top, tint=(1, 1, 1), grow=0.0, cell=0.3, roofline=None, jamb=0.0, foot=0.0, ledges=()):
    """Wall surface with openings cut out and, if jamb is given, the sides of the openings going back that far."""
    us, zs = {0.0, W.L}, {z0, z1}
    rects = [(h["u0"] - grow, h["u1"] + grow, h["z0"] - grow, h["z1"] + grow) for h in holes]
    for a, b, c, d in rects:
        us |= {a, b}
        zs |= {min(max(c, z0), z1), min(max(d, z0), z1)}

    if cell < .2:                                                    # resolve the streaks at the ends of each sill
        us |= {min(max(q + e, 0.0), W.L) for h in holes for q in (h["u0"] - h.get("ear", .09) + .02, h["u1"] + h.get("ear", .09) - .02) for e in (-.13, -.06, .0, .06, .13)}

    def fine(s):
        s = np.array(sorted(s))
        return np.unique(np.concatenate([np.linspace(a, b, max(1, math.ceil((b - a) / cell)) + 1) for a, b in zip(s, s[1:]) if b - a > 1e-6]).round(6))
    us, zs = fine(us), fine(zs)
    U, Z = np.meshgrid(us, zs, indexing="ij")
    i, j = np.meshgrid(np.arange(len(us) - 1), np.arange(len(zs) - 1), indexing="ij")
    cu, cz = (us[i] + us[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
    keep = np.ones(i.shape, bool)
    for a, b, c, d in rects:
        keep &= ~((cu > a) & (cu < b) & (cz > c) & (cz < d))
    if roofline is not None:
        keep &= zs[j] < np.maximum(roofline(us[i]), roofline(us[i + 1])) - 0.01
        Z = np.minimum(Z, roofline(U))
    g, dmp = grime_at(U, Z, [*holes, *ledges], top, foot)
    k = len(zs)
    q = np.stack([i * k + j, (i + 1) * k + j, (i + 1) * k + j + 1, i * k + j + 1], -1)[keep]
    geo.add(W.P(U, n, Z).reshape(-1, 3), q, mat, tint, grime=g.ravel(), damp=dmp.ravel())
    if jamb:
        for a, b, c, d in rects:
            ring = [(a, c), (b, c), (b, d), (a, d)]
            v = np.concatenate([W.P(*np.array([(u, nn, z) for u, z in ring]).T) for nn in (n, n - jamb)])
            geo.add(v, [(e, (e + 1) % 4, (e + 1) % 4 + 4, e + 4) for e in range(4)], mat, tint, grime=0.12)


def bond(L, flip):
    """Start and end of every brick in one Flemish course. flip gives the course that starts with a header and closer."""
    s, e, u = [], [], 0.0
    n = round((L - BL) / UNIT)
    if not flip:
        for i in range(n):
            s += [u, u + BL + J]
            e += [u + BL, u + UNIT - J]
            u += UNIT
        s.append(u)
        e.append(u + BL)
    else:
        s += [0, BH + J]
        e += [BH, 0.1585]
        u = 0.1685
        for i in range(n):
            s.append(u)
            e.append(u + BL)
            if i < n - 1:
                s.append(u + BL + J)
                e.append(u + UNIT - J)
            u += UNIT
        s += [L - 0.1585, L - BH]
        e += [L - BH - J, L]
    return np.array(s), np.array(e)


def snap(x):
    return BL + UNIT * max(round((x - BL) / UNIT), 1)


def lay_bricks(geo, W, z0, rows, blocked, rng, palette, parity=0, own_ends=True, roofline=None, holes=(), top=99.0, foot=0.0, proud=None, above=None):
    """Real bricks standing about 7 mm proud of the mortar. blocked: (u0, u1, z0, z1) rectangles left free."""
    lines, out = (bond(W.L, False), bond(W.L, True)), []
    for r in range(rows):
        zc = z0 + (r + 0.5) * ROW
        s, e = (a.copy() for a in lines[(r + parity) % 2])
        deep = np.where((s < 1e-6) | (e > W.L - 1e-6), 1, 0)
        full = lines[(r + parity) % 2]
        if not own_ends:                                           # the neighbour wall owns the shared corner brick
            s, e, deep = s[1:-1], e[1:-1], deep[1:-1] * 0
        for a, b, c, d in blocked:
            if not c < zc < d:
                continue
            free = (e <= a + 1e-6) | (s >= b - 1e-6)
            left, right = ~free & (s < a - 0.03), ~free & (e > b + 0.03)
            s2 = np.concatenate([s[free], s[left], np.full(right.sum(), b)])
            e2 = np.concatenate([e[free], np.full(left.sum(), a), e[right]])
            deep = np.concatenate([deep[free], np.full(left.sum() + right.sum(), 2)])
            deep[(np.abs(e2 - a) < 0.012) | (np.abs(s2 - b) < 0.012)] = 2
            s, e = s2, e2
        if proud is not None and proud(r) is None:
            continue
        out.append(np.stack([s, e, np.full(len(s), z0 + r * ROW), deep, np.full(len(s), proud(r) if proud else 0.0),
                             np.full(len(s), (r + parity) % 2)], -1))
    b = np.concatenate(out)
    if roofline is not None:
        b = b[b[:, 2] < roofline((b[:, 0] + b[:, 1]) / 2) - 0.02]
    if above is not None:                                          # nobody sees the part behind the next house
        b = b[b[:, 2] + ROW > above((b[:, 0] + b[:, 1]) / 2)]
    k = len(b)
    j = rng.normal(0, 1, (k, 6)) * np.array([.0010, .0010, .0009, .0009, .0011, .0011])
    u0, u1, za, zb = b[:, 0] + j[:, 0] * (b[:, 3] == 0), b[:, 1] + j[:, 1] * (b[:, 3] == 0), b[:, 2] + j[:, 2], b[:, 2] + BZ + j[:, 3]
    face, tip = b[:, 4] + j[:, 4], j[:, 5]
    # Corner bricks turn the corner: a stretcher here is a header there and the other way round.
    back = np.where(b[:, 3] == 1, -np.where(b[:, 5] == 0, BH, BL), np.where(b[:, 3] == 2, -0.125, -0.02))
    c = 0.0035 + 0.002 * rng.random(k)
    U = np.stack([u0 + c, u1 - c, u1 - c, u0 + c, u0, u1, u1, u0, u0, u1, u1, u0], 1)
    Z = np.stack([za + c, za + c, zb - c, zb - c, za, za, zb, zb, za, za, zb, zb], 1)
    N = np.stack([face + tip, face + tip, face - tip, face - tip] + [face - c] * 4 + [back] * 4, 1)
    if roofline is not None:
        Z = np.minimum(Z, roofline(U))
    f = np.array([(0, 1, 2, 3)] + [(4 + i, 4 + (i + 1) % 4, (i + 1) % 4, i) for i in range(4)] + [(8 + i, 8 + (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)])
    g, dmp = grime_at(U, Z, holes, top, foot)
    geo.add(W.P(U, N, Z).reshape(-1, 3), (f[None] + np.arange(k)[:, None, None] * 12).reshape(-1, 4), "brick",
            np.repeat(tints(rng, k, palette), 9, 0), grime=g.ravel(), damp=dmp.ravel())
    return k


def tints(rng, k, palette):
    """One colour per piece: weighted picks from a palette, then small shifts in lightness and warmth."""
    w = np.array([p[3] for p in palette], float)
    c = np.array([p[:3] for p in palette])[rng.choice(len(palette), k, p=w / w.sum())]
    return np.clip(c * np.exp(rng.normal(0, 0.13, (k, 1))) * np.exp(rng.normal(0, 0.035, (k, 3))), 0.004, 0.85)


SOLDIER = [(.175, .055, .040, 5), (.150, .048, .038, 4), (.205, .070, .047, 2), (.115, .045, .040, 2)]
RED = [(.235, .085, .053, 5), (.200, .068, .045, 4), (.275, .115, .070, 3), (.155, .056, .041, 2), (.110, .052, .043, .9), (.31, .155, .095, .9)]
CLAY = [(.255, .098, .057, 5), (.215, .080, .049, 4), (.30, .135, .082, 2), (.165, .066, .045, 2.5), (.115, .058, .044, 1.2)]
SLATE = [(.075, .083, .095, 5), (.060, .066, .078, 4), (.095, .10, .108, 2), (.072, .070, .080, 2)]


def worn_stone(geo, W, u0, u1, z0, z1, n, mat, tint, rng, deep, damp=0.0, grime=0.0):
    """One dressed stone: slightly uneven face, chamfer that wanders between 4 and 11 mm, a chip here and there."""
    w, h, soft = u1 - u0, z1 - z0, np.array((0, .003, .007, .013))
    chips = []
    for _ in range(rng.poisson(1.3 * (w + h))):
        q = rng.random() * (w + h) * 2                                 # somewhere on the outline, more often near a corner
        q = q if rng.random() < .6 else rng.choice([0, w, w + h, 2 * w + h]) + rng.normal(0, .03)
        q %= 2 * (w + h)
        c = (q, 0) if q < w else (w, q - w) if q < w + h else (2 * w + h - q, h) if q < 2 * w + h else (0, 2 * (w + h) - q)
        chips.append((*c, rng.uniform(.010, .034), rng.uniform(.004, .013)))

    def lines(size, k):
        x = [*soft, *(size - soft), *np.linspace(.03, size - .03, max(2, int(size / .05)))]
        for c in chips:
            x += [c[k] + c[2] * e for e in (-1, -.6, -.3, 0, .3, .6, 1)]
        x = np.unique(np.clip(x, 0, size).round(4))
        return x[np.r_[True, np.diff(x) > .0012]]
    us, zs = lines(w, 0), lines(h, 1)
    us[-1], zs[-1] = w, h
    U, Z = np.meshgrid(us, zs, indexing="ij")
    ph = rng.uniform(0, 6.28, 8)
    near = np.minimum(np.minimum(U, w - U), np.minimum(Z, h - Z))
    cut = .0075 + .0022 * np.sin(U * 23 + ph[0]) + .0018 * np.sin(Z * 31 + ph[1]) + .0010 * np.sin(U * 71 + Z * 53 + ph[2])
    N = -np.clip(1 - near / cut, 0, 1) ** 1.4 * cut * .8
    N = N + .0011 * np.sin(U * 9 + ph[3]) * np.sin(Z * 14 + ph[4]) + .0006 * np.sin(U * 37 + ph[5]) * np.sin(Z * 41 + ph[6])
    for a, b, rad, dep in chips:
        d = np.hypot(U - a, (Z - b) * rng.uniform(.8, 1.7)) / rad
        N = np.minimum(N, np.where(d < 1, -dep * (1 - d ** 2) - .001 * rng.random(d.shape), 0))
    i, j = np.meshgrid(np.arange(len(us) - 1), np.arange(len(zs) - 1), indexing="ij")
    k = len(zs)
    f = np.stack([i * k + j, (i + 1) * k + j, (i + 1) * k + j + 1, i * k + j + 1], -1).reshape(-1, 4)
    at = lambda q, zz: q(u0 + 0 * zz, zz) if callable(q) else q               # noqa: E731
    geo.add(W.P(u0 + U, n + N, z0 + Z).reshape(-1, 3), f, mat, tint, damp=at(damp, (z0 + Z).ravel()), grime=at(grime, (z0 + Z).ravel()))
    a, b = np.arange(len(us)), np.arange(len(zs))
    rim = np.concatenate([a * k, (len(us) - 1) * k + b[1:], a[::-1][1:] * k + k - 1, b[::-1][1:-1]])
    pu, pz, pn = U.ravel()[rim] + u0, Z.ravel()[rim] + z0, N.ravel()[rim] + n
    m = len(rim)
    e = np.arange(m)
    zz = np.concatenate([pz, pz])
    geo.add(np.concatenate([W.P(pu, pn, pz), W.P(pu, n - deep, pz)]), np.stack([e, e + m, (e + 1) % m + m, (e + 1) % m], -1), mat, tint,
            damp=at(damp, zz), grime=at(grime, zz))


def blocks(geo, W, z0, rows, high, long_, holes, mat, tint, proud, rng, bev, gap=0.012, back=-0.05, ends=(0, 0), worn=False, **kw):
    """Large dressed stones in running bond, cut at openings. worn: bedded in grey mortar, with rubbed and chipped edges."""
    for r in range(rows):
        za, zb = z0 + r * high + gap / 2, z0 + (r + 1) * high - gap / 2
        cut = sorted((h["u0"], h["u1"]) for h in holes if h["z0"] < zb - 0.02 and h["z1"] > za + 0.02)
        a, free = -ends[0], []
        for c, d in cut:
            free.append((a, c))
            a = d
        free.append((a, W.L + ends[1]))
        for a, b in free:
            if b - a < 0.05:
                continue
            n = max(1, round((b - a) / long_))
            s = np.linspace(a, b, n + 1)
            if r % 2 and n > 1:
                s = np.r_[a, (s[:-1] + s[1:]) / 2, b]
            t = np.asarray(tint) * np.exp(rng.normal(0, 0.05, (len(s) - 1, 1)))
            if worn:
                for u0, u1, c in zip(s[:-1] + gap / 2 * (s[:-1] > a), s[1:] - gap / 2 * (s[1:] < b), t):
                    worn_stone(geo, W, u0, u1, za, zb, proud + rng.normal(0, .0015), mat, c, rng, proud + .04, **kw)
                i0, i1 = (.006 if q else 0 for q in (a < 0, b > W.L))
                W.box(geo, a + i0, b - i1, back, proud - .005, za - gap / 2, zb + gap / 2, "stonejoint", .001, (.205, .20, .188), damp=splash(), grime=.25)
                continue
            W.box(geo, s[:-1] + gap / 2 * (s[:-1] > a), s[1:] - gap / 2 * (s[1:] < b), back, proud + rng.normal(0, .001, len(s) - 1), za, zb, mat, bev, t, **kw)


# ---------------------------------------------------------------- windows and rooms
def quad(geo, W, pts, mat, tint=(1, 1, 1), **kw):
    p = np.array(pts, float)
    geo.add(W.P(p[:, 0], p[:, 1], p[:, 2]), [tuple(range(len(p)))], mat, tint, **kw)


def leaves(geo, W, u, n, z, size, count, rng, green=(.045, .10, .022), leaf=0.05, flowers=None, share=0.0):
    """Small bush made of many bent leaves."""
    d = rng.normal(0, 1, (count, 3))
    d /= np.linalg.norm(d, axis=1)[:, None]
    p = d * rng.random((count, 1)) ** 0.4 * np.array(size) / 2 + np.array([u, n, z])
    a, b = rng.normal(0, 1, (2, count, 3))
    a = a / np.linalg.norm(a, axis=1)[:, None]
    b = np.cross(a, b)
    b /= np.linalg.norm(b, axis=1)[:, None]
    s = leaf * rng.uniform(0.6, 1.3, (count, 1))
    v = np.stack([p - a * s, p - b * s * .42, p + a * s, p + b * s * .42], 1)
    t = np.array(green) * np.exp(rng.normal(0, 0.3, (count, 1)))
    mat = np.zeros(count, bool)
    if flowers is not None:
        mat = rng.random(count) < share * (p[:, 2] > z - size[2] * .15) * 1.6
        t[mat] = np.array(flowers) * np.exp(rng.normal(0, 0.2, (mat.sum(), 1)))
    geo.add(W.P(v[..., 0], v[..., 1], v[..., 2]).reshape(-1, 3), np.arange(count * 4).reshape(-1, 4), "leaf", t)


def cloth(geo, W, u0, u1, n, z0, z1, mat, tint, rng, fold=0.11, amp=0.035, gather=0.0, stripe=None):
    k = max(8, int((u1 - u0) / fold * 8))
    s = np.linspace(0, 1, k + 1)
    z = np.linspace(0, 1, 7)
    S, Z = np.meshgrid(s, z, indexing="ij")
    ph, wob = rng.uniform(0, 6), np.interp(s, np.linspace(0, 1, 9), rng.normal(0, 1.1, 9))
    wave = np.sin(2 * PI * (u1 - u0) / fold * s + ph + wob)[:, None]
    pinch = gather * np.exp(-((Z - 0.42) / 0.22) ** 2)
    U = u0 + (u1 - u0) * S * (1 - pinch) if gather >= 0 else u1 - (u1 - u0) * (1 - S) * (1 + pinch)
    N = n + amp * wave * (0.55 + 0.45 * (1 - Z))
    i, j = np.meshgrid(np.arange(k), np.arange(6), indexing="ij")
    q = np.stack([i * 7 + j, (i + 1) * 7 + j, (i + 1) * 7 + j + 1, i * 7 + j + 1], -1).reshape(-1, 4)
    if stripe is not None:
        tint = np.where((i.ravel() // stripe[1] % 2 == 0)[:, None], np.asarray(tint, float), np.asarray(stripe[0], float))
    geo.add(W.P(U, N, z0 + (z1 - z0) * Z).reshape(-1, 3), q, mat, tint, smooth=True)


def sash(gt, gg, W, u0, u1, n, z0, z1, rng, tint, bars=(0, 0), rail=0.048, paint="paint"):
    """Glazed leaf in its own slightly tilted plane."""
    for a, b, c, d in ((u0, u0 + rail, z0, z1), (u1 - rail, u1, z0, z1), (u0 + rail, u1 - rail, z0, z0 + rail * 1.25), (u0 + rail, u1 - rail, z1 - rail, z1)):
        W.box(gt, a, b, n - 0.045, n, c, d, paint, 0.005, tint)
    a, b, c, d = u0 + rail, u1 - rail, z0 + rail * 1.25, z1 - rail
    us, zs = np.linspace(a, b, bars[0] + 2), np.linspace(c, d, bars[1] + 2)
    for x in us[1:-1]:
        W.box(gt, x - .011, x + .011, n - 0.036, n - 0.008, c, d, paint, 0.004, tint)
    for y in zs[1:-1]:
        W.box(gt, a, b, n - 0.035, n - 0.009, y - .011, y + .011, paint, 0.004, tint)
    for x0, x1 in zip(us, us[1:]):
        for y0, y1 in zip(zs, zs[1:]):
            tu, tz = rng.normal(0, 0.0045, 2)                      # each pane hangs a fraction of a degree off
            g = [(x, n - 0.022 + (x - (x0 + x1) / 2) * tu + (y - (y0 + y1) / 2) * tz, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            quad(gg, W, g, "glass", (rng.random(), rng.random(), 0))


WALLS = [(.62, .56, .46), (.55, .55, .52), (.60, .47, .36), (.42, .48, .50), (.66, .62, .55), (.50, .52, .42), (.58, .40, .34)]
CLOTHS = [(.62, .58, .50), (.40, .36, .30), (.22, .27, .33), (.45, .16, .12), (.50, .44, .28), (.25, .31, .24), (.68, .66, .62), (.30, .22, .26)]


def room(gi, W, h, rng, u0, u1, floor, ceil, deep, back, lit):
    """What can be seen through one window: inner reveal, room box, curtains or blinds, furniture, lamp."""
    a, b, c, d = h["u0"], h["u1"], h["z0"], h["z1"]
    w = d - c
    wall = np.array(WALLS[rng.integers(len(WALLS))]) * rng.uniform(.75, 1.05)
    n0, n1 = back, back - 0.17
    ring = [(a, c), (b, c), (b, d), (a, d)]
    v = np.concatenate([W.P(*np.array([(u, nn, z) for u, z in ring]).T) for nn in (n0, n1)])
    gi.add(v, [(e, (e + 1) % 4, (e + 1) % 4 + 4, e + 4) for e in range(4)], "room", (.68, .67, .64))
    n2 = n1 - deep
    box = [(u0, n1, floor), (u1, n1, floor), (u1, n1, ceil), (u0, n1, ceil), (u0, n2, floor), (u1, n2, floor), (u1, n2, ceil), (u0, n2, ceil)]
    p = np.array(box)
    gi.add(W.P(p[:, 0], p[:, 1], p[:, 2]), [(4, 5, 6, 7), (0, 4, 7, 3), (5, 1, 2, 6), (0, 1, 5, 4), (3, 7, 6, 2)], "room",
           [wall, wall, wall, np.array((.20, .115, .06)) * rng.uniform(.6, 1.3), (.72, .71, .68)])
    # front wall inside, so daylight only comes through the opening
    for x0, x1, y0, y1 in ((u0, a, floor, ceil), (b, u1, floor, ceil), (a, b, floor, c), (a, b, d, ceil)):
        quad(gi, W, [(x0, n1, y0), (x1, n1, y0), (x1, n1, y1), (x0, n1, y1)], "room", wall)
    kind = rng.choice(["drapes", "net", "netdrapes", "blind", "bare", "roller", "cafe", "slats"], p=[.24, .14, .22, .10, .07, .10, .08, .05])
    col = np.array(CLOTHS[rng.integers(len(CLOTHS))]) * rng.uniform(.8, 1.1)
    top = min(d + 0.10, ceil - 0.02)
    low = floor + 0.04 if rng.random() < .5 else c - 0.12
    if kind in ("net", "netdrapes"):
        full = rng.random() < .65
        cloth(gi, W, a - .08, b + .08, n1 - .05, c + .02 if full else c + w * .5 * rng.uniform(.0, .3), top, "net", (.80, .80, .78), rng, .09, .018)
    if kind in ("drapes", "netdrapes"):
        stripe = (np.clip(col * rng.choice([.45, 1.7]), 0, .8), int(rng.integers(3, 9))) if rng.random() < .3 else None
        for s in (0, 1):
            wide = (b - a) * rng.choice([.20, .27, .36, .55], p=[.35, .35, .2, .1])
            x0, x1 = (a - .16, a - .16 + wide) if s == 0 else (b + .16 - wide, b + .16)
            cloth(gi, W, x0, x1, n1 - .13, low, top, "cloth", col, rng, .12, .035, stripe=stripe)
        W.tube(gi, [(a - .22, n1 - .13, top + .015), (b + .22, n1 - .13, top + .015)], .012, "iron", 8, (.3, .25, .2))
    if kind == "cafe":                                              # short net on a rod across the lower half
        z = c + w * .50
        cloth(gi, W, a + .05, b - .05, n0 - .05, c + .04, z, "net", (.80, .79, .74), rng, .07, .012)
        W.tube(gi, [(a, n0 - .05, z), (b, n0 - .05, z)], .006, "iron", 6, (.45, .33, .14))
    if kind == "slats":                                             # vertical office blind
        x = np.arange(a - .02, b, .085)
        co, si = .042 * math.cos(.7), .042 * math.sin(.7)
        v = np.stack([W.P(x + q, n1 - .06 + y, z) for q, y, z in ((-co, -si, low), (co, si, low), (co, si, top), (-co, -si, top))], 1)
        gi.add(v.reshape(-1, 3), np.arange(len(x) * 4).reshape(-1, 4), "cloth", (.66, .63, .55))
    if kind == "blind":
        drop, tilt = c + w * rng.choice([.03, .35, .6]), rng.uniform(.3, 1.0)
        z = np.arange(drop, d, 0.045)
        co, si = .024 * math.cos(tilt), .024 * math.sin(tilt)
        v = np.stack([W.P(x, n1 + .05 + y, z + q) for x, y, q in ((a + .03, co, -si), (b - .03, co, -si), (b - .03, -co, si), (a + .03, -co, si))], 1)
        gi.add(v.reshape(-1, 3), np.arange(len(z) * 4).reshape(-1, 4), "paint", (.68, .67, .63))
    if kind == "roller":
        drop = c + w * rng.choice([.25, .5, .7])
        quad(gi, W, [(a + .02, n1 + .06, drop), (b - .02, n1 + .06, drop), (b - .02, n1 + .06, d), (a + .02, n1 + .06, d)], "cloth", col * .5 + .20)
        W.box(gi, a + .02, b - .02, n1 + .05, n1 + .07, drop - .025, drop, "paint", .004, (.7, .69, .66))
    # furniture as simple dark masses, a picture, a door
    wide = min(rng.uniform(.6, 1.2), (u1 - u0) * .6)               # dormers and stairwells can be narrow
    x = rng.uniform(u0 + .02, u1 - wide - .02)
    W.box(gi, x, x + wide, n2 + .02, n2 + .38, floor + .01, floor + rng.uniform(.8, 2.0), "wood", .01, np.array((.22, .12, .06)) * rng.uniform(.5, 1.6))
    wide = min(rng.uniform(.35, .7), (b - a) * .7)
    x = rng.uniform(a, b - wide)
    W.box(gi, x, x + wide, n2 + .01, n2 + .04, floor + 1.45, floor + 1.45 + rng.uniform(.35, .6), "wood", .01, rng.uniform(.05, .5, 3))
    if rng.random() < .30 and kind != "blind":                     # things standing on the inner sill
        x = (a + b) / 2 + rng.uniform(-.5, .5) * max(b - a - .4, 0)
        S = W.at(x, n1 + .08, c + .003)
        S.lathe(gi, [(.0, 0), (.055, 0), (.075, .13), (.068, .13), (.0, .11)], "paint", 16, (.38, .16, .09) if rng.random() < .6 else (.6, .6, .58))
        leaves(gi, S, 0, 0, .27, (.28, .20, .36), 70, rng, leaf=.045, flowers=(.55, .06, .12) if rng.random() < .3 else None, share=.2)
    x, zl = (a + b) / 2 + rng.uniform(-.3, .3), ceil - rng.uniform(.55, .9)
    S = W.at(x, n1 - deep * .55, zl)
    W.tube(gi, [(x, n1 - deep * .55, ceil), (x, n1 - deep * .55, zl + .2)], .006, "iron", 6, caps=False)
    S.lathe(gi, [(.05, .21), (.20, .05), (.21, 0)], "lamp" if lit else "cloth", 20, (1.0, .56, .24) if lit else (.6, .55, .45))
    if lit:
        S.lathe(gi, [(.0, -.05), (.055, -.03), (.06, .02), (.0, .09)], "bulb", 12, (1.0, .62, .30))


def window(gt, gg, gi, W, h, rng, tint, set_back=0.115, transom=0.72, bars=(0, 0), rooms=None, lit=False, open_=True, paint="paint"):
    """Frame, opening leaves and glass inside a wall opening. Tall openings get a fixed or tilting top light."""
    a, b, c, d = h["u0"], h["u1"], h["z0"], h["z1"]
    n, fr = -set_back, 0.055
    age = [(1, 1, 1), (.96, .93, .84), (.88, .87, .83), (1.04, 1.04, 1.05), (.90, .84, .72)][rng.choice(5, p=[.38, .24, .16, .14, .08])]
    tint = np.array(tint) * age * rng.uniform(.95, 1.03)              # each flat painted its frames in another year
    tip = rng.integers(2) if h.get("tilted") else -1
    for x0, x1, y0, y1 in ((a, a + fr, c, d), (b - fr, b, c, d), (a + fr, b - fr, c, c + fr), (a + fr, b - fr, d - fr, d)):
        W.box(gt, x0 - .004, x1 + .004, n - 0.075, n, y0 - .004, y1 + .004, paint, 0.005, tint)
    a1, b1, c1, d1 = a + fr, b - fr, c + fr, d - fr
    split = c1 + (d1 - c1) * transom if transom and d - c > 1.3 else d1
    if split < d1:
        W.box(gt, a1, b1, n - .07, n + .008, split - .03, split + .03, paint, .006, tint)
    cols = 2 if b - a > 0.95 else 1
    us = np.linspace(a1, b1, cols + 1)
    for i, (x0, x1) in enumerate(zip(us, us[1:])):
        lean = 0.0
        if open_ and i == min(tip, cols - 1):
            lean = rng.uniform(.075, .11)                          # tilted inward at the top, as such windows do
        S = W.at(0, n - .010, c1, lean=lean)
        sash(gt, gg, S, x0 + .002, x1 - .002, 0.0, .002, (split - .03 if split < d1 else d1) - c1 - .002, rng, tint, bars, paint=paint)
    if split < d1:
        sash(gt, gg, W, a1 + .002, b1 - .002, n - .010, split + .03, d1 - .002, rng, tint, (cols - 1, 0), rail=.04, paint=paint)
    if cols == 2:                                                  # meeting stile cover and handle
        W.box(gt, us[1] - .02, us[1] + .02, n - .012, n + .006, c1, split - .03 if split < d1 else d1, paint, .006, tint)
    if rooms:
        room(gi, W, h, rng, *rooms, back=n - .075, lit=lit)


# ---------------------------------------------------------------- roof
def pantiles(geo, W, L, V, rng, palette, holes=(), moss=0.0, wide=0.23, show=0.33, stacks=()):
    """Interlocking clay tiles on a sloped frame: u along the eaves, z up the slope, n out of the roof."""
    nu, nv = int(round(L / wide)), int(math.ceil(V / show))
    wide = L / nu
    i, j = (a.ravel() for a in np.meshgrid(np.arange(nu), np.arange(nv), indexing="ij"))
    cu, cv = (i + .5) * wide, (j + .5) * show
    keep = np.ones(len(i), bool)
    for a, b, c, d in holes:
        keep &= ~((cu > a) & (cu < b) & (cv > c) & (cv < d))
    i, j = i[keep], j[keep]
    k = len(i)
    s = np.linspace(0, 1, 10)
    prof = 0.034 * np.where(s < .62, np.sin(np.clip(s / .62, 0, 1) * PI) ** 0.8, -0.18 * np.sin((s - .62) / .38 * PI))
    jit = rng.normal(0, 1, (k, 5)) * np.array([.0020, .0035, .0022, .0035, .0016])
    X = s[None] * wide * 1.02 + (i * wide)[:, None] + jit[:, :1]
    twist = (s[None] - .5) * wide * jit[:, 3:4]
    y0, y1 = (j * show)[:, None] - .015 + jit[:, 1:2], np.minimum((j + 1) * show + .06, V)[:, None]
    lift = jit[:, 2:3]
    rows = [(y0, prof + .036 + lift), (y0 + .012, prof + .040 + lift), (y1, prof * .92 + .010 + lift * .3), (y0, prof + .020 + lift)]
    U = np.concatenate([np.broadcast_to(X, (k, 10)) for _ in rows], 1)
    Vv = np.concatenate([np.broadcast_to(y + twist * 1.5, (k, 10)) for y, _ in rows], 1)
    N = np.concatenate([np.broadcast_to(h, (k, 10)) for _, h in rows], 1)
    e = np.arange(9)
    f = np.concatenate([np.stack([a + e, a + e + 1, b + e + 1, b + e], -1) for a, b in ((0, 10), (10, 20), (30, 0))])
    m = moss * (0.35 + .65 * np.clip(1 - Vv / V, 0, 1)) + .45 * np.exp(-Vv / .45)
    soot = np.zeros_like(U)
    for a, b in stacks:                                             # soot and moss below a chimney, thinning down the slope
        d = np.hypot(U - a, np.where(Vv < b, (Vv - b) * .45, Vv - b))
        soot, m = np.maximum(soot, 1.1 * np.exp(-(d / .75) ** 2)), m + .95 * np.exp(-(d / .55) ** 2)
    geo.add(W.P(U, N, Vv).reshape(-1, 3), (f[None] + np.arange(k)[:, None, None] * 40).reshape(-1, 4), "tile", np.repeat(tints(rng, k, palette), len(f), 0),
            grime=np.maximum(np.clip(.25 + .3 * (1 - Vv / V) + .3 * np.exp(-Vv / .3), 0, 1), soot).ravel(), damp=m.ravel(), smooth=True)
    return k


def slates(geo, W, low, high, V, rng, holes=(), wide=0.24, show=0.17):
    """Flat slates between two edges that may lean in: low = (u0, u1) at the bottom, high at the top."""
    nv, k_all = int(math.ceil(V / show)), []
    for j in range(nv):
        u = np.arange(low[0] - wide, low[1] + wide, wide) + (j % 2) * wide / 2
        k_all.append(np.stack([u, np.full(len(u), j)], -1))
    b = np.concatenate(k_all)
    cu, cv = b[:, 0] + wide / 2, (b[:, 1] + .5) * show
    keep = np.ones(len(b), bool)
    for a, c, d, e in holes:
        keep &= ~((cu > a) & (cu < c) & (cv > d) & (cv < e))
    b = b[keep]
    k = len(b)
    j = rng.normal(0, 1, (k, 4)) * np.array([.0015, .004, .0012, .006])
    x0, x1 = b[:, 0] + .0015 + j[:, 0], b[:, 0] + wide - .0015 + j[:, 0]
    y0 = np.maximum(b[:, 1] * show + j[:, 1], 0)
    y1 = np.minimum((b[:, 1] + 1) * show + .10, V)
    lo = lambda y: low[0] + (high[0] - low[0]) * y / V                       # noqa: E731
    hi = lambda y: low[1] + (high[1] - low[1]) * y / V                       # noqa: E731
    U = np.stack([x0, x1, x1, x0, x0, x1], 1)
    Y = np.stack([y0 + j[:, 3] * .5, y0 - j[:, 3] * .5, y1, y1, y0 + j[:, 3] * .5, y0 - j[:, 3] * .5], 1)
    U = np.clip(U, lo(Y), hi(Y))
    ok = U[:, 1] - U[:, 0] > .01
    lift = .016 + j[:, 2]
    N = np.stack([lift, lift, np.full(k, .003), np.full(k, .003), lift - .008, lift - .008], 1)
    U, Y, N = U[ok], Y[ok], N[ok]
    k = len(U)
    f = np.array([(0, 1, 2, 3), (4, 5, 1, 0)])
    geo.add(W.P(U, N, Y).reshape(-1, 3), (f[None] + np.arange(k)[:, None, None] * 6).reshape(-1, 4), "slate", np.repeat(tints(rng, k, SLATE), 2, 0),
            grime=.2, damp=0.0)


def gutter(geo, W, u0, u1, n, z, r=0.065, pipes=(), foot=0.35, wall=0.0, tint=(1, 1, 1), mat="zinc"):
    """Half-round gutter on brackets, with downpipes that swing back to the wall."""
    a = np.linspace(PI, 2 * PI, 11)
    prof = [(n + r * math.cos(t), z + r * math.sin(t)) for t in a] + [(n + r + .008, z + .006), (n + r - .004, z + .004)]
    prof += [(n + (r - .004) * math.cos(t), z + (r - .004) * math.sin(t)) for t in a[::-1]]
    W.strip(geo, prof, u0, u1, mat, tint, smooth=True)
    for u in np.arange(u0 + .3, u1, .75):
        W.strip(geo, [(n + (r + .004) * math.cos(t), z + (r + .004) * math.sin(t)) for t in a] + [(n + (r - .001) * math.cos(t), z + (r - .001) * math.sin(t)) for t in a[::-1]],
                u - .012, u + .012, mat, tint)
    for u in pipes:
        m, start = wall + .075, geo.n
        path = [(u, n, z - r + .01), (u, n, z - r - .10), (u, n - (n - m) * .12, z - r - .17), (u, m + (n - m) * .12, z - r - .17 - (n - m) * .7),
                (u, m, z - r - .25 - (n - m) * .7), (u, m, foot + .12), (u, m + .02, foot + .05), (u, m + .10, foot)]
        W.tube(geo, path, .042, mat, 16, tint)
        W.at(u, n, z - r - .06).lathe(geo, [(.043, 0), (.06, .05), (.06, .062), (.043, .062)], mat, 16, tint)
        for y in np.arange(foot + .5, z - .9, 1.9):
            W.at(u, m, y).lathe(geo, [(.043, 0), (.050, 0), (.050, .03), (.043, .03)], mat, 16, tint)
            W.box(geo, u - .012, u + .012, wall - .03, m - .04, y, y + .03, mat, .003, tint)
        for y in np.arange(foot + 2.2, z - .9, 2.0):
            W.at(u, m, y).lathe(geo, [(.042, 0), (.047, .0), (.047, .05), (.042, .055)], mat, 16, tint)
        geo.log.append(("pipe", start, geo.n, None))
        geo.spouts.append(W.P(u, m + .10, foot))


def roof_profile(style, floors, depth):
    """Outline of a roof seen from the side as (distance behind the front, height). Also what a neighbour must know."""
    if style == "brick":
        D, H = snap(depth), .60 + (floors * 42 + 5) * ROW
        t = math.tan(PITCH)
        half = [(-.42 * depth / D, H + .10 - .42 * t), (depth / 2, H + .10 + t * D / 2)]
    else:
        H = town_floors(floors)[-1]
        half = [(-.55, H + .06), (-.10, H + .12), (.52, H + 2.72), (depth / 2, H + 3.50)]
    return np.array(half + [(depth - y, z) for y, z in half[-2::-1]])


def town_floors(floors):
    return np.r_[.36, .36 + np.cumsum([3.9] + [3.55 - .18 * i for i in range(floors - 1)])]


PITCH, THICK = math.radians(43), .20


class Party:
    """One shared side of a house. `owner` tells whether this house builds the parapet."""

    def __init__(self, own, other, D, right):
        style, floors, depth = own
        o = dict(style="brick", floors=floors, depth=depth) | dict(other)
        mine, his = roof_profile(style, floors, depth), roof_profile(o["style"], o["floors"], o["depth"])
        eave = lambda p: float(np.interp(0, p[:, 0], p[:, 1]))                # noqa: E731
        self.owner = eave(mine) > eave(his) + 1e-6 or (abs(eave(mine) - eave(his)) < 1e-6 and right)
        k = D / depth                                                          # house is built on whole bricks, then fitted to the plot
        self.D, self.mine, self.his = D, mine * (k, 1), his * (k, 1)
        y = np.arange(-.60, D + .601, .02)
        a = np.interp(y, *self.mine.T)
        b = np.where((y >= 0) & (y <= o["depth"] * k), np.interp(y, *self.his.T), 0)
        m = np.maximum(a, b)
        m = np.array([m[max(i - 9, 0):i + 10].max() for i in range(len(m))]) + .30
        keep, i = [0], 0                                                       # few points instead of one every 2 cm
        while i < len(y) - 1:
            j = i + 1
            while j + 1 < len(y) and np.abs(np.interp(y[i:j + 2], (y[i], y[j + 1]), (m[i], m[j + 1])) - m[i:j + 2]).max() < .006:
                j += 1
            keep.append(j)
            i = j
        self.top = np.stack([y[keep], m[keep]], -1)
        self.inset = THICK if self.owner else 0.0

    def height(self, y):
        return np.interp(y, *self.top.T)


def step_flash(gt, x, s, pts, high=.15, lift=0.0):
    """Lead cut in steps into the joints of a wall whose face looks to s = +1 or -1 along x, above a roof line of (y, z)."""
    W = Wall((x, 0, 0), (0, s, 0), (s, 0, 0))
    for (y0, z0), (y1, z1) in zip(pts, pts[1:]):
        n = max(1, math.ceil(max(abs(z1 - z0) / .15, abs(y1 - y0) / .6)))
        y, z = np.linspace(y0, y1, n + 1), np.linspace(z0, z1, n + 1) + lift
        a, b = np.minimum(y[1:], y[:-1]) - .012, np.maximum(y[1:], y[:-1]) + .012
        lo, hi = np.minimum(z[1:], z[:-1]), np.maximum(z[1:], z[:-1])
        u0, u1 = (a, b) if s > 0 else (-b, -a)
        n1 = .009 + .003 * (np.arange(n) % 2)
        W.box(gt, u0, u1, -.004, n1, lo - .10, hi + high * .55, "lead", .002)


def party_wall(gm, gt, side, x, s, low, rng, stone):
    """Parapet between two roofs: brick on both faces, corbelled ends that catch cornice and gutter, zinc cap.
    x is the plot line, s = +1 when the neighbour is at +x."""
    D, top, xi = side.D, side.top, x - s * THICK
    bottom = min(side.mine[:, 1].min(), side.his[:, 1].min()) - .8

    def solid(poly, xa, xb, mat, tint, **kw):
        poly = np.asarray(poly, float)
        k = len(poly)
        v = np.concatenate([np.c_[np.full(k, q), poly] for q in (xa, xb)])
        gt.add(v, [tuple(range(k)), tuple(range(k, 2 * k))[::-1]], mat, tint, **kw)
        gt.add(v, [(i, i + k, (i + 1) % k + k, (i + 1) % k) for i in range(k)], mat, tint, **kw)
    mid = top[(top[:, 0] > .02) & (top[:, 0] < D - .02)]
    body = [(.02, bottom), (.02, side.height(.02)), *mid, (D - .02, side.height(D - .02)), (D - .02, bottom)]
    solid(body, x - s * .008, xi + s * .008, "mortar", (1, 1, 1))
    corbel = [(.05, low), (-.06, low + .03), (-.09, low + .12), (-.22, low + .20), (-.26, low + .29), (-.44, low + .37), (-.60, low + .46)]
    cy, cz = np.array(corbel[::-1]).T
    aged = np.asarray(stone, float) * (.80, .78, .75)                          # rain and soot from the cap have greyed it
    for flip in (False, True):
        y = np.unique(np.r_[np.linspace(-.60, .05, 40), cy])
        foot, head = np.interp(y, cy, cz), side.height(D - y if flip else y)
        run = np.convolve(rng.random(len(y) + 4), np.ones(5) / 5, "valid")
        reach, force = .16 + .75 * np.clip(run * 2.2 - .6, 0, 1), .75 + .5 * run
        t = np.r_[0, np.geomspace(.015, 1, 15)]                                # fine just under the lip, where the stain is dark
        Y, k, m = np.repeat(y[:, None], len(t), 1), len(t), len(y)
        Z = head[:, None] - (head - foot)[:, None] * t
        low_ = np.clip(1 - (Z - foot[:, None]) / .10, 0, 1) * .45              # drops gather on the corbel edges
        g = np.maximum(force[:, None] * np.exp(-((head[:, None] - Z) / reach[:, None]) ** 1.3), .22 + low_)
        i, j = np.meshgrid(np.arange(m - 1), np.arange(k - 1), indexing="ij")
        q = np.stack([i * k + j, (i + 1) * k + j, (i + 1) * k + j + 1, i * k + j + 1], -1).reshape(-1, 4)
        yy = D - Y if flip else Y
        for xx in (x, xi):
            gt.add(np.stack([np.full(Y.shape, xx), yy, Z], -1).reshape(-1, 3), q, "plastertrim", aged, grime=g.ravel(), damp=.15)
        xs = np.linspace(x, xi, 6)                                             # street face, then the stepped underside
        X, Zf = np.meshgrid(xs, Z[0], indexing="ij")
        gf = (.7 + .5 * rng.random(6))[:, None] * np.exp(-((head[0] - Zf) / (.15 + .5 * rng.random(6))[:, None]) ** 1.2) + .2
        i, j = np.meshgrid(np.arange(5), np.arange(k - 1), indexing="ij")
        q = np.stack([i * k + j, (i + 1) * k + j, (i + 1) * k + j + 1, i * k + j + 1], -1).reshape(-1, 4)
        gt.add(np.stack([X, np.full(X.shape, yy[0, 0]), Zf], -1).reshape(-1, 3), q, "plastertrim", aged, grime=gf.ravel(), damp=.15)
        v = np.array([(xx, e, z) for e, z in zip(yy[:, 0], foot) for xx in (x, xi)])
        gt.add(v, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(m - 1)], "plastertrim", aged, grime=.6)
    LB = BL + UNIT * int((D - BL) / UNIT)
    for xf, q, other in ((x, s, side.his), (xi, -s, side.mine)):                # face to the neighbour, face to the own roof
        k = D / LB
        W = Wall((xf, 0 if q > 0 else D, bottom), (0, q * k, 0), (q, 0, 0), LB)
        W.z = np.array((0, 0, 1.0))
        y = (lambda u: u * k) if q > 0 else (lambda u: D - u * k)
        roof = (lambda o: lambda u: np.interp(y(u), *o.T) - bottom - .25)(other)
        lay_bricks(gm, W, 0, int((top[:, 1].max() - bottom) / ROW) + 1, [], rng, RED, 0, True, lambda u: side.height(y(u)) - bottom, (), 1e3, -9, above=roof)
        step_flash(gt, xf, q, [(yy, float(np.interp(yy, *other.T))) for yy in sorted({.0, D, *[p for p in other[:, 0] if 0 < p < D]})])
    # zinc cap: turned-down edges, raised joints
    seg = np.diff(top, axis=0)
    seg /= np.linalg.norm(seg, axis=1)[:, None]
    nor = np.stack([-seg[:, 1], seg[:, 0]], -1)
    jn = np.concatenate([nor[:1], nor[:-1] + nor[1:], nor[-1:]])
    jn /= np.maximum((jn ** 2).sum(1)[:, None] / 2, .35) if len(jn) else 1
    jn[0], jn[-1] = nor[0], nor[-1]
    ln = top + 0.0
    ln[0] -= seg[0] * .03
    ln[-1] += seg[-1] * .03
    xa, xb = xi - s * .035, x + s * .028
    ring = [(xa, -.055), (xa, .022), (xb, .022), (xb, -.055)]
    v = np.array([(xx, *(q + d * h)) for q, d in zip(ln, jn) for xx, h in ring])
    m = len(ln)
    gt.add(v, [(i * 4 + j, i * 4 + j + 1, i * 4 + j + 5, i * 4 + j + 4) for i in range(m - 1) for j in range(3)] +
           [(0, 1, 2, 3), (m * 4 - 1, m * 4 - 2, m * 4 - 3, m * 4 - 4)], "zinc")
    dist = np.r_[0, np.cumsum(np.linalg.norm(np.diff(top, axis=0), axis=1))]
    for t in np.arange(.5, dist[-1] - .2, 1.0):
        i = min(np.searchsorted(dist, t) - 1, len(seg) - 1)
        c, d = top[i] + seg[i] * (t - dist[i]), seg[i]
        J = Wall((0, *c), (1, 0, 0), (0, -d[0], -d[1]))
        J.z = np.array((0, *nor[i]))
        J.box(gt, min(xa, xb) - .003, max(xa, xb) + .003, -.012, .012, -.058, .034, "zinc", .003)


def chimney(gm, gt, x, y, base, top, rng, palette, nx=3, ny=1, pots=3):
    """Brick stack with a corbelled cap, mortar flaunching and clay pots."""
    lx, ly = BL + UNIT * nx, BL + UNIT * ny
    rows = int((top - base) / ROW)
    x0, y0 = x - lx / 2, y - ly / 2
    walls = [Wall((x0, y0, base), (1, 0, 0), (0, -1, 0), lx), Wall((x0 + lx, y0, base), (0, 1, 0), (1, 0, 0), ly),
             Wall((x0 + lx, y0 + ly, base), (-1, 0, 0), (0, 1, 0), lx), Wall((x0, y0 + ly, base), (0, -1, 0), (-1, 0, 0), ly)]
    out = lambda r: 0.028 if rows - 4 <= r < rows - 1 else 0.012 if r == rows - 5 else 0.0      # noqa: E731
    for i, W in enumerate(walls):
        sheet(gm, W, 0, rows * ROW, [], -.007, "mortar", rows * ROW, cell=.5)
        lay_bricks(gm, W, 0, rows, [], rng, palette, parity=i % 2, own_ends=i % 2 == 0, top=rows * ROW, proud=out)
    T = Wall((x, y, base + rows * ROW), (1, 0, 0), (0, -1, 0))
    T.box(gt, -lx / 2 - .05, lx / 2 + .05, -ly / 2 - .05, ly / 2 + .05, -.02, .07, "stone", .012, (.40, .38, .35))
    for i in range(pots):
        u, h = (i - (pots - 1) / 2) * (lx - .28) / max(pots - 1, 1), rng.choice([.32, .42, .55])
        c = np.array((.40, .17, .09)) * rng.uniform(.6, 1.1)
        T.at(u, 0, .05).lathe(gt, [(.125, 0), (.125, .05), (.105, .07), (.092, h - .05), (.108, h - .03), (.108, h), (.085, h), (.080, h - .2)], "tilepot", 24, c)


# ---------------------------------------------------------------- materials
def _materials(style):
    made = {}

    class T:
        def __init__(s, name, rough=.6, metal=0.0):
            s.m = bpy.data.materials.new("Bldg " + name)
            s.t = s.m.node_tree
            s.b = s.t.nodes["Principled BSDF"]
            s.out = next(n for n in s.t.nodes if n.type == "OUTPUT_MATERIAL")
            s.b.inputs["Roughness"].default_value, s.b.inputs["Metallic"].default_value = rough, metal
            made[name] = s.m
            s.co = s.n("ShaderNodeTexCoord").outputs["Object"]

        def n(s, kind, **k):
            x = s.t.nodes.new(kind)
            for a, v in k.items():
                setattr(x, a, v)
            return x

        def put(s, sock, v):
            s.t.links.new(v, sock) if isinstance(v, bpy.types.NodeSocket) else setattr(sock, "default_value", v)

        def math(s, op, a, b=0.0, c=0.0, clamp=False):
            x = s.n("ShaderNodeMath", operation=op, use_clamp=clamp)
            for i, v in enumerate((a, b, c)):
                s.put(x.inputs[i], v)
            return x.outputs[0]

        def ramp(s, v, a, b, lo=0.0, hi=1.0):
            x = s.n("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
            for i, q in enumerate((v, a, b, lo, hi)):
                s.put(x.inputs[i], q)
            return x.outputs[0]

        def noise(s, size, detail=4, rough=.6, w=0.0, scale=(1, 1, 1), dist=0.0):
            x = s.n("ShaderNodeTexNoise", noise_dimensions="4D")
            m = s.n("ShaderNodeVectorMath", operation="MULTIPLY")
            s.put(m.inputs[0], s.co)
            m.inputs[1].default_value = scale
            s.put(x.inputs["Vector"], m.outputs[0])
            for k, v in (("Scale", .5 / size), ("Detail", detail), ("Roughness", rough), ("W", w), ("Distortion", dist)):
                x.inputs[k].default_value = v
            return x.outputs["Factor"]

        def attr(s, name, out="Fac"):
            return s.n("ShaderNodeAttribute", attribute_name=name).outputs[out]

        def mix(s, f, a, b):
            x = s.n("ShaderNodeMix", data_type="RGBA")
            for i, v in ((0, f), (6, a), (7, b)):
                s.put(x.inputs[i], (*v, 1) if isinstance(v, tuple) and len(v) == 3 else v)
            return x.outputs[2]

        def scale(s, c, f):
            x = s.n("ShaderNodeVectorMath", operation="SCALE")
            s.put(x.inputs[0], c)
            s.put(x.inputs["Scale"], f)
            return x.outputs[0]

        def bump(s, h, dist, normal=None):
            x = s.n("ShaderNodeBump")
            s.put(x.inputs["Height"], h)
            x.inputs["Distance"].default_value = dist
            if normal:
                s.put(x.inputs["Normal"], normal)
            return x.outputs[0]

        def settle(s, col, amount=.5):
            """Dirt that collects in corners and lies on ledges."""
            ao = s.n("ShaderNodeAmbientOcclusion", samples=3)
            ao.inputs["Distance"].default_value = .32
            up = s.n("ShaderNodeSeparateXYZ")
            s.put(up.inputs[0], s.n("ShaderNodeNewGeometry").outputs["Normal"])
            d = s.math("MAXIMUM", s.ramp(ao.outputs["AO"], .72, .22), s.ramp(up.outputs[2], .25, .8, 0, .75))
            d = s.math("MULTIPLY", s.math("MULTIPLY", d, s.ramp(s.noise(.25, 6, .7, 31), .3, .65, .35, 1.0)), amount, clamp=True)
            return s.mix(d, col, s.mix(.3, s.scale(col, .30), (.055, .050, .040)))

        def weather(s, col, dark=.33, damp=True):
            """Runs and soot where the mesh says so, broken into vertical streaks, and damp at the foot."""
            run = s.ramp(s.noise(.045, 4, .6, 3, (1, 1, .05)), .38, .66)
            soft = s.ramp(s.noise(.7, 5, .6, 5), .3, .7, .7, 1.1)
            col = s.scale(col, s.ramp(s.noise(2.6, 4, .55, 41), .32, .68, .80, 1.10))       # big slow drift over the whole front
            g = s.math("MULTIPLY", s.math("MULTIPLY", s.attr("grime"), soft), s.math("MULTIPLY_ADD", run, .85, .45), clamp=True)
            col = s.mix(s.math("MULTIPLY", g, .95), col, s.scale(col, dark))
            if damp:
                d = s.ramp(s.math("MULTIPLY", s.attr("damp"), s.ramp(s.noise(.5, 5, .65, 9), .3, .7, .5, 1.3)), .15, .75)
                col = s.mix(s.math("MULTIPLY", d, .55), col, s.mix(.25, s.scale(col, .42), (.035, .045, .02)))
            return col

    t = T("brick", .86)
    c = t.scale(t.attr("tint", "Color"), t.ramp(t.noise(.035, 6, .7), .25, .75, .70, 1.25))
    c = t.mix(t.math("MULTIPLY", t.ramp(t.noise(.004, 2, .5, 2), .60, .72), .45), c, (.10, .06, .045))
    c = t.mix(t.math("MULTIPLY", t.ramp(t.noise(1.6, 6, .7, 4), .60, .78), .22), c, (.55, .50, .45))          # lime bloom
    t.put(t.b.inputs["Base Color"], t.weather(c))
    t.put(t.b.inputs["Normal"], t.bump(t.noise(.012, 5, .75), .0035))
    t.put(t.b.inputs["Roughness"], t.ramp(t.noise(.05, 3), .3, .7, .74, .95))

    t = T("mortar", .95)
    c = t.mix(t.ramp(t.noise(.5, 6, .7), .3, .7), (.33, .295, .245), (.44, .405, .35))
    c = t.scale(c, t.ramp(t.noise(.006, 3, .6, 2), .3, .7, .75, 1.15))
    t.put(t.b.inputs["Base Color"], t.weather(c))
    t.put(t.b.inputs["Normal"], t.bump(t.noise(.008, 4, .7), .004))

    t = T("plaster", .9)
    base = t.attr("tint", "Color")
    c = t.scale(base, t.ramp(t.noise(1.4, 6, .62), .28, .72, .84, 1.10))
    c = t.mix(t.math("MULTIPLY", t.ramp(t.noise(.35, 6, .7, 6), .5, .8), .18), c, (.62, .57, .48))
    # repairs: a few angular patches in a slightly wrong colour
    cell = t.n("ShaderNodeTexVoronoi", voronoi_dimensions="3D", distance="CHEBYCHEV")
    warp = t.n("ShaderNodeVectorMath")
    t.put(warp.inputs[0], t.co)
    nz = t.n("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 2.5
    t.put(nz.inputs["Vector"], t.co)
    off = t.n("ShaderNodeVectorMath", operation="SCALE")
    t.put(off.inputs[0], nz.outputs["Color"])
    off.inputs["Scale"].default_value = .25
    t.put(warp.inputs[1], off.outputs[0])
    t.put(cell.inputs["Vector"], warp.outputs[0])
    cell.inputs["Scale"].default_value = .55
    pick = t.n("ShaderNodeSeparateColor")
    t.put(pick.inputs[0], cell.outputs["Color"])
    patch = t.math("MULTIPLY", t.math("GREATER_THAN", pick.outputs[0], .90), t.ramp(cell.outputs["Distance"], .62, .58))
    c = t.mix(t.math("MULTIPLY", patch, .5), c, t.mix(.35, t.scale(base, .86), (.44, .42, .38)))
    # hairline cracks: edges of a bent cell pattern, only in some places
    crack = t.n("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
    bent = t.n("ShaderNodeVectorMath")
    t.put(bent.inputs[0], t.co)
    n2 = t.n("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value, n2.inputs["Detail"].default_value = 1.6, 8
    t.put(n2.inputs["Vector"], t.co)
    o2 = t.n("ShaderNodeVectorMath", operation="SCALE")
    t.put(o2.inputs[0], n2.outputs["Color"])
    o2.inputs["Scale"].default_value = 1.1
    t.put(bent.inputs[1], o2.outputs[0])
    t.put(crack.inputs["Vector"], bent.outputs[0])
    crack.inputs["Scale"].default_value = .45
    line = t.math("MULTIPLY", t.ramp(crack.outputs["Distance"], .0035, .0008), t.ramp(t.noise(2.2, 3, .6, 12), .56, .64))
    c = t.mix(t.math("MULTIPLY", line, .65), c, (.07, .06, .05))
    t.put(t.b.inputs["Base Color"], t.settle(t.weather(c, .36), .65))
    nn = t.bump(t.noise(.9, 3, .5, 8), .016)                                                   # trowelled by hand, not flat
    nn = t.bump(t.noise(.012, 4, .7), .0016, nn)
    t.put(t.b.inputs["Normal"], t.bump(t.math("ADD", t.math("MULTIPLY", patch, .6), t.math("MULTIPLY", line, -1.0)), .003, nn))

    for name, rough, metal, tone, rel, size in (("stone", .85, 0, .16, .002, .02), ("stonejoint", .95, 0, .22, .004, .008), ("granite", .6, 0, .10, .0008, .01), ("paint", .42, 0, .07, .0004, .03), ("wood", .45, 0, .16, .0008, .05),
                                                ("iron", .5, 0, .12, .0006, .02), ("zinc", .42, .75, .14, .0010, .25), ("lead", .55, .5, .2, .004, .12),
                                                ("tilepot", .85, 0, .2, .002, .02), ("roomplain", .9, 0, .1, .0005, .05)):
        t = T(name, rough, metal)
        c = t.scale(t.attr("tint", "Color"), t.ramp(t.noise(.30, 6, .65), .28, .72, 1 - tone, 1 + tone))
        if name in ("zinc", "lead"):
            c = t.scale(t.mix(t.ramp(t.noise(.25, 5, .6, 2), .3, .7), (.30, .32, .34), (.42, .44, .45)) if name == "zinc" else
                        t.mix(t.ramp(t.noise(.2, 5), .3, .7), (.13, .135, .145), (.22, .225, .235)), 1.0)
        if name in ("stone", "zinc"):
            c = t.mix(t.math("MULTIPLY", t.ramp(t.noise(.12, 6, .7, 7, (1, 1, .15)), .52, .75), .35), c, t.scale(c, .45))
        if name == "granite":                                              # crystals: feldspar and mica
            c = t.scale(c, t.ramp(t.noise(.007, 2, .5, 51), .38, .62, .55, 1.7))
        if name in ("stone", "granite", "stonejoint"):                    # splashed and rising damp with an uneven edge
            if name == "stone":                                            # open pores and a little sand grain
                pores = t.math("MULTIPLY", t.ramp(t.noise(.0026, 2, .5, 61), .60, .72), t.ramp(t.noise(.09, 3, .6, 62), .35, .6, .25, 1.0))
                c = t.scale(c, t.ramp(t.noise(.003, 2, .6, 63), .25, .75, .84, 1.14))
                c = t.mix(t.math("MULTIPLY", pores, .38), c, t.scale(c, .42))
                grain = t.bump(pores, -.0014)
            level = t.math("MULTIPLY_ADD", t.noise(.26, 7, .62, 52), .62, t.attr("damp"))            # 0.91 lies 40 cm up on average
            wet = t.math("ADD", t.ramp(level, .84, .95, 0, .70), t.ramp(level, .95, 1.3, 0, .30))
            c = t.mix(t.math("MULTIPLY", wet, .85), c, t.mix(.18, t.scale(c, .33), (.038, .046, .024)))
            soot = t.math("MULTIPLY", t.attr("grime"), t.ramp(t.noise(.06, 4, .6, 53, (1, 1, .08)), .3, .7, .35, 1.0), clamp=True)
            c = t.mix(t.math("MULTIPLY", soot, .7), c, t.scale(c, .35))
        t.put(t.b.inputs["Base Color"], t.settle(c, .8 if name != "stonejoint" else .35) if name in ("stone", "granite", "stonejoint") else t.settle(c, .4) if name == "paint" else c)
        t.put(t.b.inputs["Normal"], t.bump(t.noise(size, 4, .65, 1), rel, grain if name == "stone" else None))
        t.put(t.b.inputs["Roughness"], t.ramp(t.noise(.15, 4, .6, 4), .3, .7, max(rough - .10, .1), min(rough + .14, 1)))

    for name in ("tile", "slate"):
        t = T(name, .78 if name == "tile" else .5)
        c = t.scale(t.attr("tint", "Color"), t.ramp(t.noise(.10, 6, .7), .25, .75, .72, 1.22))
        c = t.mix(t.math("MULTIPLY", t.ramp(t.noise(.9, 6, .7, 3), .38, .68, .30, 1.0), t.math("MULTIPLY", t.attr("grime"), 1.3), clamp=True), c, (.045, .042, .036))
        sp = t.math("MULTIPLY", t.ramp(t.noise(.03, 3, .5, 21), .66, .72), t.ramp(t.noise(.8, 4, .6, 22), .45, .65))
        c = t.mix(t.math("MULTIPLY", sp, .7), c, (.42, .41, .32))                                 # lichen spots
        moss = t.ramp(t.math("ADD", t.math("MULTIPLY", t.attr("damp"), .34), t.noise(.14, 7, .72, 25)), .76, .90)
        c = t.mix(moss, c, t.mix(t.noise(.02, 3), (.030, .042, .012), (.080, .085, .026)))
        t.put(t.b.inputs["Base Color"], c)
        t.put(t.b.inputs["Normal"], t.bump(moss, .012, t.bump(t.noise(.015, 4, .7), .0015)))

    t = T("room", .92)
    t.put(t.b.inputs["Base Color"], t.attr("tint", "Color"))
    for name, thin in (("cloth", .25), ("net", 0), ("leaf", .35)):
        t = T(name, .9 if name != "leaf" else .5)
        c = t.attr("tint", "Color")
        t.put(t.b.inputs["Base Color"], c)
        tr, mx = t.n("ShaderNodeBsdfTranslucent"), t.n("ShaderNodeMixShader")
        t.put(tr.inputs["Color"], c)
        mx.inputs[0].default_value = .5 if name == "net" else thin
        t.put(mx.inputs[1], t.b.outputs[0])
        t.put(mx.inputs[2], tr.outputs[0])
        last = mx.outputs[0]
        if name == "net":
            see, both = t.n("ShaderNodeBsdfTransparent"), t.n("ShaderNodeMixShader")
            t.put(both.inputs[0], t.ramp(t.noise(.05, 3), .3, .7, .45, .62))
            t.put(both.inputs[1], see.outputs[0])
            t.put(both.inputs[2], last)
            last = both.outputs[0]
        t.put(t.out.inputs[0], last)
    for name, power in (("lamp", 1.5), ("bulb", 8.0), ("porch", 4.0)):                 # by day a shade is dimmer than a sunlit wall
        t = T(name, .6)
        t.put(t.b.inputs["Emission Color"], t.attr("tint", "Color"))
        t.b.inputs["Emission Strength"].default_value = power
        t.b.inputs["Base Color"].default_value = (.6, .5, .4, 1)

    for name, index, sheets, dusty in (("glass", 1.52, 6.0, .05), ("skylight", 2.3, 6.0, .004)):     # skylight: coated, washed by rain
        _glass(T(name), index, sheets, dusty)
    return made


def _glass(t, index, sheets, dusty):
    """Thin clear sheet. Reflection of `sheets` surfaces together: nF / (1 + (n - 1)F)."""
    clear, shine, mx, fr = t.n("ShaderNodeBsdfTransparent"), t.n("ShaderNodeBsdfGlossy"), t.n("ShaderNodeMixShader"), t.n("ShaderNodeFresnel")
    clear.inputs[0].default_value, shine.inputs["Roughness"].default_value = (.84, .88, .86, 1), .015 if dusty > .01 else .02
    # The node inverts the index on back faces, which would make a single sheet a mirror from inside and leave
    # every room black, so the inverse is handed in there.
    t.put(fr.inputs["IOR"], t.math("MULTIPLY_ADD", t.n("ShaderNodeNewGeometry").outputs["Backfacing"], 1 / index - index, index))
    pane = t.n("ShaderNodeSeparateColor")
    t.put(pane.inputs[0], t.attr("tint", "Color"))
    wob = t.n("ShaderNodeTexNoise", noise_dimensions="4D")
    t.put(wob.inputs["Vector"], t.co)
    t.put(wob.inputs["W"], t.math("MULTIPLY", pane.outputs[0], 40.0))
    t.put(wob.inputs["Scale"], t.math("MULTIPLY_ADD", pane.outputs[1], 1.1, .7))
    wob.inputs["Detail"].default_value = 1.0
    ripple = t.bump(wob.outputs["Factor"], .0050)
    t.put(shine.inputs["Normal"], ripple)
    t.put(fr.inputs["Normal"], ripple)
    face = fr.outputs[0]                                                  # coated double glazing
    many = t.math("DIVIDE", t.math("MULTIPLY", face, sheets), t.math("MULTIPLY_ADD", face, sheets - 1, 1.0))
    dust = t.n("ShaderNodeBsdfDiffuse")
    dust.inputs[0].default_value = (.5, .48, .44, 1)
    md = t.n("ShaderNodeMixShader")
    t.put(md.inputs[0], t.ramp(t.noise(.25, 6, .7, 2, (1, 1, .3)), .35, .85, dusty * .1, dusty))
    t.put(mx.inputs[0], many)
    t.put(mx.inputs[1], clear.outputs[0])
    t.put(mx.inputs[2], shine.outputs[0])
    t.put(md.inputs[1], mx.outputs[0])
    t.put(md.inputs[2], dust.outputs[0])
    t.put(t.out.inputs[0], md.outputs[0])


def _number(text, height):
    """Outline of a numeral as triangles around (0, 0)."""
    curve = bpy.data.curves.new("n", "FONT")
    curve.body, curve.align_x, curve.align_y = text, "CENTER", "CENTER"
    ob = bpy.data.objects.new("n", curve)
    me = ob.to_mesh()
    v = np.array([p.co[:] for p in me.vertices])
    f = [tuple(p.vertices) for p in me.polygons]
    ob.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(curve)
    lo, hi = v.min(0), v.max(0)
    return (v[:, :2] - (lo + hi)[:2] / 2) * height / (hi[1] - lo[1]), f


# ---------------------------------------------------------------- entrance and small parts
# Entrance kits. Houses with consecutive seeds never share one. Stone: material, colour, block length.
KITS = [dict(lamp="lantern", mail="slim", rail="scroll", stone=("stone", (.40, .37, .31), 1.05), door=(.12, .022, .018), brass=(.55, .36, .12)),
        dict(lamp="dish", mail="mixed", rail="square", stone=("granite", (.17, .17, .18), .85), door=(.025, .045, .085), brass=(.42, .43, .44)),
        dict(lamp="bulkhead", mail="steel", rail="steel", stone=("stone", (.34, .245, .15), .62), door=(.10, .055, .028), brass=(.10, .09, .08)),
        dict(lamp="globe", mail="grid", rail="plain", stone=("stone", (.27, .275, .27), .95), door=(.030, .075, .055), brass=(.55, .36, .12))]


def splash():
    """Height above the pavement as 1 at the foot to 0 at one metre. The stone shader wets the lowest 40 cm of it."""
    return lambda u, z: np.clip(1 - z, 0, 1)


def mailboxes(gt, W, x, kind, rng, space):
    """Letter boxes with their right edge at x, no wider than the space to the next window."""
    dark, white = (.03, .03, .03), (.70, .69, .64)
    if kind == "grid":
        k = min(1.0, space / .56)
        x -= .56 * k
        W, x = Wall(W.P(x, 0, 0), W.u * k, W.n), 0.0
        W.z = np.array((0, 0, 1.0))
        W.box(gt, x, x + .56, -.02, .10, 1.10, 1.72, "paint", .006, (.16, .17, .17))
        for i in range(2):
            for j in range(4):
                u, z = x + .02 + i * .265, 1.125 + j * .147
                W.box(gt, u, u + .255, .09, .106, z, z + .137, "paint", .003, (.30, .31, .31))
                W.box(gt, u + .03, u + .225, .104, .110, z + .095, z + .112, "iron", .002, dark)
                W.box(gt, u + .05, u + .15, .104, .108, z + .03, z + .055, "paint", .001, white)
    elif kind == "slim":                                                  # upright boxes in worn cream
        for i in range(min(6, int(space / .125))):
            u = x - .125 * (i + 1)
            t = np.array((.52, .47, .36)) * rng.uniform(.88, 1.06)
            W.box(gt, u, u + .118, -.02, .085, 1.15, 1.55, "paint", .005, t)
            W.box(gt, u - .002, u + .120, -.02, .098, 1.55, 1.572, "paint", .005, t * .9)
            W.box(gt, u + .016, u + .102, .080, .0875, 1.488, 1.503, "iron", .002, dark)
            W.box(gt, u + .022, u + .096, .080, .0885, 1.40, 1.425, "paint", .001, white)
            W.at(u + .059, .085, 1.27).lathe(gt, [(.009, -.002), (.009, .005), (0, .006)], "zinc", 10, axis="n")
    elif kind == "steel":                                                 # flush brushed plate with flaps
        W.box(gt, x - .46, x, -.02, .016, .98, 1.78, "zinc", .003)
        for j in range(6):
            z = 1.02 + j * .125
            W.box(gt, x - .43, x - .03, .012, .024, z, z + .112, "zinc", .003)
            W.box(gt, x - .41, x - .12, .022, .031, z + .055, z + .098, "zinc", .004)
            W.box(gt, x - .105, x - .045, .022, .026, z + .062, z + .09, "paint", .001, white)
    else:                                                                 # everyone screwed up their own
        u = x
        for t, w, h_, z in (((.20, .025, .02), .25, .34, 1.20), ((.035, .038, .04), .27, .30, 1.26), ((.05, .10, .07), .22, .36, 1.16)):
            u -= w + .04
            if x - u > space:
                break
            W.box(gt, u, u + w, -.02, .10, z, z + h_, "paint", .007, t)
            W.at(0, .115, z + h_ + .004, lean=.42).box(gt, u - .008, u + w + .008, -.004, .008, -.075, .060, "paint", .003, np.array(t) * 1.15)
            W.box(gt, u + .05, u + w - .05, .098, .104, z + .12, z + .15, "paint", .001, white)
            W.box(gt, u + .04, u + w - .04, .098, .103, z + .035, z + .085, "iron", .002, dark)


def handrails(gt, W, a, b, c, reach, kind):
    """Rails either side of the steps from the landing at height c down to the pavement."""
    iron = (.022, .024, .024)
    drop = c - .16
    for i, x in enumerate((a - .16, b + .16)):
        if kind == "plain":
            W.tube(gt, [(x, .02, c + .92), (x, .22, c + .92), (x, reach - .12, 1.08), (x, reach - .04, 1.00)], .019, "iron", 10, iron)
            for q, z in ((.12, c), (reach - .14, .16)):
                W.tube(gt, [(x, q, z - .02), (x, q, z + .92)], .012, "iron", 8, iron)
        elif kind == "scroll":                                            # flat bar, thin bars, rolled end
            t = np.linspace(0, 1.6 * PI, 14)
            end = [(x, reach - .10 + (.075 - .008 * q) * math.sin(q), 1.03 + (.075 - .008 * q) * (math.cos(q) - 1) + .0) for q in t]
            W.tube(gt, [(x, .0, c + .90), (x, .15, c + .89), *end], .015, "iron", 8, iron)
            W.tube(gt, [(x, .05, c + .10), (x, reach - .16, .16 + .10)], .009, "iron", 6, iron)
            for q in np.linspace(.08, reach - .16, max(4, round(reach / .13))):
                z = c - drop * min(max((q - .05) / (reach - .21), 0), 1)
                W.tube(gt, [(x, q, z - (.03 if q < .1 or q > reach - .2 else -.09)), (x, q, z + .87)], .0075, "iron", 6, iron)
        elif kind == "square":
            lo = min(.16, c)
            W.box(gt, x - .02, x + .02, [.08, reach - .18], [.12, reach - .14], [c - .02, lo - .02], [c + .95, lo + .95], "iron", .003, (.07, .075, .08))
            for z in (.93, .62, .32):
                W.tube(gt, [(x, .10, c + z), (x, reach - .16, lo + z)], .016 if z > .9 else .010, "iron", 4, (.07, .075, .08))
        elif i:                                                           # one steel tube on the lamp side
            W.tube(gt, [(x, .0, c + .86), (x, .10, c + .90), (x, reach - .08, 1.06), (x, reach + .02, 1.02), (x, reach + .02, .90), (x, reach - .06, .86)], .021, "zinc", 14)
            for q, z in ((.10, c), (reach - .12, .16)):
                W.tube(gt, [(x, q, z - .02), (x, q, z + .90)], .017, "zinc", 12)
                W.at(x, q, z).lathe(gt, [(.045, 0), (.045, .006), (.018, .010)], "zinc", 16)


def entrance(gt, gg, gi, W, h, rng, style, floor, number, kit):
    a, b, c, d = h["u0"], h["u1"], h["z0"], h["z1"]
    n, mid = -.16, (a + b) / 2
    green, (smat, stone, _) = kit["door"], kit["stone"]
    fr = .07
    for x0, x1, y0, y1 in ((a, a + fr, c, d), (b - fr, b, c, d), (a + fr, b - fr, d - fr, d)):
        W.box(gt, x0 - .004, x1 + .004, n - .09, n, y0, y1 + .004, "wood", .006, green)
    head = c + 2.18
    W.box(gt, a + fr, b - fr, n - .08, n + .02, head, head + .08, "wood", .01, green)
    sash(gt, gg, W, a + fr, b - fr, n - .01, head + .08, d - fr, rng, green, (2 if style == "brick" else 3, 0), rail=.04, paint="wood")
    leaf0, leaf1 = a + fr + .004, b - fr - .004
    split = leaf0 + (leaf1 - leaf0) * .70
    for x0, x1, act in ((leaf0, split - .003, True), (split + .003, leaf1, False)):
        N = n - .012
        r = .10 if act else .07
        W.box(gt, [x0, x1 - r, x0 + r, x0 + r, x0 + r], [x0 + r, x1, x1 - r, x1 - r, x1 - r], N - .05, N, [c + .012, c + .012, c + .012, c + .86, head - .11],
              [head - .003, head - .003, c + .24, c + .98, head - .003], "wood", .005, green)
        W.box(gt, x0 + r, x1 - r, N - .036, N - .020, c + .24, c + .86, "wood", .002, np.array(green) * .9)      # sunk panel with raised field
        W.box(gt, x0 + r + .045, x1 - r - .045, N - .03, N - .006, c + .285, c + .815, "wood", .012, green)
        quad(gg, W, [(x0 + r, N - .025, c + .98), (x1 - r, N - .025, c + .98), (x1 - r, N - .025, head - .11), (x0 + r, N - .025, head - .11)], "glass")
        for z in np.linspace(c + .98, head - .11, 4)[1:-1] if act else ():
            W.box(gt, x0 + r, x1 - r, N - .04, N - .008, z - .012, z + .012, "wood", .004, green)
        W.box(gt, x0 + .02, x1 - .02, N - .002, N + .003, c + .03, c + .17, "zinc", .001)
    brass = kit["brass"]
    hx, hz = split - .055, c + 1.08
    W.box(gt, hx - .02, hx + .02, n - .014, n - .004, hz - .12, hz + .10, "zinc", .004, brass)
    W.tube(gt, [(hx, n - .01, hz), (hx, n + .045, hz), (hx - .02, n + .055, hz), (hx - .13, n + .055, hz)], .010, "zinc", 10, brass)
    W.box(gt, leaf0 + .22, leaf0 + .52, n - .014, n - .004, c + .89, c + .95, "zinc", .003, brass)               # letter slot
    room(gi, W, {"u0": a, "u1": b, "z0": c, "z1": d}, np.random.default_rng(int(rng.integers(1e6))), a - .5, b + .5, c - .001, d + .3, 4.5, n - .09, True)
    # steps
    k = max(1, round(c / .16))
    for i in range(k):
        out = .32 * (k - i) + .10
        side = .22 + .0 * i
        W.box(gt, a - side, b + side, -.10, out + (0 if i else .02), c * i / k - (0.03 if i == 0 else 0.0), c * (i + 1) / k, smat, .012, np.array(stone) * rng.uniform(.92, 1.06), damp=splash())
    W.box(gt, a, b, -.26, .0, c - .03, c + .012, smat, .006, np.array(stone) * .95)
    W.box(gt, mid - .42, mid + .42, .06, .38, c, c + .014, "cloth", .005, (.05, .035, .025))                      # door mat
    gt.step = [float(W.P(q, 0, 0)[0]) for q in (a - .22, b + .22)]
    handrails(gt, W, a, b, c, .32 * k + .02, kit["rail"])
    # bell panel and letter boxes, on the face of the banded render where there is one
    side = .34 if style == "brick" else .42
    W, x = W.at(0, 0 if style == "brick" else .034, 0), b + side
    W.box(gt, x, x + .14, -.02, .022, 1.50, 1.86, "zinc", .004, (1, 1, 1))
    for i in range(6):
        W.box(gt, x + .015, x + .085, .02, .026, 1.535 + i * .05, 1.565 + i * .05, "paint", .002, (.72, .71, .66))
        W.at(x + .11, .022, 1.55 + i * .05).lathe(gt, [(.009, -.002), (.009, .004), (.0, .005)], "zinc", 12, axis="n")
    mailboxes(gt, W, a - side - .06, kit["mail"], rng, h["space"] - side - .10)
    # number plate and lamp
    v, f = _number(str(number), .115)
    x, z = a - side - .12, 2.32
    W.box(gt, x - .12, x + .12, -.01, .012, z - .10, z + .10, "paint", .006, (.012, .035, .16))
    for q in f:
        p = v[list(q)]
        gt.add(W.P(x + p[:, 0], .0135, z + p[:, 1]), [tuple(range(len(q)))], "paint", (.78, .78, .75))


def lamp(gt, gi, S, kind="globe"):
    black, glow = (.03, .03, .03), (1.0, .72, .42)
    if kind == "globe":
        S.box(gt, -.05, .05, -.03, .02, -.07, .07, "iron", .006, black)
        S.tube(gt, [(0, .0, 0), (0, .10, .05), (0, .18, .03)], .011, "iron", 8, black)
        S.at(0, .18, -.10).lathe(gi, [(.0, -.085), (.05, -.07), (.082, -.02), (.085, .02), (.055, .075), (.04, .09)], "porch", 20, glow)
        S.at(0, .18, -.10).lathe(gt, [(.04, .08), (.06, .085), (.055, .115), (.02, .14), (.0, .14)], "iron", 16, black)
    elif kind == "lantern":                                               # four-sided coach lantern on a curled arm
        S.box(gt, -.035, .035, -.03, .015, -.16, .16, "iron", .008, black)
        S.tube(gt, [(0, .0, -.10), (0, .09, -.13), (0, .17, -.08), (0, .19, .02), (0, .19, .10)], .009, "iron", 8, black)
        L = S.at(0, .19, .10)
        L.lathe(gt, [(.0, .0), (.075, .0), (.085, .02), (.0, .02)], "iron", 4, black, smooth=False)
        for i in range(4):
            t = PI / 2 * i
            L.tube(gt, [(.080 * math.cos(t), .080 * math.sin(t), .015), (.125 * math.cos(t), .125 * math.sin(t), .27)], .007, "iron", 5, black)
        L.lathe(gt, [(.140, .265), (.140, .28), (.055, .36), (.045, .375), (.045, .40), (.012, .415), (.012, .45), (.0, .46)], "iron", 4, black, smooth=False)
        L.lathe(gi, [(.0, .05), (.022, .06), (.032, .13), (.022, .19), (.0, .20)], "porch", 12, glow)
    elif kind == "dish":                                                  # enamel shade on a swan neck
        S.lathe(gt, [(.0, .03), (.045, .025), (.05, -.02)], "iron", 16, (.05, .06, .06), axis="n")
        t = np.linspace(0, PI, 10)
        S.tube(gt, [(0, .0, 0), (0, .06, .02), *[(0, .19 - .11 * math.cos(q), .06 + .11 * math.sin(q)) for q in t], (0, .30, .0)], .011, "iron", 8, (.05, .06, .06))
        S.at(0, .30, -.11).lathe(gt, [(.03, .13), (.045, .10), (.07, .075), (.17, .012), (.175, .0), (.170, .002), (.065, .064), (.0, .07)], "paint", 28, (.045, .10, .085))
        S.at(0, .30, -.11).lathe(gi, [(.0, -.035), (.028, -.02), (.034, .01), (.02, .06)], "porch", 14, glow)
    else:                                                                 # oval bulkhead with a wire guard
        S.lathe(gt, [(.115, -.02), (.115, .03), (.100, .042), (.095, .03)], "zinc", 24, axis="n")
        S.lathe(gi, [(.0, .085), (.05, .078), (.082, .055), (.096, .028)], "porch", 24, glow, axis="n")
        t = np.linspace(-1, 1, 9)
        for q in (-.045, .0, .045):
            r = math.sqrt(.108 ** 2 - q * q)
            S.tube(gt, [(q, .034 + .064 * math.sqrt(1 - w * w), r * w) for w in t], .0045, "zinc", 6)


def pot(gt, gi, W, u, n, z, rng):
    """A single clay pot on an outer sill."""
    S, r = W.at(u, n, z), rng.uniform(.8, 1.1)
    S.lathe(gt, [(.0, 0), (.048 * r, 0), (.066 * r, .10 * r), (.073 * r, .10 * r), (.073 * r, .125 * r), (.062 * r, .125 * r), (.0, .105 * r)], "tilepot", 18, np.array((.36, .16, .085)) * rng.uniform(.75, 1.1))
    bloom = [None, (.55, .02, .03), (.62, .55, .50), (.42, .10, .36)][rng.integers(4)]
    leaves(gi, S, 0, 0, .125 * r + .075, (.20, .17, .20), 70, rng, leaf=.026, flowers=bloom, share=.3)


def antenna(gt, x, y, z, rng):
    S = Wall((x, y, z), (1, 0, 0), (0, -1, 0)).at(turn=rng.uniform(-.8, .8))
    grey = (.42, .43, .44)
    S.tube(gt, [(0, 0, 0), (.004, 0, 1.1), (.012, 0, 2.3)], .017, "iron", 8, grey)
    S.tube(gt, [(-.55, 0, 2.15), (.75, 0, 2.18)], .010, "iron", 6, grey)
    for i, q in enumerate(np.linspace(-.5, .72, 12)):
        S.tube(gt, [(q, -.24 + .008 * i, 2.155), (q, .24 - .008 * i, 2.155)], .0045, "iron", 5, grey)
    S.tube(gt, [(0, -.45, 1.6), (0, .45, 1.6)], .008, "iron", 6, grey)
    for q in (-.4, -.15, .15, .4):
        S.tube(gt, [(-.3, q, 1.6), (.3, q, 1.6)], .0045, "iron", 5, grey)


def dish(gt, S, r=.38):
    t = np.linspace(0, 1, 7)
    S.tube(gt, [(0, -.03, 0), (0, .20, 0), (0, .20, .16)], .017, "iron", 8, (.4, .4, .4))
    D = S.at(.0, .24, .22, lean=.45, turn=.5)
    D.lathe(gt, [(r * q, .28 * r * q * q) for q in t] + [(r, .28 * r - .008)] + [(r * q, .28 * r * q * q - .008) for q in t[::-1]], "paint", 28, (.62, .62, .60), axis="n")
    D.tube(gt, [(0, .06, -r), (0, .40, -.10)], .009, "iron", 6, (.4, .4, .4))
    D.lathe(gt, [(0, .36), (.03, .36), (.03, .44), (0, .44)], "paint", 12, (.5, .5, .5), axis="n")


def sill(gt, W, h, out=.065, tint=(.46, .44, .40), high=.075, mat="stone", ear=.09, back=.12):
    """Weathered sill with sloping top, nose and a drip groove under it."""
    z = h["z0"]
    W.strip(gt, [(-back, z + .004), (-back, z - high), (-.004, z - high), (out - .028, z - high), (out - .028, z - high + .012), (out - .016, z - high + .012), (out - .016, z - high),
                 (out - .004, z - high), (out, z - high + .005), (out, z - .024), (out - .006, z - .017)], h["u0"] - ear, h["u1"] + ear, mat, tint)


def railing(gt, W, p, q, ln, z, kind, iron):
    """Balcony ironwork between two corners. 0 bars with rings, 1 crosses with a boss, 2 plain bars with collars, 3 bellied bars."""
    (ua, na), (ub, nb) = p, q
    du, dn = (ub - ua) / ln, (nb - na) / ln
    ring = np.linspace(0, 2 * PI, 13)
    at = lambda t, y, out=0.0: (ua + du * t + dn * -out, na + dn * t + du * out, z + y)          # noqa: E731
    if kind == 1:
        m = max(1, round(ln / .50))
        w = ln / m
        W.tube(gt, [at(0, .80), at(ln, .80)], .008, "iron", 6, iron)
        for i in range(m + 1):
            W.tube(gt, [at(i * w, -.01), at(i * w, 1.02)], .013, "iron", 4, iron)
            if i == m:
                break
            c = (i + .5) * w
            for a, b in ((.10, .80), (.80, .10)):
                W.tube(gt, [at(i * w, a), at(c, .45), at(i * w + w, b)], .0085, "iron", 5, iron)
            W.tube(gt, [at(c + .075 * math.cos(t), .45 + .075 * math.sin(t)) for t in ring], .008, "iron", 5, iron, caps=False)
            for e in (.25, .75):
                W.tube(gt, [at((i + e) * w, .10), at((i + e) * w, .80)], .006, "iron", 5, iron)
            for e in (1 / 6, .5, 5 / 6):                                # small rings between the two upper rails
                W.tube(gt, [at((i + e) * w + .055 * math.cos(t), .86 + .055 * math.sin(t)) for t in ring], .0055, "iron", 5, iron, caps=False)
        return
    m = max(2, round(ln / .115))
    for i in range(m + 1):
        t, big = ln * i / m, i % 8 == 0
        if kind == 3 and not big:
            y = np.linspace(-.01, 1.02, 12)
            belly = .11 * np.exp(-((y - .28) / .22) ** 2)
            W.tube(gt, [at(t, h, e if du > .5 else 0) for h, e in zip(y, belly)], .008, "iron", 6, iron)
            continue
        W.tube(gt, [at(t, -.01), at(t, 1.02)], .014 if big else .0075, "iron", 6, iron)
        if kind == 2 and not big:
            for h in (.30, .72):
                W.tube(gt, [at(t, h - .018), at(t, h), at(t, h + .018)], (.009, .015, .009), "iron", 6, iron)
        if kind == 0 and i % 2 == 0 and not big:
            W.tube(gt, [at(t + .046 * math.cos(k), .51 + .085 * math.sin(k)) for k in ring], .0055, "iron", 5, iron, caps=False)


# ---------------------------------------------------------------- the two houses
def _brick_house(width, depth, floors, seed, party):
    rng = np.random.default_rng(seed)
    gm, gt, gg, gi, gr = (Geo() for _ in range(5))
    L, D = snap(width), snap(depth)
    fh, base = 42 * ROW, 0.60
    rows = floors * 42 + 5
    H = base + rows * ROW
    x0, x1 = -L / 2, L / 2
    front = Wall((x0, 0, 0), (1, 0, 0), (0, -1, 0), L)
    right = Wall((x1, 0, 0), (0, 1, 0), (1, 0, 0), D)
    rear = Wall((x1, D, 0), (-1, 0, 0), (0, 1, 0), L)
    left = Wall((x0, D, 0), (0, -1, 0), (-1, 0, 0), D)
    bays = max(3, 2 * round(L / 7.2) + 1)
    mid = bays // 2
    pale = [(.70, .69, .64), (.62, .60, .53), (.72, .71, .69)][rng.integers(3)]

    def cells(c, m):
        """Opening edges on the bond, so jambs end in whole bricks and closers."""
        k0 = round((c - (UNIT * m - BL) / 2 - BL) / UNIT)
        return BL + UNIT * k0, UNIT * (k0 + m)

    def openings(W, n, face):
        out = []
        for f in range(floors):
            z = base + f * fh
            for i in range(n):
                c = W.L * (i + .5) / n
                if face == "front" and i == mid:
                    if f == 0:
                        a, b = cells(c, 5)
                        out.append(dict(kind="door", u0=a, u1=b, z0=.45, z1=base + 35 * ROW, floor=f))
                    if f < floors - 1:                             # stair windows sit at the half landings
                        a, b = cells(c, 4)
                        out.append(dict(kind="window", u0=a, u1=b, z0=z + 41 * ROW + 11 * ROW, z1=z + 41 * ROW + 30 * ROW, floor=f, stair=True))
                    continue
                a, b = cells(c, 5 if (i in (0, bays - 1) and face == "front") else 4)
                out.append(dict(kind="window", u0=a, u1=b, z0=z + 12 * ROW, z1=z + 34 * ROW, floor=f, dirt=rng.uniform(.45, .95), run=rng.uniform(.8, 1.8)))
        return out
    pitch, over, verge = PITCH, .42, .16
    ridge = H + math.tan(pitch) * D / 2
    line = lambda u: H - .02 + math.tan(pitch) * np.minimum(u, D - u)            # noqa: E731
    count, kit = 0, KITS[seed % 4]
    smat, stone, block = kit["stone"]
    stone = np.array(stone)
    P = [Party(("brick", floors, depth), q, D, i == 1) if q else None for i, q in enumerate(party)]        # left, right
    beside = {0: P, 2: P[::-1]}                                             # neighbours at the start and end of front and rear wall
    for idx, (W, face) in enumerate(((front, "front"), (right, "side"), (rear, "rear"), (left, "side"))):
        if face == "side" and (Q := P[1 if W is right else 0]):
            low = float(min(Q.mine[:, 1].min(), Q.his[:, 1].min())) - .7
            sheet(gm, W, base - .02, min(low, H - .1), [], -.03, "mortar", H, cell=2.0)
            continue
        ends = [q is None for q in beside[idx]] if face != "side" else (False, False)
        if face == "side":
            holes = []
            for f in range(floors):
                a, b = cells(D / 2, 3)
                holes.append(dict(kind="window", u0=a, u1=b, z0=base + f * fh + 14 * ROW, z1=base + f * fh + 32 * ROW, floor=f, dirt=.7))
        else:
            holes = openings(W, bays, face)
        blocked, heads = [], []
        for h in holes:
            blocked.append((h["u0"], h["u1"], h["z0"], h["z1"]))
            m = round((h["u1"] - h["u0"] + .20) / ROW)
            c = (h["u0"] + h["u1"]) / 2
            heads.append((c - m * ROW / 2 + J / 2, m, h["z1"]))
            blocked.append((heads[-1][0] - J, heads[-1][0] + m * ROW, h["z1"], h["z1"] + 3 * ROW))
        gable = line if face == "side" else None
        ledges = [dict(kind="ledge", u0=-1, u1=99, z0=base + 41 * ROW, reach=.14, dirt=.5)] if face != "side" else []
        if face == "front":
            q = next(h for h in holes if h["kind"] == "door")
            ledges.append(dict(kind="ledge", u0=q["u0"] - .4, u1=q["u1"] + .4, z0=q["z1"] + .32, reach=.35, dirt=.7))
            tall = [h for h in holes if h["kind"] == "window" and not h.get("stair")]
            for q in rng.choice(len(tall), min(3, len(tall)), replace=False):
                tall[q]["tilted"] = True
        up = int((ridge - base) / ROW) + 1 if face == "side" else rows
        sheet(gm, W, base - .02, base + up * ROW if gable is None else ridge, holes, -.007, "mortar", H, grow=.005, roofline=gable, jamb=.13, foot=base)
        band = lambda r: .022 if r == rows - 3 else .045 if r == rows - 2 else .07 if r == rows - 1 else 0.0       # noqa: E731
        if face != "side":
            count += lay_bricks(gm, W, base, rows, blocked, rng, RED, idx % 2, True, None, holes + ledges, H, base, proud=band)
        else:
            count += lay_bricks(gm, W, base, up, blocked, rng, RED, idx % 2, False, line, holes, H + 9, base)
        # soldier course over every opening
        for u, m, z in heads:
            s = u + np.arange(m) * ROW
            j = rng.normal(0, .0011, (m, 2))
            W.box(gm, s + j[:, 0], s + BZ + j[:, 0], -.125, .011 + j[:, 1], z + .002, z + BL, "brick", .004, tints(rng, m, SOLDIER), grime=.10)
        # string course of dentils between ground and first floor
        if face != "side":
            z = base + 41 * ROW
            s = np.arange(BH, W.L - BH, 2 * (BH + J))
            ok = np.ones(len(s), bool)
            for h in holes:
                ok &= ~((s + BH > h["u0"] - .02) & (s < h["u1"] + .02) & (h["z0"] < z + ROW) & (h["z1"] + 3 * ROW > z))
            W.box(gm, s[ok], s[ok] + BH, -.03, .028, z + .003, z + BZ, "brick", .004, tints(rng, int(ok.sum()), RED), grime=.35)
        nh = [h for h in holes if h["kind"] == "door"]
        # plinth: dressed stone with a sloping cap
        blocks(gt, W, -.03, 2, .285, block, nh, smat, stone, .045, rng, .010, back=-.10, ends=[.045 * q for q in ends], damp=splash(), grime=.15, worn=face != "rear")
        cut = [0.0] + [q for h in nh for q in (h["u0"], h["u1"])] + [W.L]
        for a, b in zip(cut[::2], cut[1::2]):
            W.strip(gt, [(-.05, .60), (-.05, .54), (.055, .54), (.06, .545), (.06, .575), (.0, .605)], a - .055 * (a == 0 and ends[0]), b + .055 * (b == W.L and ends[1]), smat, stone * 1.08)
        for i, h in enumerate(holes):
            if h["kind"] == "door":
                continue
            fl, W_ = h["floor"], W
            zf = base + fl * fh
            if h.get("stair"):
                span, zf, zc = (h["u0"] - .7, h["u1"] + .7), h["z0"] - .9, h["z1"] + .35
                deep = 2.6
            elif face == "side":
                span, zc, deep = (h["u0"] - .55, h["u1"] + .55), zf + 2.75, 1.6
            else:
                half = W.L / bays / 2 - .08
                c = W.L * (round(((h["u0"] + h["u1"]) / 2) / W.L * bays - .5) + .5) / bays
                span, zc, deep = (max(c - half, .35), min(c + half, W.L - .35)), zf + 2.78, 3.6
            window(gt, gg, gi, W, h, rng, pale, bars=(0, 0) if not h.get("stair") else (0, 2), transom=0 if h.get("stair") else .74,
                   rooms=(*span, zf, zc, deep), lit=rng.random() < (.17 if face == "front" else .1))
            sill(gt, W, h)
        if face == "front":
            door = nh[0]
            door["space"] = door["u0"] - max(h["u1"] + .10 for h in holes if h["floor"] == 0 and h["u1"] < door["u0"])
            entrance(gt, gg, gi, W, door, rng, "brick", base, int(rng.integers(3, 88)), kit)
            c = (door["u0"] + door["u1"]) / 2
            # small canopy on brackets
            z = door["z1"] + .30
            W.box(gt, c - 1.05, c + 1.05, -.05, .72, z + .02, z + .07, "paint", .006, pale)
            W.strip(gt, [(-.05, z + .36), (-.05, z + .07), (.74, z + .07), (.76, z + .09), (.0, z + .36)], c - 1.08, c + 1.08, "zinc")
            for x in (c - .92, c + .92):
                W.tube(gt, [(x, 0, z - .52), (x, .10, z - .30), (x, .34, z - .06), (x, .58, z + .03)], .020, "iron", 8, (.022, .024, .024))
                W.tube(gt, [(x, .015, z - .55), (x, .015, z + .03)], .016, "iron", 8, (.022, .024, .024))
            lamp(gt, gi, W.at(door["u1"] + .41, 0, 2.35), kit["lamp"])
            # window boxes on a few sills
            wins = [h for h in holes if h["kind"] == "window" and h["floor"] > 0 and not h.get("stair")]
            for h in [wins[i] for i in rng.permutation(len(wins))[:4]]:
                h["planted"] = True
                a, b = h["u0"] + .12, h["u1"] - .12
                W.box(gt, a, b, -.085, .085, h["z0"] + .004, h["z0"] + .16, "tilepot", .01, (.36, .15, .08))
                for x in np.arange(a + .1, b, .19):
                    leaves(gi, W, x, .02, h["z0"] + .24, (.30, .28, .26), 90, rng, leaf=.032, flowers=[(.55, .02, .03), (.60, .12, .25), (.62, .58, .52)][rng.integers(3)], share=.28)
            for h in [wins[i] for i in rng.permutation(len(wins))[:7]]:
                if not h.get("planted"):
                    for q in rng.permutation((.22, .45, .74))[:rng.integers(1, 3)]:
                        pot(gt, gi, W, h["u0"] + (h["u1"] - h["u0"]) * q, -.01, h["z0"] + .002, rng)
        # air bricks near the ground and boiler vents
        for u in (W.L * .14, W.L * .32, W.L * .70, W.L * .88):
            z = base + 3 * ROW
            W.box(gt, u, u + .215, -.02, .004, z, z + .14, "tilepot", .003, (.22, .10, .06))
            uu, zz = (q.ravel() for q in np.meshgrid(np.arange(6), np.arange(3)))
            W.box(gt, u + .018 + uu * .031, u + .038 + uu * .031, -.01, .0052, z + .02 + zz * .04, z + .04 + zz * .04, "iron", .001, (.006, .006, .006))
    # roof: two slopes, boards at the edges, tiles, ridge
    V = (D / 2 + over) / math.cos(pitch)
    ez = H - over * math.tan(pitch) + .06
    vl, vr = (verge if q is None else -q.inset for q in P)                 # roof runs past a free gable, stops at a party wall
    F = Wall((x0 - vl, -over, ez), (1, 0, 0), (0, -math.sin(pitch), math.cos(pitch)))
    B = Wall((x1 + vr, D + over, ez), (-1, 0, 0), (0, math.sin(pitch), math.cos(pitch)))
    RL = L + vl + vr
    lights = [(RL * q - .39, RL * q + .39, V * .40, V * .40 + 1.20) for q in (.22, .72)]
    cx = [x0 + L * .27, x0 + L * .80]
    stacks = [(cx[0], D / 2 - .45, 3), (cx[1], D / 2 + .2, 2)]
    for S, back in ((F, False), (B, True)):
        near = [((x1 + vr) - x if back else x - (x0 - vl), ((D - y if back else y) + over) / math.cos(pitch) - .25) for x, y, _ in stacks]
        S.box(gr, 0, RL, -.055, -.004, .02, V - .01, "wood", .002, (.12, .09, .06))
        pantiles(gr, S, RL, V, rng, CLAY, [] if back else lights, moss=1.0 if back else .38, stacks=near)
        for q, at_end in ((P[1 if back else 0], False), (P[0 if back else 1], True)):                    # bargeboards
            a = -.012 if q is None else 0.0
            if q is None or not q.owner:
                S.box(gt, RL - a - .026 if at_end else a, RL - a if at_end else a + .026, -.17, .048, -.03, V + .02, "paint", .004, np.array(pale) * .92)
        S.box(gt, 0, RL, -.16, .010, -.028, -.002, "paint", .004, np.array(pale) * .92)
        if not back:
            for a, b, c, d in lights:
                S.box(gt, [a, b - .07, a, a], [a + .07, b, b, b], -.02, .095, [c, c, c, d - .09], [d, d, c + .09, d], "zinc", .006, (.5, .5, .5))
                quad(gg, S, [(a + .07, .07, c + .09), (b - .07, .07, c + .09), (b - .07, .07, d - .09), (a + .07, .07, d - .09)], "skylight", (rng.random(), rng.random(), 0))
                quad(gi, S, [(a, -.003, c), (b, -.003, c), (b, -.003, d), (a, -.003, d)], "room", (.022, .021, .020))
                S.box(gt, a - .10, b + .10, -.004, .055, c - .20, c + .01, "lead", .006)
                S.box(gt, [a - .125, b - .01, a - .125], [a + .01, b + .125, b + .125], -.004, .074, [c - .02, c - .02, d - .01], [d + .02, d + .02, d + .16], "lead", .006)
    for W, S in ((front, F), (rear, B)):
        g0, g1 = (vl, vr) if W is front else (vr, vl)
        W.box(gt, -min(g0, .02), W.L + min(g1, .02), .0, over - .03, H - .02 - over * math.tan(pitch) + .02, H - over * math.tan(pitch) + .04, "paint", .003, np.array(pale) * .92)       # soffit
        gutter(gt, W, -g0 + .002, W.L + g1 - .002, over + .055, ez + .005, pipes=(.27, W.L - .27), foot=.05, wall=.0)
    top = H + math.tan(pitch) * (D / 2) + .075
    m = round(RL / .36)
    for i, x in enumerate(x0 - vl + np.arange(m) * RL / m):
        long_ = RL / m + (.05 if i < m - 1 else 0)
        T = Wall((x, D / 2, top - .055 + rng.normal(0, .002)), (0, 1, 0), (1, 0, 0))
        a = np.linspace(-.15, PI + .15, 10)
        big, small = .125, .110
        v = [T.P(r * np.cos(a), q, .75 * r * np.sin(a)) for r, q in ((big, 0), (small, long_), (big - .014, 0))]
        e = np.arange(9)
        gr.add(np.concatenate(v), np.concatenate([np.stack([e, 10 + e, 11 + e, 1 + e], -1), np.stack([20 + e, e, 1 + e, 21 + e], -1)]), "tile", tints(rng, 1, CLAY)[0], grime=.4, damp=.3, smooth=True)
    for i, (x, y, k) in enumerate(stacks):
        z = top - 1.0
        chimney(gm, gt, x, y, z, top + (1.1 if i == 0 else .8), rng, RED, nx=k, pots=k)
        S = F if i == 0 else B                                              # lead flashing dressed round the stack
        u = x - (x0 - vl) if i == 0 else (x1 + vr) - x
        run = (y if i == 0 else D - y) + over
        half = (BL + UNIT * k) / 2 + .02
        lo, hi = (run - .29) / math.cos(pitch), min((run + .29) / math.cos(pitch), V)
        S.box(gt, u - half, u + half, -.05, .105, lo, hi, "lead", .012)
        own = roof_profile("brick", floors, D)
        ys = np.linspace(y - .27, y + .27, 5)
        for q in (-1, 1):
            step_flash(gt, x + q * (half - .02), q, [(yy, float(np.interp(yy, *own.T))) for yy in ys], .15, .03)
        S.box(gt, u - half - .10, u + half + .10, -.02, .082, lo - .16, lo + .02, "lead", .012)
    antenna(gt, cx[0] + .75, D / 2, top - .06, rng)
    # vent pipe through the front slope
    p = F.P(RL * .47, 0, V * .62)
    Wall(p, (1, 0, 0), (0, -1, 0)).tube(gt, [(0, 0, -.05), (0, 0, .55)], .055, "zinc", 14)
    for q, W in ((P[1], right), (P[0], left)):
        if q is None:
            dish(gt, W.at(D * .22, 0, H - 2.2))
            break
    for q, x, side in ((P[0], x0, -1), (P[1], x1, 1)):
        if q and q.owner:
            party_wall(gm, gt, q, x, side, H - .75, rng, np.array((.44, .42, .38)))
    return dict(masonry=gm, trim=gt, glass=gg, inside=gi, roof=gr), count, (width / L, depth / D)


def _town_house(width, depth, floors, seed, party):
    rng = np.random.default_rng(seed)
    gm, gt, gg, gi, gr = (Geo() for _ in range(5))
    L, D = width, depth
    x0, x1 = -L / 2, L / 2
    highs = [3.9] + [3.55 - .18 * i for i in range(floors - 1)]
    floor = town_floors(floors)
    H = floor[-1]
    front = Wall((x0, 0, 0), (1, 0, 0), (0, -1, 0), L)
    right = Wall((x1, 0, 0), (0, 1, 0), (1, 0, 0), D)
    rear = Wall((x1, D, 0), (-1, 0, 0), (0, 1, 0), L)
    left = Wall((x0, D, 0), (0, -1, 0), (-1, 0, 0), D)
    edge = .75                                                             # clear strip at the corners for quoins and downpipes
    bays = max(3, int((L - 2 * edge) / 2.34))
    bays -= 1 - bays % 2
    mid = bays // 2
    paint = [(.62, .47, .27), (.60, .53, .40), (.55, .36, .27), (.50, .52, .46)][rng.integers(4)]
    trim_c = (.66, .63, .56)
    shut = [(.055, .10, .085), (.16, .19, .20), (.085, .12, .06)][rng.integers(3)]
    pale = (.70, .69, .65)
    pitch_u = (L - 2 * edge) / bays
    count, kit = 0, KITS[seed % 4]
    smat, stone, block = kit["stone"]
    P = [Party(("plaster", floors, depth), q, D, i == 1) if q else None for i, q in enumerate(party)]      # left, right
    beside = {0: P, 2: P[::-1]}
    stop = [None if q is None else 0.0 for q in P]                          # string courses run to the plot line
    stop_top = [None if q is None else q.inset for q in P]                  # cornice ends against the head of the party wall
    i0, i1 = (mid - 1, mid + 1) if bays >= 5 else (mid, mid)
    zb, u0, u1, out = floor[1] + .02, edge + pitch_u * i0 + .30, edge + pitch_u * (i1 + 1) - .30, .95
    balcony = (zb, u0, u1, out)
    for idx, (W, face) in enumerate(((front, "front"), (right, "side"), (rear, "rear"), (left, "side"))):
        if face == "side" and (Q := P[1 if W is right else 0]):
            low = float(min(Q.mine[:, 1].min(), Q.his[:, 1].min())) - .7
            sheet(gm, W, .0, min(low, H - .3), [], -.03, "plaster", H, tint=paint, cell=2.0)
            continue
        ends = [q is None for q in beside[idx]] if face != "side" else (False, False)
        holes = []
        n = bays if face != "side" else 1
        for f in range(floors):
            for i in range(n):
                c = edge + pitch_u * (i + .5) if face != "side" else W.L / 2
                if face == "front" and f == 0 and i == mid:
                    holes.append(dict(kind="door", u0=c - .72, u1=c + .72, z0=.36, z1=3.25, floor=0, bay=i))
                    continue
                w = 1.12 if face != "side" else .9
                if f == 1 and face == "front":                                # tall doors to the balcony
                    z0, z1 = floor[f] + .06, floor[f] + 2.62
                elif f == 0:
                    z0, z1 = floor[f] + .95, floor[f] + 2.85
                else:
                    z0, z1 = floor[f] + .80, floor[f] + (2.50 if f < floors - 1 else 2.28)
                holes.append(dict(kind="window", u0=c - w / 2, u1=c + w / 2, z0=z0, z1=z1, floor=f, bay=i, ear=.15 if f else .06, dirt=rng.uniform(.5, 1.0) if f != 1 or face != "front" else .3, run=rng.uniform(.8, 2.0)))
        z_rust = floor[1] - .28
        ledges = [dict(kind="ledge", u0=-1, u1=99, z0=floor[1] - .27, reach=.22, dirt=.6)]
        if floors > 3:
            ledges.append(dict(kind="ledge", u0=-1, u1=99, z0=floor[-2] + .03, reach=.14, dirt=.5))
        if face == "front":
            ledges.append(dict(kind="ledge", u0=balcony[1], u1=balcony[2], z0=balcony[0] - .15, reach=.55, dirt=.8))
            tall = [h for h in holes if h["kind"] == "window" and h["floor"] != 1]
            for q in rng.choice(len(tall), min(3, len(tall)), replace=False):
                tall[q]["tilted"] = True
        sheet(gm, W, .55, H - .30, holes, 0.0, "plaster", H - .60, tint=paint, jamb=.16, foot=.55, cell=.13, ledges=ledges)
        # ground floor in banded render, base in stone
        gh = [h for h in holes if h["floor"] == 0]
        nh = [h for h in holes if h["kind"] == "door"]
        if face != "side":
            hh = (z_rust - .62) / 8
            blocks(gm, W, .62, 8, hh, 1.15, gh, "plaster", np.array(paint) * .97, .034, rng, .014, gap=.030, back=-.02, grime=lambda u, z: .14 + grime_at(u, z, ledges, 1e3, 0)[0],
                   ends=[.034 * q for q in ends])
        blocks(gt, W, -.03, 1, .64, block * 1.35, nh, smat, stone, .06, rng, .012, back=-.05, ends=[.06 * q for q in ends], damp=splash(), grime=.15, worn=face != "rear")
        half = pitch_u / 2 - .08
        for h in holes:
            if h["kind"] == "door":
                continue
            f, c = h["floor"], (h["u0"] + h["u1"]) / 2
            a, b, z0, z1 = h["u0"], h["u1"], h["z0"], h["z1"]
            deep = 3.6 if face != "side" else 1.6
            hw = half if face != "side" else 1.0
            tall = f == 1 and face == "front"
            window(gt, gg, gi, W, h, rng, pale, set_back=.15, bars=(0, 2) if not tall else (0, 3), transom=.74 if f < 2 else 0,
                   rooms=(max(c - hw, .4), min(c + hw, W.L - .4), floor[f], floor[f] + highs[f] - .32, deep), lit=rng.random() < .15)
            if not tall:
                sill(gt, W, h, .085, trim_c, .07, "plastertrim", .15 if f else .06, back=.15)
            if f == 0 and face == "front":                                    # keystone and iron guard
                W.strip(gt, [(-.02, z1 + .40), (-.02, z1 - .025), (.060, z1 - .025), (.085, z1 + .40)], c - .13, c + .13, "plastertrim", trim_c)
                zz = np.arange(a + .09, b - .04, .115)
                for x in zz:
                    W.tube(gt, [(x, -.06, z0 + .03), (x, -.06, z0 + .78)], .0075, "iron", 6, (.02, .022, .022))
                W.box(gt, a - .01, b + .01, -.068, -.052, [z0 + .05, z0 + .74], [z0 + .072, z0 + .762], "iron", .002, (.02, .022, .022))
            if f and face != "side":
                begin = gt.n
                # moulded surround
                for q0, q1, pr in ((.0, .055, .030), (.055, .115, .046), (.115, .145, .062)):
                    W.box(gt, [a - q1, b + q0], [a - q0, b + q1], -.03, pr, z0 - (.0 if not tall else .0), z1 + q0, "plastertrim", .006, trim_c)
                    W.box(gt, a - q1, b + q1, -.03, pr, z1 + q0, z1 + q1, "plastertrim", .006, trim_c)
                gt.log.append(("frame", begin, gt.n, (face, f, h["bay"])))
            if f == 1 and face == "front":                                    # frieze and pediment over the main floor
                z = z1 + .145
                W.box(gt, a - .13, b + .13, -.02, .040, z, z + .17, "plastertrim", .004, trim_c)
                if seed % 2 == 0 and h["bay"] % 2 == mid % 2:             # other houses carry flat hoods on every window
                    W.box(gt, a - .24, b + .24, -.02, .15, z + .17, z + .225, "plastertrim", .010, trim_c)
                    wdt = (b - a) / 2 + .26
                    v = [(-wdt, z + .225), (wdt, z + .225), (0, z + .60)]
                    p = np.array([(c + x, q, y) for q in (.05, -.02) for x, y in v])
                    gt.add(W.P(p[:, 0], p[:, 1], p[:, 2]), [(0, 1, 2)], "plastertrim", trim_c)
                    run = math.hypot(wdt, .375)
                    for s in (-1, 1):                                       # raking mouldings
                        an = math.atan2(.375, wdt)
                        q = [(c + s * wdt, z + .225), (c, z + .60)]
                        d = np.array([-math.sin(an) * -s, math.cos(an)]) if s < 0 else np.array([math.sin(an), math.cos(an)])
                        d = np.array([s * math.sin(an), math.cos(an)])
                        pts = [(q[0][0], q[0][1]), (q[1][0], q[1][1]), (q[1][0], q[1][1] + .07 / math.cos(an)), (q[0][0] + d[0] * .07, q[0][1] + d[1] * .07)]
                        pr = np.array([(x, o, y) for o in (.16, -.02) for x, y in pts])
                        fc = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
                        gt.add(W.P(pr[:, 0], pr[:, 1], pr[:, 2]), [k if s < 0 else k[::-1] for k in fc], "plastertrim", trim_c)
                    W.strip(gt, [(-.02, z + .60 + .115), (.17, z + .60 + .10), (.17, z + .60 + .02), (-.02, z + .60 + .02)][::-1], c - .05, c + .05, "plastertrim", trim_c)
                else:
                    W.strip(gt, [(-.02, z + .17), (.06, z + .17), (.09, z + .20), (.09, z + .225), (.16, z + .25), (.16, z + .285), (-.02, z + .31)], a - .25, b + .25, "plastertrim", trim_c)
            if f >= 2 and face != "side":                                     # louvred shutters, folded back or half closed
                w = (b - a) / 2
                for s in (-1, 1):
                    x_h = a - .012 if s < 0 else b + .012
                    # most stand 170 to 180 degrees open, folded back on the wall, a few swing at 120 to 150
                    ang = math.radians(rng.uniform(1, 10) if rng.random() < .82 else rng.uniform(30, 60))
                    S, first = W.at(x_h, .070, z0 + .01, turn=s * ang), gt.n
                    lo, hi = (-w, 0) if s < 0 else (0, w)
                    zt = z1 - z0 - .02
                    S.box(gt, [lo, hi - .055, lo + .055, lo + .055, lo + .055], [lo + .055, hi, hi - .055, hi - .055, hi - .055], 0, .034, [0, 0, 0, zt * .46, zt - .07], [zt, zt, .09, zt * .46 + .07, zt], "paint", .004, shut)
                    z = np.r_[np.arange(.105, zt * .46 - .01, .036), np.arange(zt * .46 + .085, zt - .08, .036)]
                    v = np.stack([S.P(x, q, z + y) for x, q, y in ((lo + .05, .030, -.012), (hi - .05, .030, -.012), (hi - .05, .004, .030), (lo + .05, .004, .030),
                                                                    (lo + .05, .026, -.017), (hi - .05, .026, -.017))], 1)
                    fc = np.array([(0, 1, 2, 3), (4, 5, 1, 0)])
                    gt.add(v.reshape(-1, 3), (fc[None] + np.arange(len(z))[:, None, None] * 6).reshape(-1, 4), "paint", np.array(shut) * rng.uniform(.9, 1.15))
                    for q in (.25, zt - .3):                                 # strap hinge on a wall pin
                        S.box(gt, *((-.18, .02) if s < 0 else (-.02, .18)), .032, .040, q, q + .03, "iron", .002, (.02, .02, .02))
                    W.box(gt, x_h - .012 if s > 0 else x_h - .012, x_h + .012, -.02, .078, [z0 + .24, z1 - .31], [z0 + .30, z1 - .25], "iron", .003, (.02, .02, .02))
                    gt.log.append(("shutter", first, gt.n, (face, f, h["bay"])))
        if face == "front":
            door = nh[0]
            door["space"] = door["u0"] - max(h["u1"] + .10 for h in holes if h["floor"] == 0 and h["u1"] < door["u0"])
            entrance(gt, gg, gi, W, door, rng, "plaster", .36, int(rng.integers(3, 88)), kit)
            a, b, z1 = door["u0"], door["u1"], door["z1"]
            for s, x in ((-1, a), (1, b)):                                    # pilasters and entablature
                p0, p1 = (x - .30, x - .02) if s < 0 else (x + .02, x + .30)
                W.box(gt, p0, p1, -.02, .10, .34, z1 + .06, "stone", .008, trim_c)
                W.box(gt, p0 - .035, p1 + .035, -.02, .135, .34, .60, "stone", .010, trim_c)
                W.box(gt, p0 - .03, p1 + .03, -.02, .13, [z1 - .06, z1 + .03], [z1 - .03, z1 + .07], "stone", .008, trim_c)
            W.box(gt, a - .33, b + .33, -.02, .11, z1 + .07, z1 + .27, "stone", .006, trim_c)
            lamp(gt, gi, W.at(b + .47, .034, 2.35), kit["lamp"])
            # balcony slab on consoles
            zb, u0, u1, out = balcony
            W.strip(gt, [(-.10, zb), (-.10, zb - .17), (out - .10, zb - .17), (out - .06, zb - .12), (out - .02, zb - .10), (out, zb - .07), (out, zb - .01), (out - .01, zb)], u0, u1, "stone", (.47, .45, .41), grime=.25)
            for x in np.linspace(u0 + .28, u1 - .28, 2 * (i1 - i0 + 1)):
                W.strip(gt, [(-.03, zb - .16), (-.03, zb - .80), (.05, zb - .80), (.10, zb - .72), (.12, zb - .58), (.20, zb - .42), (.40, zb - .32), (.62, zb - .30), (.68, zb - .24), (.68, zb - .16)][::1], x - .085, x + .085, "stone", (.47, .45, .41))
            iron = (.018, .020, .021)
            ps = [(u0 + .05, .0), (u0 + .05, out - .06), (u1 - .05, out - .06), (u1 - .05, .0)]
            for (ua, na), (ub, nb) in zip(ps, ps[1:]):
                ln = math.hypot(ub - ua, nb - na)
                for z, r in ((zb + 1.02, .021), (zb + .92, .009), (zb + .10, .010)):
                    W.tube(gt, [(ua, na, z), (ub, nb, z)], r, "iron", 8, iron)
                railing(gt, W, (ua, na), (ub, nb), ln, zb, seed % 4, iron)
            for x in np.arange(u0 + .55, u1 - .8, 1.25):                     # flower troughs hung on the rail, chair and table
                if rng.random() < .62:
                    W.box(gt, x, x + .72, out - .28, out - .09, zb + .66, zb + .84, "tilepot", .012, (.30, .13, .075))
                    fl = [(.55, .02, .03), (.60, .10, .22), (.62, .57, .50)][rng.integers(3)]
                    for q in np.arange(x + .08, x + .7, .15):
                        leaves(gi, W, q, out - .16, zb + .93, (.30, .34, .32), 110, rng, leaf=.033, flowers=fl, share=.30)
            x = L / 2 + .2
            W.at(x, .55, zb).lathe(gt, [(.0, .70), (.30, .70), (.30, .72), (.0, .72)], "iron", 24, (.12, .14, .13))
            W.tube(gt, [(x, .55, zb), (x, .55, zb + .71)], .018, "iron", 8, (.12, .14, .13))
            W.at(x, .55, zb).lathe(gt, [(.0, .0), (.20, .0), (.20, .015), (.02, .03)], "iron", 20, (.12, .14, .13))
            W.at(u1 - .45, .40, zb).lathe(gt, [(.0, 0), (.14, 0), (.19, .32), (.175, .32), (.16, .28), (.0, .28)], "tilepot", 20, (.36, .17, .10))
            leaves(gi, W, u1 - .45, .40, zb + .78, (.55, .55, 1.0), 420, rng, green=(.035, .075, .025), leaf=.045)
            wins = [h for h in holes if h["kind"] == "window" and h["floor"] >= 2 or h["kind"] == "window" and h["floor"] == 0]
            for h in [wins[i] for i in rng.permutation(len(wins))[:5]]:
                for q in rng.permutation((.22, .5, .78))[:rng.integers(1, 3)]:
                    pot(gt, gi, W, h["u0"] + (h["u1"] - h["u0"]) * q, .005, h["z0"] + .002, rng)
            # cable and junction box under the string course
            pts = [(x, .012 if x > 0 else 0, floor[1] - .36 - .006 * math.sin(x * 3)) for x in np.linspace(.4, L - .4, 50)]
            front.tube(gt, [(u, .045, z) for u, _, z in pts], .006, "iron", 6, (.03, .03, .03))
            front.box(gt, L - .62, L - .44, .02, .10, floor[1] - .46, floor[1] - .28, "paint", .005, (.42, .42, .40))
        for u in (W.L * .10, W.L * .30, W.L * .72, W.L * .9):
            W.box(gt, u - .13, u + .13, .05, .066, .22, .40, "iron", .003, (.035, .037, .037))                   # cellar vents
            W.box(gt, u - .10 + np.arange(8) * .027, u - .087 + np.arange(8) * .027, .06, .068, .245, .375, "iron", .001, (.004, .004, .004))
        if face == "side" and (idx == 1 or P[1]):
            dish(gt, W.at(W.L * .24, 0, H - 2.4))
    # quoins at the corners, string courses, main cornice with brackets
    for i, z in enumerate(np.arange(floor[1] + .02, H - .95, .335)):
        w = .46 if i % 2 else .30
        for sx in (-1, 1):
            free = P[(sx + 1) // 2] is None
            for y0, sy in ((0, -1), (D, 1)):
                a, b = sorted((sx * L / 2 + sx * (.028 if free else 0), sx * L / 2 - sx * w))
                e, g = sorted((y0 + sy * .028, y0 - sy * (.76 - w)))
                Wall((0, 0, 0), (1, 0, 0), (0, -1, 0)).box(gt, a, b, -g, -e, z, z + .318, "plastertrim", .012, np.array(trim_c) * rng.uniform(.94, 1.03))
                gt.log.append(("quoin", gt.n - 24, gt.n, None))
    s1 = floor[1]
    around(gt, x0, x1, 0, D, [(-.01, s1 - .28), (.05, s1 - .28), (.055, s1 - .23), (.09, s1 - .20), (.09, s1 - .17), (.14, s1 - .13), (.15, s1 - .10), (.15, s1 - .075), (-.01, s1 - .03)], "plastertrim", trim_c, stop=stop)
    if floors > 3:
        s2 = floor[-2]
        around(gt, x0, x1, 0, D, [(-.01, s2 + .02), (.035, s2 + .02), (.045, s2 + .06), (.075, s2 + .09), (.075, s2 + .12), (-.01, s2 + .15)], "plastertrim", trim_c, stop=stop)
    c0 = H - .62
    cor = [(-.01, c0), (.04, c0), (.05, c0 + .05), (.05, c0 + .30), (.08, c0 + .33), (.10, c0 + .37), (.12, c0 + .40), (.46, c0 + .43), (.46, c0 + .50), (.49, c0 + .52), (.52, c0 + .57), (.56, c0 + .60), (.57, c0 + .63), (.57, c0 + .66), (.0, c0 + .74)]
    around(gt, x0, x1, 0, D, cor, "plastertrim", trim_c, stop=stop_top, grime=.15)
    for W in (front, right, rear, left):
        if (W is right and P[1]) or (W is left and P[0]):
            continue
        k = round(W.L / .52)
        u = (np.arange(k) + .5) * W.L / k
        u = u[(u > .30) & (u < W.L - .30)] if any(P) else u
        W.box(gt, u - .055, u + .055, .03, .40, c0 + .24, c0 + .425, "plastertrim", .008, trim_c)
        W.box(gt, u - .062, u + .062, .03, .43, c0 + .395, c0 + .43, "plastertrim", .006, trim_c)
    # mansard: steep slates, zinc hips and top, dormers over the bays
    zr, ins, up = H + .10, .62, 2.55
    lean = math.atan2(ins, up)
    V = math.hypot(ins, up)
    for W in (front, right, rear, left):
        if (W is right and P[1]) or (W is left and P[0]):
            continue
        S = W.at(0, .10, zr, lean=lean)
        s0, s1 = beside[0 if W is front else 2] if W in (front, rear) else (None, None)
        e0, e1 = ((-.10, ins) if q is None else (q.inset, 0.0) for q in (s0, s1))      # start at the eaves and how far the hip leans in
        holes = []
        if W in (front, rear):
            for i in range(bays):
                c = edge + pitch_u * (i + .5)
                holes.append((c - .665, c + .665, .10, 2.12))
        slope = lambda v: (e0[0] + e0[1] * v / V, W.L - e1[0] - e1[1] * v / V)          # noqa: E731
        for v0, v1 in ((0, .12), (.12, 2.08), (2.08, V)):                    # underlay, open behind the dormers
            cuts = [q for h in holes for q in (h[0] + .06, h[1] - .06)] if v0 == .12 else []
            lo, hi = [slope(v0)[0], *cuts, slope(v0)[1]], [slope(v1)[0], *cuts, slope(v1)[1]]
            for i in range(0, len(lo), 2):
                quad(gr, S, [(lo[i], 0, v0), (lo[i + 1], 0, v0), (hi[i + 1], 0, v1), (hi[i], 0, v1)], "lead")
        slates(gr, S, slope(0), slope(V), V, rng, holes)
        if s0 is None:
            S.tube(gt, [(-.10, .02, 0), (-.10 + ins, .02, V)], .045, "zinc", 10)
        if W in (front, rear):
            for i in range(bays):
                _dormer(gt, gg, gi, W, edge + pitch_u * (i + .5), zr, ins, up, rng, pale, W is front)
    gz = zr - .03
    for W in (front, rear):                                                 # box gutter behind the cornice edge, pipes at the ends
        s0, s1 = beside[0 if W is front else 2]
        gutter(gt, W, -.35 if s0 is None else s0.inset + .002, W.L + .35 if s1 is None else W.L - s1.inset - .002, .42, gz, r=.075, pipes=(.545, W.L - .545), foot=.05, wall=.05)
    a0, a1, b0, b1 = x0 - .10 + ins, x1 + .10 - ins, -.10 + ins, D + .10 - ins
    a0, a1 = a0 if P[0] is None else x0 + P[0].inset, a1 if P[1] is None else x1 - P[1].inset
    zt = zr + up
    around(gt, a0, a1, b0, b1, [(-.02, zt - .06), (.05, zt - .06), (.075, zt - .02), (.07, zt + .04), (-.05, zt + .07)], "zinc", stop=[None if q is None else 0.0 for q in P])
    ym, rise = (b0 + b1) / 2, .85
    hip = (b1 - b0) / 2
    h0, h1 = 0.0 if P[0] else hip, 0.0 if P[1] else hip
    p = np.array([(a0, b0, zt + .05), (a1, b0, zt + .05), (a1, b1, zt + .05), (a0, b1, zt + .05), (a0 + h0, ym, zt + rise), (a1 - h1, ym, zt + rise)])
    gr.add(p, [(0, 1, 5, 4), (2, 3, 4, 5)], "zinc")
    gr.add(p, [(1, 2, 5), (3, 0, 4)], "zinc")
    for x in np.arange(a0 + .3, a1, .55):                                    # standing seams
        reach = min(1.0, 1.0 if P[0] else (x - a0) / hip, 1.0 if P[1] else (a1 - x) / hip)
        for y0, s in ((b0, 1), (b1, -1)):
            Q = Wall((x, y0, zt + .055), (0, s, (rise - .05) / hip), (1, 0, 0))
            Wall((x, y0, zt + .05), (1, 0, 0), (0, -1, 0)).tube(gr, [(0, 0, 0), (0, -s * hip * reach, (rise - .05) * reach)], .013, "zinc", 4, caps=False)
    cz = zt - .1
    chimney(gm, gt, x0 + .95, ym - 1.4, cz, zt + 2.0, rng, RED, nx=1, ny=4, pots=1)
    chimney(gm, gt, x1 - .95, ym + .6, cz, zt + 1.9, rng, RED, nx=1, ny=4, pots=1)
    for x, y in ((x0 + .95, ym - 1.4), (x1 - .95, ym + .6)):               # zinc collar where the stacks leave the roof
        z = zt + .05 + (rise - .05) * (1 - min(abs(abs(y - ym) - .78), hip) / hip)
        C = Wall((x, y, z), (1, 0, 0), (0, -1, 0))
        C.box(gt, -.30, .30, -.81, .81, -.5, .13, "zinc", .006)
    for q, x, side_ in ((P[0], x0, -1), (P[1], x1, 1)):
        if q and q.owner:
            party_wall(gm, gt, q, x, side_, H - .74, rng, np.array(paint) * .93)
    antenna(gt, x0 + L * .38, ym, zt + rise - .05, rng)
    return dict(masonry=gm, trim=gt, glass=gg, inside=gi, roof=gr), count, (1.0, 1.0)


def _dormer(gt, gg, gi, W, c, zr, ins, up, rng, pale, front):
    """Dormer window with slim cheeks and a curved zinc roof standing on the slope."""
    w, z0, z1 = .52, zr + .32, zr + 1.80
    F = W.at(c, .02, 0)
    h = dict(kind="window", u0=-w, u1=w, z0=z0, z1=z1)
    window(gt, gg, gi, F, h, rng, pale, set_back=.05, bars=(0, 1), transom=0, rooms=(-w - .01, w + .01, zr + .05, z1 + .04, 2.2), lit=rng.random() < .12)
    F.box(gt, [-w - .15, w], [-w, w + .15], -.14, .02, z0 - .20, z1 + .02, "paint", .008, pale)
    F.box(gt, -w - .19, w + .19, -.14, .075, z0 - .26, z0 - .19, "zinc", .008)
    F.box(gt, -w - .15, w + .15, -.14, .02, z0 - .19, z0, "paint", .008, pale)
    F.box(gt, [-w - .145, w + .02], [-w - .02, w + .145], -.12 - ins * 1.2, -.10, z0 - .25, z1 + .05, "lead", .004)
    t = np.linspace(-1, 1, 15)
    r = w + .24
    arch = np.stack([t * r, z1 + .06 + .27 * (1 - t ** 2)], -1)
    k = len(arch)
    for mat, n0, n1, lift, tint in (("zinc", .11, -1.0, .035, (1, 1, 1)), ("paint", .04, -.12, .0, pale)):
        lo = np.stack([t * r, np.full(k, z1 + .0)], -1) if mat == "paint" else arch + (0, -.0)
        up_ = arch + (0, lift)
        ring = np.concatenate([up_, lo[::-1]])
        v = np.concatenate([F.P(ring[:, 0], n, ring[:, 1]) for n in (n0, n1)])
        m = len(ring)
        e = np.arange(m)
        gt.add(v, np.stack([e, e + m, (e + 1) % m + m, (e + 1) % m], -1), mat, tint, smooth=False)
        q = [(i, m - 1 - i, m - 2 - i, i + 1) for i in range(k - 1)]
        gt.add(v[:m], q, mat, tint)


def make_building(name="Building", seed=0, width=18.0, depth=12.0, floors=4, style="brick", collection=None, party_left=None, party_right=None):
    if style not in ("brick", "plaster"):
        raise ValueError("style must be brick or plaster")
    if not (8 <= width <= 60 and 8 <= depth <= 30 and 2 <= floors <= 8):
        raise ValueError("need width 8-60 m, depth 8-30 m, 2-8 floors")
    collection = collection or bpy.context.scene.collection
    PARTS.clear()
    parts, count, fit = (_brick_house if style == "brick" else _town_house)(width, depth, floors, seed, (party_left, party_right))
    rng = np.random.default_rng(seed + 99)
    ph, k = rng.uniform(0, 6.28, (3, 3)), rng.uniform(.25, .7, (3, 3))

    def bend(v):
        """Old houses are never straight: a few millimetres of slow drift, nothing at the ground."""
        out = v.copy()
        for ax, amp in enumerate((.004, .006, .005)):
            out[:, ax] += amp * np.sin(v @ k[ax] + ph[ax, 0]) * np.clip(v[:, 2], 0, 1)
        return out * (*fit, 1.0)                                    # whole bricks fitted to the asked width, under 1.5 percent
    mats = _materials(style)
    mats["plastertrim"] = mats["stone"] if style == "brick" else mats["plaster"]
    root = bpy.data.objects.new(name, None)
    root.empty_display_size = 2
    collection.objects.link(root)
    root["style"], root["bricks"] = style, count
    # for the paving: where each downpipe shoe ends (x0, y0, x1, y1, ... front ones first) and the span of the entrance step
    root["downspouts"] = [float(q * k) for p in parts["trim"].spouts for q, k in zip(p, fit)]
    root["door"] = [float(q * fit[0]) for q in parts["trim"].step]
    for key, geo in parts.items():
        ob = bpy.data.objects.new(f"{name} {key}", geo.mesh(f"{name} {key}", mats, bend))
        ob.parent = root
        collection.objects.link(ob)
    used = {m for o in root.children for m in o.data.materials}
    for m in {*mats.values()} - used:
        bpy.data.materials.remove(m)
    return root
