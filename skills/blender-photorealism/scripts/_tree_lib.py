"""Realistic broadleaf trees and shrubs for Cycles, grown by space colonisation, with instanced real leaf geometry.

    import _tree_lib as tree                               # the real_tree tool calls this
    t = tree.make_tree(seed=3, height=12, crown_width=9, species="linden")   # linden, birch, oak
    b = tree.make_shrub(seed=1, height=1.6, width=2.0)

Each result is ONE object at the ground (Z up, metres). Its mesh holds the wood plus loose points, and a Geometry Nodes
modifier puts leafy twigs on the points. Copy it with ob.copy() (linked mesh) or instance it: leaf data is shared.
"""
import math
import time

import bpy
import numpy as np
from mathutils import Vector, noise
from mathutils.bvhtree import BVHTree

SPECIES = {
    # leaf length m, leaves per twig, twig length, crown base share, trunk radius per metre of height, droop
    "linden": dict(lai=6.9, leaf=0.095, count=11, twig=0.34, base=0.17, girth=0.0165, droop=0.10, fork=0.36, leaders=7, up=0.10,
                   top=(0.062, 0.132, 0.022), under=(0.115, 0.165, 0.070), glow=(0.33, 0.50, 0.035), bark=(0.140, 0.122, 0.102)),
    "oak": dict(lai=6.0, fill=0.44, leaf=0.105, count=10, twig=0.28, base=0.20, girth=0.021, droop=0.02, fork=0.30, leaders=7, up=0.03,
                top=(0.056, 0.116, 0.024), under=(0.100, 0.142, 0.066), glow=(0.29, 0.43, 0.035), bark=(0.120, 0.105, 0.088)),
    "birch": dict(lai=6.4, fill=0.50, leaf=0.060, count=19, twig=0.56, base=0.20, girth=0.0095, droop=0.95, fork=0.94, leaders=1, up=0.22,
                  top=(0.066, 0.136, 0.022), under=(0.125, 0.178, 0.070), glow=(0.38, 0.54, 0.040), bark=(0.62, 0.59, 0.54)),
    "hazel": dict(lai=6.5, leaf=0.070, count=9, twig=0.22, base=0.05, girth=0.012, droop=0.05, fork=0.5, leaders=6, up=0.10,
                  top=(0.058, 0.120, 0.022), under=(0.110, 0.158, 0.066), glow=(0.32, 0.48, 0.035), bark=(0.150, 0.120, 0.090)),
}
KEY = "real_tree"


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _boughs(rng, height, width, low):
    """Leafy masses of unequal size spread over the whole crown: (centre, radius). The limbs grow into the big low ones."""
    out, span = [], height - low
    for i in range(18):
        u = (i + 0.5) / 18 * 0.96 + rng.normal(0, 0.025)
        a = i * 2.399 + rng.normal(0, 0.30)
        far = rng.uniform(0.56, 0.90) * math.sin(math.pi * min(max(u, 0.02) * 0.92 + 0.06, 1) ** 0.75) ** 0.7 * 0.5 * width
        out.append((Vector((far * math.cos(a), far * math.sin(a), low + u * span)), width * rng.uniform(0.150, 0.225)))
    return out


# --- growth -----------------------------------------------------------------------------------------------------------
def _attractors(rng, n, species, height, width, low, seed, boughs=()):
    """Light the tree reaches for: denser near the outside, uneven outline, holes between the big boughs."""
    out, off = [], Vector((seed * 13.7, seed * 5.1, seed * 2.3))
    span = height - low
    # Big boughs: separate leafy masses of unequal size around the crown, with sky and shadow between them.
    while len(out) < n:
        c = rng.uniform((-0.62 * width, -0.62 * width, 0), (0.62 * width, 0.62 * width, 1), (4000, 3))
        for x, y, u in c:
            if species == "birch":
                radius = 0.5 * width * min(1, (u * 4.5) ** 0.6) * (1 - u) ** 0.62 * 1.25
            elif species == "oak":
                radius = 0.5 * width * max(math.sin(math.pi * min(u * 0.92 + 0.06, 1) ** 0.85), 0) ** 0.5
            else:
                radius = 0.5 * width * max(math.sin(math.pi * min(u * 0.95 + 0.04, 1) ** 0.72), 0) ** 0.62
            rho, p = math.hypot(x, y), Vector((x, y, low + u * span))
            way = Vector((x, y, (u - 0.45) * span)).normalized()
            radius *= 1 + 0.80 * noise.noise(way * 1.6 + off) + 0.42 * noise.noise(way * 3.7 + off)
            if rho > min(radius, 0.56 * width) or noise.noise(p * (4.2 / width) + off) > 0.24:
                continue
            if boughs and min((p - c0).length * (1 + 0.35 * noise.noise(p * 1.1 + off)) / s0 for c0, s0 in boughs) > 1:
                continue
            if rng.random() > 0.30 + 0.70 * (rho / max(radius, 0.01)) ** 1.5:
                continue
            out.append(p[:])
            if len(out) >= n:
                break
    out = np.array(out)                                    # lonely points would grow stray shoots past the outline
    near = np.array([(np.linalg.norm(out - q, axis=1) < 0.075 * width).sum() for q in out])
    return out[near > 0.45 * np.median(near)]


def _limb(rng, start, way, length, step, bend, lift, home=0.0, goal=None, stop=0.0):
    pts, p, d = [], np.array(start, float), _unit(np.array(way, float))
    drift = rng.normal(0, 1, 3)
    for _ in range(int(length / step)):
        drift = 0.85 * drift + 0.5 * rng.normal(0, 1, 3)
        d = _unit(d + bend * drift * np.array((1, 1, 0.4)) + np.array((-home * p[0], -home * p[1], lift)))
        if goal is not None:                               # reach for the light of its own part of the crown
            if np.linalg.norm(goal - p) < stop:
                break
            d = _unit(d + 0.13 * _unit(goal - p))
        p = p + d * step
        pts.append(p.copy())
    return pts


def _colonise(rng, nodes, parent, light, step, reach, kill, up, limit=26000):
    nodes, parent = [np.array(p) for p in nodes], list(parent)
    P = np.array(nodes)
    d = np.linalg.norm(light[:, None] - P[None], axis=2) if len(P) < 4000 else None
    near, dist = d.argmin(1), d.min(1)
    heading = np.array([P[i] - P[parent[i]] if parent[i] >= 0 else (0, 0, 1) for i in range(len(P))], float)
    heading = _unit(heading)
    alive = np.ones(len(light), bool)
    for _ in range(170):
        use = alive & (dist < reach)
        if not use.any():
            if not alive.any() or reach > 12:
                break
            reach *= 1.4
            continue
        pull = np.zeros_like(P)
        np.add.at(pull, near[use], _unit(light[use] - P[near[use]]))
        tips = np.unique(near[use])
        way = _unit(_unit(pull[tips]) + 0.55 * heading[tips] + rng.normal(0, 0.16, (len(tips), 3)) + np.array((0, 0, up)))
        new = P[tips] + way * step
        # Skip buds that would land on an existing shoot: two pulls of equal strength otherwise stack nodes forever.
        gap = np.array([np.min(np.linalg.norm(P - q, axis=1)) for q in new]) if len(P) < 30000 else np.full(len(new), step)
        ok = gap > 0.45 * step
        lost = np.isin(near, tips[~ok]) & use
        alive[lost & (dist < 1.6 * step)] = False
        if not ok.any():
            alive[lost] = False
            continue
        new, tips, way = new[ok], tips[ok], way[ok]
        first = len(P)
        P, heading = np.vstack([P, new]), np.vstack([heading, way])
        parent += tips.tolist()
        idx = np.flatnonzero(alive)
        d = np.linalg.norm(light[idx][:, None] - new[None], axis=2)
        m, a = d.min(1), d.argmin(1)
        better = m < dist[idx]
        dist[idx[better]], near[idx[better]] = m[better], first + a[better]
        alive &= dist > kill
        if len(P) > limit:
            break
    return P, np.array(parent)


def _trim(P, parent, width):
    """Take back growing ends that stand alone, so no single arm pokes out of the crown."""
    near = np.concatenate([(((P[i:i + 1500, None] - P[None]) ** 2).sum(2) < (0.075 * width) ** 2).sum(1) for i in range(0, len(P), 1500)])
    # The outline as seen from the crown's middle, smoothed: whatever pokes well past its surroundings goes too.
    q = P - np.array((*P[len(P) // 3:, :2].mean(0), np.quantile(P[:, 2], 0.45)))
    far, way = np.linalg.norm(q, axis=1), _unit(q)
    k = np.arange(320) + 0.5
    dirs = np.column_stack([np.sin(np.arccos(1 - k / 160)) * np.cos(k * 2.39996), np.sin(np.arccos(1 - k / 160)) * np.sin(k * 2.39996), 1 - k / 160])
    look = way @ dirs.T
    reach = np.array([far[look[:, j] > math.cos(0.13)].max(initial=0) for j in range(320)])
    smooth = np.array([np.quantile(reach[dirs @ d > math.cos(0.65)], 0.45) for d in dirs])
    lonely, keep = (near < 0.42 * np.median(near)) | ((far > 1.10 * smooth[look.argmax(1)]) & (P[:, 2] > 0.25 * P[:, 2].max())), np.ones(len(P), bool)
    kids = np.bincount(parent[parent >= 0], minlength=len(P))
    for i in range(len(P) - 1, 0, -1):                     # children come later, so an arm is eaten from its end
        if kids[i] == 0 and lonely[i]:
            keep[i] = False
            kids[parent[i]] -= 1
    new = np.cumsum(keep) - 1
    return P[keep], np.where(parent[keep] >= 0, new[parent[keep]], -1)


def _cross(rng, P, parent, low, high, width, step):
    """Find the widest hole in the lower middle of the crown and let two thin branches grow part of the way through it."""
    c = rng.uniform((-0.24 * width, -0.24 * width, low + 0.10 * (high - low)), (0.24 * width, 0.24 * width, low + 0.60 * (high - low)), (500, 3))
    gap = np.array([np.linalg.norm(P - q, axis=1).min() for q in c])
    hole, size = c[gap.argmax()], gap.max()
    nodes, links, turn = [P], [parent], rng.uniform(0, 6.28)
    count = len(P)
    for i in range(2 if size > 2.2 * step else 0):
        side = np.array((math.cos(turn + 1.9 * i), math.sin(turn + 1.9 * i), rng.uniform(-0.5, 0.1)))
        d = np.linalg.norm(P - (hole + side * size * 1.15), axis=1)
        d[P[:, 2] < low] = 9e9
        at = int(d.argmin())
        goal = hole - side * size * 0.55 + rng.normal(0, 0.12 * size, 3) + np.array((0, 0, 0.30 * size))
        way = goal - P[at]
        path = _limb(rng, P[at], way, np.linalg.norm(way) * 1.15, step * 0.8, 0.10, 0.02, 0.0, goal, 0.6 * step)
        main = []
        for q in path:
            nodes.append(q[None]), links.append([at])
            at, count = count, count + 1
            main.append((at, q))
        for at, q in main[1::2]:                           # short side shoots carry the leaves
            for p in _limb(rng, q, _unit(way) + rng.normal(0, 0.8, 3), step * rng.uniform(1.2, 2.8), step * 0.7, 0.12, 0.06):
                nodes.append(p[None]), links.append([at])
                at, count = count, count + 1
    return np.vstack(nodes), np.concatenate(links).astype(int)


def _radii(parent, tip, girth):
    """Pipe model: a branch carries the sum of what it feeds. The exponent is solved so the trunk gets its real girth."""
    n = len(parent)
    kids = np.bincount(parent[parent >= 0], minlength=n)
    load = np.where(kids == 0, 1.0, 0.0)
    for i in range(n - 1, 0, -1):                          # children always come after their parent
        load[parent[i]] += load[i]
    power = math.log(max(load[0], 2)) / math.log(girth / tip)
    return tip * load ** (1 / power), kids, load


# --- wood mesh --------------------------------------------------------------------------------------------------------
def _spline(p, r, cuts):
    """Catmull-Rom through the points, so no limb shows straight pieces."""
    if cuts < 2 or len(p) < 3:
        return p, r
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = (np.arange(cuts) / cuts)[:, None]
    out = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
           for a, b, c, d in zip(q, q[1:], q[2:], q[3:])]
    x = np.linspace(0, len(p) - 1, (len(p) - 1) * cuts + 1)
    return np.vstack(out + [p[-1:]]), np.interp(x, np.arange(len(p)), r)


def _relief(kind, bark, thick, z):
    """Bark height in metres at points given in unrolled bark space (around, around, along)."""
    out = np.zeros(len(bark))
    for i, (b, r) in enumerate(zip(bark, thick)):
        if r < 0.045:
            continue
        old = min((r - 0.045) / 0.10, 1.0)
        v = Vector(b)
        if kind == "birch":
            foot = min(max((1.15 - z[i] + 1.3 * noise.noise(Vector((v.x * 9, v.y * 9, v.z * 2.5)))) / 0.60, 0.0), 1.0)
            f = min(abs(noise.noise(Vector((v.x * 24, v.y * 24, v.z * 3.2)))), abs(noise.noise(Vector((v.x * 17, v.y * 17, v.z * 9 + 4)))) + 0.06)
            out[i] = 0.004 * noise.noise(v * 5) + foot * (0.007 - 0.021 * max(0.0, 1 - f * 5.0) + 0.004 * noise.noise(v * 45))
            continue
        w = Vector((v.x + 0.02 * noise.noise(v * 9), v.y + 0.02 * noise.noise(v * 9 + Vector((5, 1, 2))), v.z))
        wide = 15 if kind != "oak" else 12
        # Furrows are the zero lines of stretched noise: long, forking and closing again, never closed scales.
        f = min(abs(noise.noise(Vector((w.x * wide, w.y * wide, w.z * 1.15)))), 0.8 * abs(noise.noise(Vector((w.x * wide * 1.5 + 9, w.y * wide * 1.5, w.z * 2.1)))) + 0.05)
        crack = max(0.0, 1 - f * 5.5) ** 1.3
        grown = min(max((r - 0.075) / 0.085, 0.0), 1.0)    # 1 on the trunk, 0 on secondary limbs
        if grown < 1:
            g_ = min(abs(noise.noise(Vector((w.x * wide * 2.3 + 3, w.y * wide * 2.3, w.z * 3.0)))), 0.9 * abs(noise.noise(Vector((w.x * wide * 3.4, w.y * wide * 3.4 + 8, w.z * 5.0)))) + 0.05)
            crack = grown * crack + (1 - grown) * 0.40 * max(0.0, 1 - g_ * 5.5)
        # Short cross cracks cut the ridges into plates of uneven length, so they never look pulled out like toffee.
        cut = grown * max(0.0, 1 - abs(noise.noise(Vector((w.x * 19, w.y * 19, w.z * 10.5 + 2.2 * noise.noise(v * 6))))) * 9.0)
        out[i] = old * (-0.020 * max(crack, 0.42 * cut) + 0.004 * (0.4 + 0.6 * grown) * noise.noise(Vector((w.x * 60, w.y * 60, w.z * 24))))
        out[i] += 0.10 * min(r, 0.3) * noise.noise(Vector((v.x * 3, v.y * 3, v.z * 0.8)))
    return out


def _wood(P, parent, R, kind, detail, seed, low):
    """Tubes along every limb. Moves P onto the smoothed limbs; heads run from parent to child, so joints stay shut."""
    n, main = len(P), {}
    order = np.argsort(R)
    for i in order:                                        # the thickest child continues the chain
        if parent[i] >= 0:
            main[parent[i]] = i
    heads = [0] + [i for i in range(1, n) if main[parent[i]] != i]
    V, F, bark, thick, scars, base = [], [], [], [], [], 0
    luck = np.random.default_rng(seed + 5000)              # its own numbers, so the crown of a seed never changes
    tree_ = kind != "hazel"
    twist = luck.choice((-1, 1)) * luck.uniform(0.10, 0.24)
    soft = 0.60 if kind == "birch" else 1.0
    count = int(luck.integers(4, 7)) if tree_ else 0
    where = np.cumsum(luck.uniform(0.45, 1.65, max(count, 1)))
    where = where / where[-1] * 2 * math.pi + luck.uniform(0, 6)
    roots = [(where[i], luck.uniform(0.20, 0.50), soft * luck.uniform(0.45, 1.65), luck.uniform(0.14, 0.50)) for i in range(count)]
    knots = [(luck.uniform(1.0, 1.6), luck.uniform(3.6, 5.2), 1.0), (luck.uniform(1.9, 2.7), luck.uniform(3.4, 5.4), 0.75)] if tree_ and kind != "birch" else []
    eyes = [(luck.uniform(1.15, 1.5) + 0.36 * i + luck.uniform(-0.12, 0.12), luck.uniform(0, 6.28), luck.uniform(0.65, 1.3)) for i in range(18)] if kind == "birch" else []
    for h in heads:
        chain, i = ([] if parent[h] < 0 else [parent[h]]), h
        while True:
            chain.append(i)
            if i not in main:
                break
            i = main[i]
        p, r = P[chain].copy(), R[chain].copy()
        if parent[h] >= 0:
            r[0] = min(1.35 * R[h], 0.92 * R[parent[h]])
            if len(r) > 2:
                r[1] = max(r[1], 0.5 * (r[0] + r[2]))
        for _ in range(2):
            if len(p) > 2:
                p[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
        P[chain] = p                                       # side branches and twigs must start on the smoothed limb
        r[-1] *= 0.55
        trunk = parent[h] < 0
        big = r.max()
        cuts = max(1, int((13 if trunk else 7 if big > 0.045 else 5 if big > 0.018 else 3 if big > 0.008 else 1) * (detail if big > 0.018 else 1)))
        p, r = _spline(p, r, cuts)
        if parent[h] >= 0 and len(p) > 2:
            wide_, own = R[parent[h]], R[h]
            run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]) - 0.8 * wide_
            r = np.minimum(r * (1 + 0.60 * np.exp(-np.maximum(run, 0) / (1.5 * own))), np.maximum(r, 0.95 * wide_))
        sides = int(np.clip(big * 850, 128, 192) * detail) if trunk else int(np.clip(big * 330, 4, 40))
        ang = 2 * math.pi * np.arange(sides) / sides
        way = _unit(np.gradient(p, axis=0))
        ref = np.cross(way[0], (1, 0, 0) if abs(way[0][0]) < 0.8 else (0, 1, 0))
        length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]) + (0 if trunk else (h * 0.731) % 40)
        rings, barks = [], []
        for k in range(len(p)):
            ref = _unit(ref - way[k] * ref.dot(way[k]))
            other = np.cross(way[k], ref)
            rr = np.full(sides, r[k])
            spin = 0.0
            if trunk and tree_:
                z = max(p[k][2] - low, -0.10)              # roots go on widening just under the soil
                spin = twist * z
                rr = rr * (1 + 0.045 * np.cos(2 * ang + seed) + 0.030 * np.cos(3 * ang + 2.2 * seed + z))
                for a0, w, strong, tall in roots:
                    d = (ang - a0 - 1.6 * spin + math.pi) % (2 * math.pi) - math.pi
                    ridge = np.exp(-(d / (w * (1 + 0.5 * min(max(z, 0), 1.5)))) ** 2)
                    rr = rr + r[k] * ridge * (strong * math.exp(-z / tall * 1.3) + 0.10 * soft * math.exp(-max(z, 0) / 1.3))
                rr = rr * (1 + 0.10 * soft * math.exp(-max(z, 0) / 0.5))
            circle = np.cos(ang)[:, None] * ref + np.sin(ang)[:, None] * other
            rings.append(p[k] + rr[:, None] * circle)
            keep = max(r[k], 0.35 * big)
            barks.append(np.column_stack([np.cos(ang - spin) * keep, np.sin(ang - spin) * keep, np.full(sides, length[k])]) + (h * 0.37) % 9)
        v, b, t = np.vstack(rings), np.vstack(barks), np.repeat(r, sides)
        if big > 0.045:
            centre = np.repeat(p, sides, axis=0)
            v = v + _unit(v - centre) * _relief(kind, b, t, v[:, 2])[:, None]
        mark = np.zeros(len(v))
        if trunk and tree_:
            turnv, out_ = np.tile(ang, len(p)), _unit(v - np.repeat(p, sides, axis=0))
            for zk, ak, strong in knots:                   # healed branch: swollen collar round a sunken, dark face
                d = np.hypot((v[:, 2] - zk) * 0.80, t * ((turnv - ak + math.pi) % (2 * math.pi) - math.pi))
                e = d / (0.058 * strong * (1 + 0.16 * np.sin(3 * np.arctan2(v[:, 2] - zk, turnv - ak))))
                v = v + out_ * (strong * (0.030 * np.exp(-((e - 1.25) / 0.50) ** 2) - 0.030 * np.exp(-(e / 0.75) ** 2)))[:, None]
                mark = np.maximum(mark, np.clip(1.25 - 1.1 * e, 0, 1) + 0.35 * np.exp(-((e - 1.0) / 0.12) ** 2))
            for zk, ak, strong in eyes:                    # birch: black eye with drooping brows where a branch died
                du, dz = t * ((turnv - ak + math.pi) % (2 * math.pi) - math.pi) / strong, (v[:, 2] - zk) / strong
                eye = np.exp(-(du / 0.022) ** 2 - (dz / 0.020) ** 2)
                brow = np.exp(-((dz - 0.018 + 0.62 * np.abs(du)) / 0.0085) ** 2) * np.clip(1.15 - np.abs(du) / 0.075, 0, 1)
                v = v + out_ * (0.009 * np.exp(-((np.hypot(du, dz) - 0.034) / 0.016) ** 2) - 0.008 * eye)[:, None]
                mark = np.maximum(mark, np.maximum(eye * 1.4, brow * 1.3))
        scars.append(np.clip(mark, 0, 1))
        m = len(p)
        a = base + (np.arange(m - 1)[:, None] * sides + np.arange(sides)).ravel()
        c = base + (np.arange(m - 1)[:, None] * sides + (np.arange(sides) + 1) % sides).ravel()
        F.append(np.column_stack([a, c, c + sides, a + sides]))
        V.append(v), bark.append(b), thick.append(t)
        base += len(v)

    def tube(p, r, sides, shown, key):
        """A loose limb: surface root or dead twig. `shown` is its bark age, kept above the size where leaves grow."""
        nonlocal base
        ang = 2 * math.pi * np.arange(sides) / sides
        way, ref, rings = _unit(np.gradient(p, axis=0)), np.array((0.0, 0.0, 1.0)), []
        for k in range(len(p)):
            ref = _unit(ref - way[k] * ref.dot(way[k]))
            rings.append(p[k] + r[k] * (np.cos(ang)[:, None] * ref + np.sin(ang)[:, None] * np.cross(way[k], ref)))
        v = np.vstack(rings)
        run = np.repeat(np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]), sides)
        a = np.tile(ang, len(p))
        b = np.column_stack([np.cos(a) * r.max(), np.sin(a) * r.max(), run]) + key
        t = np.full(len(v), shown)
        if r.max() > 0.02:
            v = v + _unit(v - np.repeat(p, sides, axis=0)) * (0.5 * _relief("linden", b, np.repeat(r, sides) + 0.06, v[:, 2]) * np.repeat(np.clip(r / 0.05, 0, 1), sides))[:, None]
        m = np.arange(len(p) - 1)[:, None] * sides
        x, y = base + (m + np.arange(sides)).ravel(), base + (m + (np.arange(sides) + 1) % sides).ravel()
        F.append(np.column_stack([x, y, y + sides, x + sides]))
        V.append(v), bark.append(b), thick.append(t), scars.append(np.zeros(len(v)))
        base += len(v)

    for i, (a0, w, strong, _) in enumerate(roots):         # the strongest roots run on through the soil surface
        if strong < 0.55 * soft:
            continue
        far, m, a, q, line = R[0] * (2.6 + 3.4 * strong / soft), 34, a0, P[0] * (1, 1, 0), []
        bend = luck.normal(0, 0.030)
        q = q + np.array((math.cos(a), math.sin(a), 0)) * R[0] * 0.75
        for k in range(m):
            u = k / (m - 1)
            a += bend + luck.normal(0, 0.050)
            q = q + np.array((math.cos(a), math.sin(a), 0)) * far / m
            line.append(q + (0, 0, R[0] * (0.16 * strong * math.exp(-u * 6) - 0.02 - 0.40 * u + 0.10 * (1 - u) * math.sin(8 * u + i * 2.1))))
        size = R[0] * (0.36 * strong ** 0.5 * (1 - np.linspace(0, 1, m)) ** 0.8 + 0.05)
        tube(*_spline(np.array(line), size, 3), 22, 0.12, i * 1.7)
    if tree_:                                              # dead inner twigs, bare and brittle
        reach = np.hypot(P[:, 0], P[:, 1])
        pool = np.flatnonzero((R > 0.010) & (R < 0.05) & (reach < 0.62 * np.quantile(reach, 0.95)) & (P[:, 2] < np.quantile(P[:, 2], 0.5)) & (P[:, 2] > 0.16 * P[:, 2].max()))
        for i in luck.choice(pool, min(len(pool), 26), replace=False) if len(pool) else ():
            way = _unit(np.append(luck.normal(0, 1, 2), luck.normal(-0.10, 0.4)))
            long_ = luck.uniform(0.25, 0.70)

            def bare(q, way, long_, r0, depth):
                pts = [q]
                for _ in range(6):
                    way = _unit(way + luck.normal(0, 0.16, 3))
                    pts.append(pts[-1] + way * long_ / 6)
                tube(np.array(pts), np.linspace(r0, 0.35 * r0, 7), 5, 0.024, i * 0.37)
                for k in luck.choice((2, 3, 4, 5), 3 if depth else 0, replace=False):
                    bare(pts[k], _unit(way + luck.normal(0, 0.75, 3)), long_ * luck.uniform(0.35, 0.6), 0.55 * r0, depth - 1)
            bare(P[i], way, long_, 0.0048, 1)
    if kind == "birch":                                    # paper-thin bark that has let go along one edge and curls away
        z_, shell = V[0][:, 2], V[0]
        for i in range(34):
            k = luck.choice(np.flatnonzero((z_ > 0.85) & (z_ < 4.5)))
            axis = np.array([np.interp(z_[k], P[:trunk_n(P, parent), 2], P[:trunk_n(P, parent), j]) for j in (0, 1)])
            radius, a0 = np.hypot(*(shell[k][:2] - axis)), math.atan2(shell[k][1] - axis[1], shell[k][0] - axis[0])
            wide, tall, curl, side = luck.uniform(0.020, 0.075), luck.uniform(0.006, 0.022), luck.uniform(0.35, 1.0), luck.choice((-1, 1))
            pts, m = [], 9
            for j in range(m):
                u = j / (m - 1)
                for e in (-1, 0, 1):
                    a = a0 + side * u * wide * (1 - 0.35 * curl * u) / radius
                    rad = radius + 0.0012 + curl * 0.45 * wide * u ** 2.2
                    pts.append((axis[0] + rad * math.cos(a), axis[1] + rad * math.sin(a), z_[k] + e * tall * (1 - 0.55 * u * luck.uniform(0.6, 1.4)) + 0.10 * tall * math.sin(9 * u + i)))
            f = np.array([(j * 3 + e, (j + 1) * 3 + e, (j + 1) * 3 + e + 1, j * 3 + e + 1) for j in range(m - 1) for e in (0, 1)])
            F.append(f + base), V.append(np.array(pts)), bark.append(np.tile(bark[0][k], (3 * m, 1)) + np.array(pts) - shell[k])
            thick.append(np.full(3 * m, 0.0905)), scars.append(np.full(3 * m, -1.0))
            base += 3 * m
    return np.vstack(V), np.vstack(F), np.vstack(bark), np.concatenate(thick), np.concatenate(scars)


def trunk_n(P, parent):
    """How many of the first nodes are the trunk: a run where each hangs on the one before."""
    n = 1
    while n < len(P) and parent[n] == n - 1:
        n += 1
    return n


# --- leaves -----------------------------------------------------------------------------------------------------------
def _leaf(rng, kind, length):
    """One curved leaf in its own frame: x from stalk to tip, y across, z up. Returns points, faces, uv."""
    nt, ns = (25, 7) if kind == "oak" else (46, 7)
    t, s = np.linspace(0, 1, nt), np.linspace(-1, 1, ns)
    if kind == "linden":
        # Heart shape with full shoulders and a short drawn-out tip.
        half = np.interp(t, (0, .05, .13, .25, .40, .55, .70, .82, .91, 1), (.17, .34, .455, .50, .475, .40, .29, .165, .062, .003))
        notch = 0.17
    elif kind == "birch":
        half, notch = 0.40 * np.sin(np.pi * t ** 0.55) ** 0.95 * (1 - 0.15 * t), 0.03
    elif kind == "oak":
        half = 0.30 * np.sin(np.pi * t ** 1.25) ** 0.7 * (1 + 0.36 * np.cos(2 * np.pi * t * 4.0 + np.pi)) + 0.012
        notch = 0.0
    else:
        half, notch = 0.44 * np.sin(np.pi * t ** 0.75) ** 0.6, 0.08
    if kind != "oak":
        saw = np.array((-0.9, 0.1, 1.0))[np.arange(nt) % 3]    # saw teeth: slow rise, sharp notch, tips toward the leaf tip
        half = half + 0.0135 * saw * np.minimum(half / 0.12, 1) * rng.uniform(0.7, 1.3, nt)
    half[-1] = 0.004
    T, S = np.meshgrid(t, s, indexing="ij")
    x = T - notch * np.abs(S) ** 1.4 * (1 - T) ** 5
    y = S * half[:, None]
    fold, curl, cup = rng.uniform(0.10, 0.34), rng.uniform(0.08, 0.46), rng.uniform(-0.55, 0.75)
    z = fold * np.abs(y) + cup * y ** 2 - curl * T ** 2 * 0.6 + rng.uniform(0.02, 0.05) * np.sin(T * 11 + rng.uniform(0, 6)) * np.abs(S) + rng.normal(0, 0.10) * y
    pts = np.stack([x, y, z], -1).reshape(-1, 3) * length
    f = [(i * ns + j, (i + 1) * ns + j, (i + 1) * ns + j + 1, i * ns + j + 1) for i in range(nt - 1) for j in range(ns - 1)]
    return pts, np.array(f), np.column_stack([T.ravel(), 0.5 + 0.5 * S.ravel()])


def _basis(x, z):
    x = _unit(np.asarray(x, float))
    y = _unit(np.cross(z, x))
    return np.column_stack([x, y, np.cross(x, y)])


def _twig(rng, kind, sp, index):
    """A leafy shoot along +x. Leaves alternate left and right and turn their faces up to the light."""
    V, F, UV, tone, mats, base = [], [], [], [], [], 0
    n, long_ = sp["count"], sp["twig"] * rng.uniform(0.8, 1.15)
    m = 9
    u = np.linspace(0, 1, m)
    a, b = rng.normal(0, 0.10, 2)
    droop = sp["droop"] * 0.5 + 0.10
    spots = [0.12 + 0.88 * (i + rng.uniform(0.0, 0.5)) / n if i < n - 1 else 1.0 for i in range(n)]
    u = np.array([0.0, 0.05] + spots)
    zig = np.array([0.0, 0.0] + [(1 if i % 2 else -1) * rng.uniform(0.5, 1.3) for i in range(n)]) * 0.36 / n * 0.42
    zag = np.array([0.0, 0.0] + [rng.normal(0, 0.5) for _ in range(n)]) * 0.30 / n * 0.42
    line = np.column_stack([u * long_, long_ * (a * u ** 2 + 0.02 * np.sin(9 * u) + zig), long_ * (b * u ** 2 - droop * u ** 2.2 + zag)])

    def add(p, f, uv, value, mat):
        nonlocal base
        V.append(p), F.append(np.asarray(f) + base), UV.append(uv), mats.append(np.full(len(f), mat))
        tone.append(np.tile(value, (len(p), 1)))
        base += len(p)

    def stick(pts, r0, r1, sides=4):
        way, rings = _unit(np.gradient(pts, axis=0)), []
        for k, q in enumerate(pts):
            e = _unit(np.cross(way[k], (0.1, 0.2, 1)))
            g = np.cross(way[k], e)
            r = r0 + (r1 - r0) * k / (len(pts) - 1)
            rings += [q + r * (math.cos(t) * e + math.sin(t) * g) for t in np.arange(sides) * 2 * math.pi / sides]
        f = [(k * sides + i, k * sides + (i + 1) % sides, (k + 1) * sides + (i + 1) % sides, (k + 1) * sides + i)
             for k in range(len(pts) - 1) for i in range(sides)]
        return np.array(rings), f
    p, f = stick(line, 0.0036, 0.0017, 6)
    add(p, f, np.zeros((len(p), 2)), (0.5, 0, 0, 1), 1)
    for i in range(n):
        s = spots[i]
        at = np.array([np.interp(s, u, line[:, k]) for k in range(3)])
        side = (1 if i % 2 else -1)
        spread = 0.0 if i == n - 1 else side * rng.uniform(0.75, 1.25)
        way = np.array([math.cos(spread), math.sin(spread), rng.normal(0.12, 0.22) - sp["droop"] * 0.6])
        length = sp["leaf"] * rng.uniform(0.62, 1.18) * (0.78 + 0.30 * math.sin(math.pi * s))
        stalk = length * rng.uniform(0.40, 0.65)
        end = at + _unit(way) * stalk
        blade = _unit(way * (1, 1, 0.5) + (0, 0, -rng.uniform(0.05, 0.45) - sp["droop"] * 0.5))
        pts = np.array([at, 0.5 * (at + end) + (0, 0, 0.12 * stalk), end, end + 0.10 * length * blade])     # runs on into the midrib
        p, f = stick(pts, 0.0019, 0.0011, 4)
        sick = rng.random()
        value = (rng.random(), 1.0 if sick > 0.996 else rng.uniform(0.25, 0.65) if sick > 0.957 else 0.0, 0.55 * rng.random() + 0.45 * s ** 2, 1)    # fresh, bright leaves at the tip
        add(p, f, np.ones((len(p), 2)), value, 1)
        up = _unit(np.array([rng.normal(0, 0.30), rng.normal(0, 0.30) + 0.18 * side, 1.0]))
        p, f, uv = _leaf(rng, kind, length)
        add(end + p @ _basis(blade, up).T, f, uv, value, 0)
    mesh = bpy.data.meshes.new(f"{kind} twig {index}")
    P, Fa = np.vstack(V), np.vstack(F)
    mesh.from_pydata(P.tolist(), [], Fa.tolist())
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.vstack(UV)[Fa.ravel()].ravel().astype(np.float32))
    att = mesh.attributes.new("tone", "FLOAT_COLOR", "POINT")
    att.data.foreach_set("color", np.vstack(tone).ravel().astype(np.float32))
    mesh.polygons.foreach_set("material_index", np.concatenate(mats))
    mesh.polygons.foreach_set("use_smooth", [True] * len(Fa))
    return mesh


# --- shaders ----------------------------------------------------------------------------------------------------------
class _N:
    def __init__(self, tree):
        self.tree, self.new = tree, tree.nodes.new

    def put(self, s, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.tree.links.new(v, s)
        else:
            s.default_value = v if not isinstance(v, tuple) or len(v) != 3 or s.type != "RGBA" else (*v, 1)

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        n = self.new("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        for s, v in zip(n.inputs, (a, b, c)):
            self.put(s, v)
        return n.outputs[0]

    def ramp(self, v, a, b, lo=0.0, hi=1.0):
        n = self.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        for s, x in zip(list(n.inputs)[:5], (v, a, b, lo, hi)):
            self.put(s, x)
        return n.outputs[0]

    def mix(self, f, a, b, blend="MIX"):
        n = self.new("ShaderNodeMix")
        n.data_type, n.blend_type = "RGBA", blend
        for i, v in ((0, f), (6, a), (7, b)):
            self.put(n.inputs[i], v)
        return n.outputs[2]

    def noise(self, vec, scale, detail=4, rough=0.55):
        n = self.new("ShaderNodeTexNoise")
        self.put(n.inputs["Vector"], vec)
        for k, v in (("Scale", scale), ("Detail", detail), ("Roughness", rough)):
            n.inputs[k].default_value = v
        return n.outputs["Factor"]

    def scale(self, vec, by):
        n = self.new("ShaderNodeVectorMath")
        n.operation = "MULTIPLY"
        self.put(n.inputs[0], vec)
        n.inputs[1].default_value = by
        return n.outputs[0]

    def bump(self, h, dist, normal=None, strength=1.0):
        n = self.new("ShaderNodeBump")
        n.inputs["Distance"].default_value, n.inputs["Strength"].default_value = dist, strength
        self.put(n.inputs["Height"], h)
        if normal:
            self.put(n.inputs["Normal"], normal)
        return n.outputs[0]

    def attr(self, name):
        n = self.new("ShaderNodeAttribute")
        n.attribute_name = name
        return n

    def split(self, v, kind="XYZ"):
        n = self.new("ShaderNodeSeparateXYZ" if kind == "XYZ" else "ShaderNodeSeparateColor")
        self.put(n.inputs[0], v)
        return n.outputs


AUTUMN = {"linden": ((0.42, 0.26, 0.02), (0.60, 0.42, 0.03)), "birch": ((0.52, 0.32, 0.02), (0.70, 0.48, 0.03)),
          "oak": ((0.26, 0.12, 0.03), (0.42, 0.18, 0.03)), "hazel": ((0.40, 0.25, 0.03), (0.55, 0.38, 0.03))}


def _leaf_material(kind, sp, season):
    m = bpy.data.materials.new(f"{kind} leaf {season}")
    m[KEY] = True
    g = _N(m.node_tree)
    m.node_tree.nodes.clear()
    uv = g.split(g.new("ShaderNodeUVMap").outputs[0])
    tone = g.split(g.attr("tone").outputs["Color"], "RGB")
    shoot = g.new("ShaderNodeObjectInfo").outputs["Random"]
    deep = g.attr("inner")                                                          # 0 at the outside of the crown, 1 inside
    deep.attribute_type = "INSTANCER"
    deep = deep.outputs["Fac"]
    across = g.math("ABSOLUTE", g.math("SUBTRACT", uv[1], 0.5))
    # Side veins leave the midrib at an angle and arc toward the tip; a fine net fills the fields between them.
    rib = g.math("SUBTRACT", uv[0], g.math("ADD", g.math("MULTIPLY", across, 0.46), g.math("MULTIPLY", g.math("POWER", across, 2.0), 0.50)))
    wave = g.math("ABSOLUTE", g.math("SUBTRACT", g.math("FRACT", g.math("MULTIPLY", rib, 8.0)), 0.5))
    side = g.ramp(wave, g.ramp(across, 0.0, 0.5, 0.085, 0.030), 0.0)
    mid = g.ramp(across, g.ramp(uv[0], 0.0, 1.0, 0.034, 0.010), 0.0)
    net = g.new("ShaderNodeTexVoronoi")
    net.feature = "DISTANCE_TO_EDGE"
    g.put(net.inputs["Vector"], g.new("ShaderNodeUVMap").outputs[0])
    net.inputs["Scale"].default_value = 26
    fine = g.ramp(net.outputs["Distance"], 0.10, 0.0)
    vein = g.math("MAXIMUM", g.math("MAXIMUM", mid, g.math("MULTIPLY", side, 0.7)), g.math("MULTIPLY", fine, 0.22))
    top, under, glow = sp["top"], sp["under"], sp["glow"]
    if season == "autumn":
        top, glow = AUTUMN[kind]
        under = tuple(0.5 * a + 0.12 for a in top)
    elif season == "spring":
        top, glow = tuple(1.35 * c for c in top), tuple(1.15 * c for c in glow)
    hsv = g.new("ShaderNodeHueSaturation")
    g.put(hsv.inputs["Hue"], g.math("MULTIPLY_ADD", tone[0], 0.030, g.math("MULTIPLY_ADD", shoot, 0.022, 0.474)))
    hsv.inputs["Saturation"].default_value = 0.97
    g.put(hsv.inputs["Value"], g.math("MULTIPLY", g.math("MULTIPLY_ADD", tone[2], 0.62, g.math("MULTIPLY_ADD", shoot, 0.32, 0.60)), g.math("MULTIPLY_ADD", deep, -0.28, 1.0)))
    g.put(hsv.inputs["Color"], g.mix(g.math("MULTIPLY", vein, 0.55), top, tuple(2.0 * c for c in top)))
    old = g.mix(g.ramp(g.math("ADD", across, g.math("MULTIPLY", tone[1], 0.35)), 0.30, 0.62), (0.34, 0.27, 0.03), (0.16, 0.075, 0.025))
    upper = g.mix(tone[1], hsv.outputs[0], old)
    spots = g.noise(g.new("ShaderNodeNewGeometry").outputs["Position"], 70, 2)
    upper = g.mix(g.math("MULTIPLY", g.ramp(spots, 0.70, 0.76), 0.6), upper, (0.09, 0.05, 0.02))
    back = g.new("ShaderNodeNewGeometry").outputs["Backfacing"]
    color = g.mix(back, upper, g.mix(tone[1], g.mix(g.math("MULTIPLY", vein, 0.4), under, tuple(1.35 * c for c in under)), old))
    body = g.new("ShaderNodeBsdfPrincipled")
    g.put(body.inputs["Base Color"], color)
    g.put(body.inputs["Roughness"], g.math("ADD", g.math("MULTIPLY_ADD", back, 0.35, 0.27), g.math("MULTIPLY_ADD", tone[0], 0.08, g.math("MULTIPLY", tone[1], 0.25))))
    body.inputs["Specular IOR Level"].default_value = 0.45
    g.put(body.inputs["Normal"], g.bump(g.math("MULTIPLY", vein, -1.0), 0.0024, strength=1.0))
    through = g.new("ShaderNodeBsdfTranslucent")
    lit = g.mix(tone[1], g.mix(g.math("MULTIPLY", vein, 0.70), tuple(1.25 * c for c in glow), tuple(0.40 * c for c in glow)), (0.42, 0.28, 0.04))
    vary = g.new("ShaderNodeHueSaturation")
    g.put(vary.inputs["Color"], lit)
    g.put(vary.inputs["Value"], g.math("MULTIPLY_ADD", tone[2], 0.4, 0.75))
    g.put(vary.inputs["Hue"], g.math("MULTIPLY_ADD", tone[0], 0.03, 0.485))
    g.put(through.inputs[0], vary.outputs[0])
    mix = g.new("ShaderNodeMixShader")
    g.put(mix.inputs[0], g.math("MULTIPLY_ADD", vein, -0.16, 0.35))               # veins let less light through
    g.put(mix.inputs[1], body.outputs[0])
    g.put(mix.inputs[2], through.outputs[0])
    g.put(g.new("ShaderNodeOutputMaterial").inputs[0], mix.outputs[0])
    return m


def _bark_material(kind, sp):
    m = bpy.data.materials.new(f"{kind} bark")
    m[KEY] = True
    g = _N(m.node_tree)
    body = m.node_tree.nodes["Principled BSDF"]
    skin, thick = g.attr("bark").outputs["Vector"], g.attr("thick").outputs["Fac"]
    place = g.split(g.new("ShaderNodeTexCoord").outputs["Object"])
    age = g.ramp(thick, 0.02, 0.12)
    wet = g.noise(g.new("ShaderNodeTexCoord").outputs["Object"], 1.6, 5)
    young = (0.10, 0.075, 0.055)
    mark = g.attr("scar").outputs["Fac"]
    hollow = g.new("ShaderNodeAmbientOcclusion")
    hollow.samples = 4
    hollow.inputs["Distance"].default_value = 0.045
    cavity = g.ramp(hollow.outputs["AO"], 0.88, 0.35)
    if kind == "birch":
        lines = g.noise(g.scale(skin, (7, 7, 95)), 1.0, 3)
        dash = g.math("MULTIPLY", g.ramp(lines, 0.60, 0.68), g.ramp(g.noise(g.scale(skin, (5, 5, 9)), 1.0, 2), 0.42, 0.56))
        scar = g.ramp(g.noise(g.scale(skin, (9, 9, 6)), 1.0, 5, 0.65), 0.63, 0.70)
        edge = g.math("ADD", place[2], g.math("ADD", g.math("MULTIPLY", g.math("SUBTRACT", g.noise(g.scale(skin, (8, 8, 1.6)), 1.0, 3), 0.5), 2.2),
                                              g.math("MULTIPLY", g.math("SUBTRACT", g.noise(g.scale(skin, (34, 34, 7)), 1.0, 4, 0.6), 0.5), 2.6)))
        foot = g.ramp(edge, 1.12, 0.90)
        lines2 = g.noise(g.scale(skin, (40, 40, 6)), 1.0, 4, 0.6)
        crack = g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", lines2, 0.5)), 0.05, 0.0)
        coal = g.mix(g.math("MAXIMUM", crack, cavity), g.mix(g.noise(g.scale(skin, (110, 110, 30)), 1.0, 5, 0.65), (0.040, 0.036, 0.033), (0.165, 0.150, 0.135)), (0.010, 0.009, 0.008))
        eye = g.ramp(mark, 0.30, 0.62)
        dark = g.math("MAXIMUM", g.math("MAXIMUM", dash, g.math("MULTIPLY", scar, 0.6)), eye)
        tint = g.mix(g.ramp(g.noise(g.scale(skin, (6, 6, 14)), 1.0, 5), 0.35, 0.7), sp["bark"], (0.52, 0.42, 0.33))
        color = g.mix(dark, tint, (0.030, 0.026, 0.023))
        color = g.mix(g.ramp(thick, 0.012, 0.050), young, color)
        color = g.mix(foot, color, coal)
        peel = g.math("LESS_THAN", mark, -0.5)
        inside = g.new("ShaderNodeNewGeometry").outputs["Backfacing"]
        color = g.mix(peel, color, g.mix(inside, (0.66, 0.60, 0.52), (0.50, 0.30, 0.18)))
        relief = g.math("SUBTRACT", g.noise(g.scale(skin, (5, 5, 60)), 1.0, 4), g.math("ADD", g.math("MULTIPLY", dark, 1.3), g.math("MULTIPLY", g.math("MULTIPLY", crack, foot), 1.5)))
        normal = g.bump(relief, 0.004)
        rough = g.math("MULTIPLY_ADD", foot, 0.38, 0.55)
    else:
        lines = g.noise(g.scale(skin, (34, 34, 3.4)), 1.0, 3, 0.55)
        groove = g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", lines, 0.5)), 0.045, 0.0)
        cross = g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", g.noise(g.scale(skin, (26, 26, 24)), 1.0, 3, 0.6), 0.5)), 0.018, 0.0)
        cut = g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", g.noise(g.scale(skin, (38, 38, 21)), 1.0, 4, 0.6), 0.5)), 0.022, 0.0)
        groove = g.math("MAXIMUM", groove, g.math("MULTIPLY", g.math("MAXIMUM", cross, cut), 0.42))
        tight = g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", g.noise(g.scale(skin, (80, 80, 9)), 1.0, 3, 0.55), 0.5)), 0.040, 0.0)
        grown = g.ramp(thick, 0.075, 0.160)
        groove = g.math("ADD", g.math("MULTIPLY", groove, grown), g.math("MULTIPLY", g.math("MULTIPLY", tight, 0.40), g.math("SUBTRACT", 1.0, grown)))
        # Flakes: thin scales lying across the grain, with lifted lower edges. Strongest on the old lower trunk.
        flake = g.new("ShaderNodeTexVoronoi")
        g.put(flake.inputs["Vector"], g.scale(skin, (95, 95, 62)))
        flake.inputs["Randomness"].default_value = 1.0
        scale_ = g.math("MULTIPLY", g.split(flake.outputs["Color"], "RGB")[0], g.ramp(flake.outputs["Distance"], 0.75, 0.35))
        low_ = g.math("MULTIPLY", grown, g.ramp(place[2], 4.5, 1.2, 0.35, 1.0))
        grain = g.noise(g.scale(skin, (130, 130, 30)), 1.0, 6, 0.65)
        pointy = g.new("ShaderNodeNewGeometry").outputs["Pointiness"]
        deep = g.math("MAXIMUM", g.math("MAXIMUM", g.math("MULTIPLY", groove, 0.65), g.ramp(pointy, 0.495, 0.43)), g.math("MAXIMUM", cavity, g.math("MULTIPLY", g.ramp(mark, 0.35, 0.85), 0.85)))
        tint = g.mix(g.ramp(grain, 0.3, 0.72), tuple(0.70 * c for c in sp["bark"]), tuple(1.45 * c for c in sp["bark"]))
        tint = g.mix(g.math("MULTIPLY", g.ramp(pointy, 0.505, 0.56), 0.65), tint, (0.330, 0.305, 0.270))          # weathered outer ridges
        color = g.mix(g.math("MULTIPLY", deep, 0.90), tint, (0.022, 0.017, 0.013))
        color = g.mix(g.math("MULTIPLY", g.math("MULTIPLY", g.ramp(scale_, 0.55, 0.95), low_), 0.35), color, (0.30, 0.265, 0.225))
        color = g.mix(age, young, color)
        relief = g.math("SUBTRACT", g.math("MULTIPLY", grain, 0.5), groove)
        fine = g.bump(g.math("MULTIPLY", scale_, low_), 0.0035, strength=0.9)
        normal = g.bump(relief, 0.006, fine, strength=1.0)
        rough = g.math("MULTIPLY_ADD", deep, 0.20, 0.75)
    crust = g.math("MULTIPLY", g.ramp(g.noise(skin, 13, 7, 0.72), 0.585, 0.625), g.ramp(g.noise(skin, 2.6, 3), 0.44, 0.54))      # few, sharp-edged patches
    lichen = g.math("MULTIPLY", crust, g.math("SUBTRACT", 1.0, g.math("MULTIPLY", cavity, 0.8)))
    color = g.mix(g.math("MULTIPLY", g.math("MULTIPLY", lichen, age), 0.45 if kind == "birch" else 0.80), color, g.mix(g.noise(skin, 90, 3), (0.27, 0.32, 0.23), (0.46, 0.50, 0.40)))
    side = g.split(g.new("ShaderNodeNewGeometry").outputs["Normal"])[1]            # +Y is the damp, shaded side
    damp = g.math("MULTIPLY", g.ramp(place[2], 1.7, 0.0), g.math("MULTIPLY_ADD", side, 0.26, 0.74))
    moss = g.ramp(g.math("ADD", damp, g.math("MULTIPLY", g.math("SUBTRACT", wet, 0.5), 1.5)), 0.44, 0.66)
    color = g.mix(g.math("MULTIPLY", moss, 0.88), color, g.mix(g.noise(skin, 60, 4, 0.7), (0.030, 0.048, 0.010), (0.105, 0.150, 0.030)))
    color = g.mix(g.math("MULTIPLY", g.ramp(place[2], 0.35, 0.0), 0.5), color, (0.045, 0.035, 0.026))
    g.put(body.inputs["Base Color"], color)
    g.put(body.inputs["Roughness"], g.math("MAXIMUM", rough, g.math("MULTIPLY", moss, 0.95)))
    body.inputs["Specular IOR Level"].default_value = 0.3
    g.put(body.inputs["Normal"], normal)
    return m


def _once(store, name, build):
    old = store.get(name)
    return old if old and old.get(KEY) else build()


def _parts(kind, season):
    """Twig meshes shared by every tree of one species. The collection stays out of the scene."""
    name = f"{kind} twigs {season}"
    col = bpy.data.collections.get(name)
    if col and col.get(KEY):
        return col
    sp = SPECIES[kind]
    col = bpy.data.collections.new(name)
    col[KEY] = True
    mats = (_once(bpy.data.materials, f"{kind} leaf {season}", lambda: _leaf_material(kind, sp, season)), _twig_material())
    rng = np.random.default_rng(77)
    for i in range(12):
        mesh = _twig(rng, kind, sp, i)
        for m in mats:
            mesh.materials.append(m)
        col.objects.link(bpy.data.objects.new(mesh.name, mesh))
    return col


def _twig_material():
    old = bpy.data.materials.get("Tree twig")
    if old and old.get(KEY):
        return old
    m = bpy.data.materials.new("Tree twig")
    m[KEY] = True
    b = m.node_tree.nodes["Principled BSDF"]
    g = _N(m.node_tree)                                    # brown shoot, green leaf stalks
    g.put(b.inputs["Base Color"], g.mix(g.split(g.new("ShaderNodeUVMap").outputs[0])[0], (0.090, 0.066, 0.040), (0.120, 0.150, 0.045)))
    b.inputs["Roughness"].default_value = 0.6
    return m


def _nodes(col):
    name = "Leaves of " + col.name
    ng = bpy.data.node_groups.get(name)
    if ng and ng.get(KEY):
        return ng
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng[KEY] = True
    for way in ("INPUT", "OUTPUT"):
        ng.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = ng.nodes.new, ng.links.new

    def attr(name_, kind):
        n = new("GeometryNodeInputNamedAttribute")
        n.data_type, n.inputs["Name"].default_value = kind, name_
        return next(s for s in n.outputs if s.name == "Attribute" and s.enabled)
    part = new("GeometryNodeSeparateGeometry")
    link(new("NodeGroupInput").outputs[0], part.inputs[0])
    link(attr("shoot", "BOOLEAN"), part.inputs["Selection"])
    info = new("GeometryNodeCollectionInfo")
    info.inputs[0].default_value = col
    info.inputs["Separate Children"].default_value = info.inputs["Reset Children"].default_value = True
    put = new("GeometryNodeInstanceOnPoints")
    link(part.outputs["Selection"], put.inputs["Points"])
    link(info.outputs[0], put.inputs["Instance"])
    put.inputs["Pick Instance"].default_value = True
    link(attr("which", "INT"), put.inputs["Instance Index"])
    turn = new("FunctionNodeEulerToRotation")
    link(attr("turn", "FLOAT_VECTOR"), turn.inputs[0])
    link(turn.outputs[0], put.inputs["Rotation"])
    link(attr("size", "FLOAT"), put.inputs["Scale"])
    join = new("GeometryNodeJoinGeometry")
    link(put.outputs[0], join.inputs[0])
    link(part.outputs["Inverted"], join.inputs[0])
    link(join.outputs[0], new("NodeGroupOutput").inputs[0])
    return ng


# --- assembly ---------------------------------------------------------------------------------------------------------
def _want(sp, width, index):
    """Twigs needed for `index` square metres of leaf over each square metre of ground, as measured in real stands."""
    blade = sp.get("fill", 0.60) * (0.9 * sp["leaf"]) ** 2
    return index * math.pi / 4 * width ** 2 / (blade * sp["count"])


def _shoots(rng, P, parent, R, kids, sp, want, middle, crown):
    """Where leafy twigs sit and how they point: outward along the branch, faces up."""
    rng_off = float(rng.uniform(0, 90))
    thin = np.flatnonzero((R < 0.0125) & (np.arange(len(P)) > 0))
    ends = kids[thin] == 0
    # Buds do better on some boughs than on others: dense clumps beside thin places, not an even lace.
    lush = np.array([0.5 + 0.5 * math.tanh(3.2 * noise.noise(Vector(P[i] * 0.75 / sp.get("clump", 1)) + Vector((rng_off, 3, 1)))) for i in thin])
    each = np.where(ends, 5.0, 1.9) * (0.45 + 1.15 * lush)
    # Shade empties the lower middle of a broadleaf crown, so the limbs show there.
    low, high, wide = crown
    deep = lambda q: np.clip(1.9 - 2.0 * np.hypot(np.hypot(q[:, 0], q[:, 1]) / (0.5 * wide), (q[:, 2] - 0.5 * (low + high)) / (0.55 * (high - low))), 0, 1)
    if sp["leaders"] > 1:
        each *= 1 - 0.72 * deep(P[thin]) * np.clip(1.6 - 1.7 * (P[thin][:, 2] - low) / (high - low), 0.15, 1)
    each *= want / each.sum()                              # leaf area sets the number of twigs, not the branch count
    count = np.floor(each + rng.random(len(thin))).astype(int)
    pick = np.repeat(thin, count)
    tip = kids[pick] == 0
    a, b = P[parent[pick]], P[pick]
    along = rng.uniform(0.2, 1.0, len(pick))
    along[tip & (rng.random(len(pick)) < 0.6)] = 1.0
    at = a + (b - a) * along[:, None]
    way = _unit(b - a)
    out = _unit((b - middle) * (1, 1, 0.7))
    x = _unit(way * np.where(tip, 1.0, 0.45)[:, None] + 0.45 * out + rng.normal(0, 0.55, at.shape) * (1, 1, 0.7) + np.array((0, 0, 0.12 - 1.1 * sp["droop"])))
    z = _unit(np.array((0, 0, 1.0)) + 0.45 * out + rng.normal(0, 0.28, at.shape))
    y = _unit(np.cross(z, x))
    z = np.cross(x, y)
    euler = np.column_stack([np.arctan2(y[:, 2], z[:, 2]), -np.arcsin(np.clip(x[:, 2], -1, 1)), np.arctan2(x[:, 1], x[:, 0])])
    return at, euler, rng.uniform(0.78, 1.18, len(at)), rng.integers(0, 12, len(at)), deep(at)


def _object(name, V, F, bark, thick, scar, shoots, kind, season, collection):
    at, turn, size, which, inner = shoots
    thin = F[thick[F].max(1) < 0.016]
    skin = BVHTree.FromPolygons(V.tolist(), thin.tolist())
    for i, p in enumerate(at):                             # seat each twig in the bark, 1 mm deep
        spot, normal = skin.find_nearest(p)[:2]
        at[i] = spot - 0.001 * normal
    nv, nl = len(V), len(at)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(nv + nl)
    mesh.vertices.foreach_set("co", np.vstack([V, at]).ravel().astype(np.float32))
    mesh.loops.add(F.size)
    mesh.loops.foreach_set("vertex_index", F.ravel().astype(np.int32))
    mesh.polygons.add(len(F))
    mesh.polygons.foreach_set("loop_start", np.arange(0, F.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    mesh.update(calc_edges=True)

    def store(key, kind_, field, wood, leaf, dtype):
        a = mesh.attributes.new(key, kind_, "POINT")
        a.data.foreach_set(field, np.concatenate([np.asarray(wood), np.asarray(leaf)]).ravel().astype(dtype))
    store("bark", "FLOAT_VECTOR", "vector", bark, np.zeros((nl, 3)), np.float32)
    store("thick", "FLOAT", "value", thick, np.zeros(nl), np.float32)
    store("scar", "FLOAT", "value", scar, np.zeros(nl), np.float32)
    store("inner", "FLOAT", "value", np.zeros(nv), inner, np.float32)
    store("shoot", "BOOLEAN", "value", np.zeros(nv), np.ones(nl), bool)
    store("turn", "FLOAT_VECTOR", "vector", np.zeros((nv, 3)), turn, np.float32)
    store("size", "FLOAT", "value", np.ones(nv), size, np.float32)
    store("which", "INT", "value", np.zeros(nv), which, np.int32)
    mesh.materials.append(_once(bpy.data.materials, f"{kind} bark", lambda: _bark_material(kind, SPECIES[kind])))
    ob = bpy.data.objects.new(name, mesh)
    (collection or bpy.context.scene.collection).objects.link(ob)
    if season != "winter":
        ob.modifiers.new("Leaves", "NODES").node_group = _nodes(_parts(kind, season))
    ob["leaves"] = int(nl * SPECIES[kind]["count"]) if season != "winter" else 0
    return ob


def make_tree(name="Tree", seed=0, height=12.0, crown_width=9.0, species="linden", season="summer", detail=1.0, collection=None):
    if species not in SPECIES or season not in ("spring", "summer", "autumn", "winter"):
        raise ValueError(f"species: {', '.join(SPECIES)}. season: spring, summer, autumn, winter")
    if not 2 <= height <= 40 or not 1 <= crown_width <= 30 or not 0.2 <= detail <= 2:
        raise ValueError("need height 2-40 m, crown width 1-30 m, detail 0.2-2")
    begun, sp, rng = time.time(), SPECIES[species], np.random.default_rng(seed)
    low, unit = -0.25, (height * crown_width ** 2 / 972) ** (1 / 3)         # 1 for a 12 x 9 m tree
    step = 0.19 * unit
    # Trunk, then a few leaders that part at different heights, as buds win or lose against each other.
    nodes, parent = [np.array((0, 0, low))], [-1]
    lean = np.array((*rng.normal(0, 0.03, 2), 1.0))
    top = sp["fork"] * height if sp["leaders"] > 1 else 0.93 * height
    stem = np.array(_limb(rng, nodes[0], lean, top - low, step, 0.034, 0.07, 0.03 if sp["leaders"] > 1 else 0.20))
    s_, way_ = np.linspace(0, 1, len(stem)), rng.uniform(0, 6.28)          # a slow S-bend: no trunk is a straight pole
    sway = 0.006 * height * (np.sin(s_ * 4.6) * s_)[:, None] * np.array((math.cos(way_), math.sin(way_), 0))
    for p in stem + sway:
        parent.append(len(nodes) - 1)
        nodes.append(p)
    trunk = len(nodes)
    turn = rng.uniform(0, 6.28)
    boughs = _boughs(rng, height, crown_width, sp["base"] * height) if species in ("linden", "oak") else []
    for i in range(sp["leaders"] if sp["leaders"] > 1 else 0):
        start = trunk - 1 - int(i * rng.uniform(0.5, 1.6) * (0.09 * height / step) / 1.6)
        start = max(start, int(trunk * 0.62))
        a, tilt = turn + i * 2.399 + rng.normal(0, 0.25), (0.30 if i == 0 else rng.uniform(0.55, 0.95))
        at, goal = start, None
        far = (height - nodes[start][2]) * (0.72 if i == 0 else rng.uniform(0.42, 0.62))
        if boughs:                                         # limb 0 runs up the middle, the others each to one bough
            goal = np.array(boughs[13] [0] if i == 0 else boughs[(0, 2, 3, 5, 6, 7, 8, 10)[i]][0])
            go = goal - nodes[start]
            a, tilt, far = math.atan2(go[1], go[0]), (0.25 if i == 0 else max(0.35, min(0.95, 0.75 * math.atan2(math.hypot(go[0], go[1]), go[2])))), 1.5 * np.linalg.norm(go)
        for p in _limb(rng, nodes[start], (math.sin(tilt) * math.cos(a), math.sin(tilt) * math.sin(a), math.cos(tilt)), far, step, 0.055, 0.035, 0.0, goal, 0.10 * crown_width):
            parent.append(at)
            nodes.append(p)
            at = len(nodes) - 1
    shrink = 0.93 - 0.60 * sp["twig"] / (0.5 * crown_width)                     # twigs reach past the last bud
    light = _attractors(rng, int(5200 * min(detail, 1.3) * (0.8 if species == "birch" else 1)), species, height - 0.30 * sp["twig"], crown_width * shrink, sp["base"] * height, seed, boughs)
    P, parent = _colonise(rng, nodes, parent, light, step, 1.7 * unit, 0.36 * unit, sp["up"])
    P, parent = _trim(P, parent, crown_width) if species != "birch" else (P, parent)
    if boughs:
        P, parent = _cross(rng, P, parent, sp["base"] * height, height, crown_width, step)
    R, kids, _ = _radii(parent, 0.0035, sp["girth"] * height)
    V, F, bark, thick, scar = _wood(P, parent, R, species, detail, seed, 0.0)
    shoots = _shoots(rng, P, parent, R, kids, sp, _want(sp, crown_width, sp["lai"] * min(detail, 1.2)), np.array((0, 0, 0.5 * height)), (sp["base"] * height, height, crown_width))
    ob = _object(name, V, F, bark, thick, scar, shoots, species, season, collection)
    ob["build_seconds"] = round(time.time() - begun, 2)
    return ob


def make_shrub(name="Shrub", seed=0, height=1.6, width=2.0, species="hazel", season="summer", detail=1.0, collection=None):
    if species not in SPECIES or not 0.3 <= height <= 6 or not 0.3 <= width <= 8:
        raise ValueError("need a known species, height 0.3-6 m, width 0.3-8 m")
    rng, sp = np.random.default_rng(seed + 900), SPECIES[species]
    step = 0.075 * (height * width ** 2 / 6.4) ** (1 / 3)
    nodes, parent = [np.array((0, 0, -0.15))], [-1]
    for i in range(9):
        a, tilt, at = i * 2.399 + rng.normal(0, 0.3), rng.uniform(0.15, 0.95), 0
        for p in _limb(rng, nodes[0], (math.sin(tilt) * math.cos(a), math.sin(tilt) * math.sin(a), math.cos(tilt)), 0.75 * height, step, 0.06, 0.05):
            parent.append(at)
            nodes.append(p)
            at = len(nodes) - 1
    light = _attractors(rng, int(1300 * detail), "linden", height - 0.10, width * 0.86, 0.10 * height, seed + 40)
    P, parent = _colonise(rng, nodes, parent, light, step, 9 * step, 1.7 * step, 0.08)
    R, kids, _ = _radii(parent, 0.0022, 0.035 * height ** 0.5)
    V, F, bark, thick, scar = _wood(P, parent, R, species, 0.5, seed, 0.0)
    shoots = _shoots(rng, P, parent, R, kids, sp, _want(sp, width, 7.5 * min(detail, 1.2)), np.array((0, 0, 0.4 * height)), (0.0, height, width))
    return _object(name, V, F, bark, thick, scar, shoots, species, season, collection)
