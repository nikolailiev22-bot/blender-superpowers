"""Ground for a street-side park: lawn of real blades, clover, daisies, fallen leaves, gravel path, slabs, kerb, asphalt."""
import math, bpy, bmesh, numpy as np
from mathutils import Matrix, Vector, noise as mn
LAWN_END, KERB1, ROAD_END, WALK2_END, STREET = 17.4, 19.9, 25.0, 27.6, True
X0 = 0.                                                                    # middle of the paved stretch, near the camera
BACK = 16.                                                                 # how far the lawn reaches behind the camera

def rnd(seed): return np.random.default_rng(seed)
_G = rnd(77).random((256, 256))
def vnoise(x, y, size, seed=0):
    """Smooth value noise 0-1, features about `size` metres."""
    x, y = np.asarray(x) / size + 31.7 * seed + 500, np.asarray(y) / size + 17.3 * seed + 500
    i, j = np.floor(x).astype(int), np.floor(y).astype(int); u, v = x - i, y - j
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v); g = lambda a, b: _G[a % 256, b % 256]
    return (g(i, j) * (1 - u) + g(i + 1, j) * u) * (1 - v) + (g(i, j + 1) * (1 - u) + g(i + 1, j + 1) * u) * v
def fbm(x, y, size, octaves=4, seed=0):
    t = a = 0; w = 1.0
    for o in range(octaves): t = t + w * vnoise(x, y, size / 2 ** o, seed + o); a += w; w *= .5
    return t / a
PATH, PATH_HALF = np.zeros((0, 2)), .85                                        # centre line as dense points, half the width
def lay_path(points, width):
    """Round a rough line of (x, y) points into a smooth path."""
    global PATH, PATH_HALF
    PATH_HALF = width / 2; p = np.asarray(points, float).reshape(-1, 2)
    if len(p) < 2: PATH = np.zeros((0, 2)); return
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]]); out = []
    for a, b, c, d in zip(q, q[1:], q[2:], q[3:]):
        n = max(2, int(np.linalg.norm(c - b) / .20)); t = (np.arange(n) / n)[:, None]; out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    PATH = np.vstack(out + [p[-1:]])
def path_d(x, y):
    """Distance outside the edge of the path (negative inside), with a worn, uneven edge."""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float)); d = np.full(x.size, 99.); u, v = x.ravel(), y.ravel()
    if len(PATH):
        near = np.flatnonzero((u > PATH[:, 0].min() - 4) & (u < PATH[:, 0].max() + 4) & (v > PATH[:, 1].min() - 4) & (v < PATH[:, 1].max() + 4))
        for k in range(0, len(near), 20000): i = near[k:k + 20000]; d[i] = np.sqrt(((u[i, None] - PATH[None, :, 0]) ** 2 + (v[i, None] - PATH[None, :, 1]) ** 2).min(1)) - PATH_HALF
    return d.reshape(x.shape) - .16 * (fbm(x, y, .7, 3, 5) - .5) * 2 * (d.reshape(x.shape) < 90)
def lay_street(lawn_end, street):
    """Everything runs along X: lawn, pavement, kerb, road, kerb, pavement, house fronts 10.2 m behind the lawn."""
    global LAWN_END, KERB1, ROAD_END, WALK2_END, STREET
    LAWN_END, KERB1, ROAD_END, WALK2_END, STREET = lawn_end, lawn_end + 2.5, lawn_end + 7.6, lawn_end + 10.2, street
WEAR = []                                                                  # (x, y, facing) of benches: feet kill the grass in front
def trodden(x, y):
    """0-1: how far feet have worn the lawn away in front of and under a bench."""
    x, y = np.asarray(x, float), np.asarray(y, float); w = np.zeros(np.broadcast(x, y).shape)
    for bx, by, a in WEAR:
        f, s = (x - bx) * math.cos(a) + (y - by) * math.sin(a), -(x - bx) * math.sin(a) + (y - by) * math.cos(a); n = 1.0 * (fbm(x, y, .42, 4, 81) - .5)
        d = np.sqrt(((f - .50) / .44) ** 2 + (np.minimum(np.abs(np.abs(s) - .42), np.abs(s)) / .42) ** 2 + (np.maximum(np.abs(s) - .75, 0) / .25) ** 2) + n
        w = np.maximum(w, np.clip((1.12 - d) / .45, 0, 1))
    return w
def height(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    calm = np.clip((LAWN_END - y) / 3, 0, 1)
    h = calm * (.38 * (fbm(x, y, 14, 3, 1) - .5) + .07 * (fbm(x, y, 1.6, 3, 2) - .5))
    d = path_d(x, y); worn = 1 / (1 + np.exp(np.clip(d / .10, -40, 40)))
    return h - .055 * worn * (y < LAWN_END) + .02 * (1 - worn) * calm + .012 * (fbm(x, y, .22, 3, 3) - .5) * calm - .028 * trodden(x, y)

def material(name, rough=.8):
    m = bpy.data.materials.new(name); t = m.node_tree; return m, t, t.nodes["Principled BSDF"], t.nodes.new, t.links.new
def ramp(new, link, fac, stops):
    n = new("ShaderNodeValToRGB"); link(fac, n.inputs[0]); e = n.color_ramp.elements
    while len(e) < len(stops): e.new(.5)
    for q, (p, c) in zip(e, stops): q.position = p; q.color = (*c, 1)
    return n.outputs[0]
def tex(new, link, scale, detail=6, rough=.6, vec=None, kind="ShaderNodeTexNoise"):
    n = new(kind); n.inputs["Scale"].default_value = scale
    if "Detail" in n.inputs: n.inputs["Detail"].default_value = detail
    if "Roughness" in n.inputs: n.inputs["Roughness"].default_value = rough
    link(vec or new("ShaderNodeNewGeometry").outputs["Position"], n.inputs["Vector"]); return n
def bump(new, link, h, dist, normal=None):
    b = new("ShaderNodeBump"); b.inputs["Distance"].default_value = dist; link(h, b.inputs["Height"])
    if normal: link(normal, b.inputs["Normal"])
    return b.outputs[0]
def mixc(new, link, f, a, b, mode="MIX"):
    n = new("ShaderNodeMix"); n.data_type = "RGBA"; n.blend_type = mode
    for i, v in ((0, f), (6, a), (7, b)):
        if isinstance(v, bpy.types.NodeSocket): link(v, n.inputs[i])
        else: n.inputs[i].default_value = v if i == 0 else (*v, 1)
    return n.outputs[2]

def plant_mat(name, tip, root, dry, dry_share=.12, trans=.42, rough=.42, coat=0):
    """Leafy tissue: root to tip gradient, per blade and per tuft variation, dry tips, light through the blade."""
    m, t, b, new, link = material(name)
    at = lambda n, k="GEOMETRY": (lambda q: (setattr(q, "attribute_name", n), setattr(q, "attribute_type", k), q.outputs["Fac"])[2])(new("ShaderNodeAttribute"))
    along, rand, tuft = at("along"), at("rand"), at("tint", "INSTANCER")
    c = mixc(new, link, along, root, tip)
    hsv = new("ShaderNodeHueSaturation"); link(c, hsv.inputs["Color"])
    def mr(v, lo, hi):
        n = new("ShaderNodeMapRange"); link(v, n.inputs[0]); n.inputs[3].default_value, n.inputs[4].default_value = lo, hi; return n.outputs[0]
    link(mr(rand, .485, .512), hsv.inputs["Hue"]); link(mr(tuft, .72, 1.25), hsv.inputs["Value"]); link(mr(rand, .8, 1.1), hsv.inputs["Saturation"])
    # a share of blades is straw coloured, others only at the tip
    s = new("ShaderNodeMath"); s.operation = "FRACT"; k = new("ShaderNodeMath"); k.operation = "MULTIPLY"; k.inputs[1].default_value = 7.31; link(rand, k.inputs[0]); link(k.outputs[0], s.inputs[0])
    dead = new("ShaderNodeMath"); dead.operation = "LESS_THAN"; dead.inputs[1].default_value = dry_share; link(s.outputs[0], dead.inputs[0])
    tipdry = new("ShaderNodeMapRange"); link(along, tipdry.inputs[0]); tipdry.inputs[1].default_value = .82; tipdry.inputs[4].default_value = .55
    mx = new("ShaderNodeMath"); mx.operation = "MAXIMUM"; link(dead.outputs[0], mx.inputs[0]); link(tipdry.outputs[0], mx.inputs[1])
    col = mixc(new, link, mx.outputs[0], hsv.outputs[0], dry)
    link(col, b.inputs["Base Color"]); b.inputs["Roughness"].default_value = rough; b.inputs["Coat Weight"].default_value = coat
    tr = new("ShaderNodeBsdfTranslucent"); warm = mixc(new, link, 1.0, col, (1.25, 1.35, .45), "MULTIPLY"); link(warm, tr.inputs[0])
    mix = new("ShaderNodeMixShader"); mix.inputs[0].default_value = trans; link(b.outputs[0], mix.inputs[1]); link(tr.outputs[0], mix.inputs[2])
    link(mix.outputs[0], next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL").inputs[0]); return m

class Builder:
    def __init__(s): s.v, s.f, s.a, s.r, s.m = [], [], [], [], []
    def strip(s, spine, widths, across, rand, mat=0, fold=.0, a0=0., a1=1.):
        """Folded ribbon along a spine: three points across, so a blade has a midrib."""
        n = len(spine); b = len(s.v)
        for i, (p, w) in enumerate(zip(spine, widths)):
            t = spine[min(i + 1, n - 1)] - spine[max(i - 1, 0)]; nrm = np.cross(across, t); nrm /= np.linalg.norm(nrm) + 1e-9
            for k in (-1, 0, 1): s.v.append(p + across * w * k / 2 + nrm * fold * w * abs(k)); s.a.append(a0 + (a1 - a0) * i / (n - 1)); s.r.append(rand)
        for i in range(n - 1):
            for k in (0, 1): q = b + 3 * i + k; s.f.append((q, q + 1, q + 4, q + 3)); s.m.append(mat)
    def fan(s, centre, ring, rand, mat=0, a0=0., a1=1.):
        b = len(s.v); s.v.append(centre); s.a.append(a0); s.r.append(rand)
        for p in ring: s.v.append(p); s.a.append(a1); s.r.append(rand)
        for i in range(len(ring)): s.f.append((b, b + 1 + i, b + 1 + (i + 1) % len(ring))); s.m.append(mat)
    def object(s, name, mats, coll):
        me = bpy.data.meshes.new(name); me.from_pydata([tuple(map(float, p)) for p in s.v], [], s.f)
        for n, d in (("along", s.a), ("rand", s.r)): me.attributes.new(n, "FLOAT", "POINT").data.foreach_set("value", np.asarray(d, np.float32))
        me.polygons.foreach_set("material_index", s.m); me.polygons.foreach_set("use_smooth", [True] * len(s.f)); [me.materials.append(m) for m in mats]
        o = bpy.data.objects.new(name, me); coll.objects.link(o); return o

def blade(B, g, base, length, width, lean, az, mat=0, curl=1.0, seg=6):
    d = np.array((math.cos(az), math.sin(az), 0.)); across = np.array((-d[1], d[0], 0.)); tw = g.normal(0, .5); across = across * math.cos(tw) + d * math.sin(tw)
    t = np.linspace(0, 1, seg + 1); ang = lean + curl * g.uniform(.3, 1.5) * t ** 1.6                     # angle from vertical grows to the tip
    step = length / seg; p = [np.array(base, float)]
    for i in range(seg): p.append(p[-1] + step * (d * math.sin(ang[i]) + np.array((0, 0, 1.)) * math.cos(ang[i])))
    w = width * np.minimum(1, (1 - t) ** .55 * 1.15) * (.6 + .4 * np.minimum(t * 6, 1)); w[-1] = width * .04
    B.strip(np.array(p), w, across, g.random(), mat, .22)

def tufts(coll, mats, seed=1):
    """Tuft library. Kinds: 0-7 lawn, 8-11 long edge grass, 12-14 flat far patches, 15-16 clover, 17-18 daisy, 19-20 broad weed."""
    g = rnd(seed); out = []
    for i in range(8):
        B = Builder(); n = int(g.integers(26, 40))
        for _ in range(n):
            r, a = .035 * math.sqrt(g.random()), g.uniform(0, 6.28); az = a + g.normal(0, .8)
            blade(B, g, (r * math.cos(a), r * math.sin(a), -.006), g.gamma(9, .0075) + .012, g.uniform(.0018, .0040), abs(g.normal(.12, .28)), az)
        for _ in range(9): a = g.uniform(0, 6.28); blade(B, g, (.03 * math.cos(a), .03 * math.sin(a), .001), g.uniform(.03, .06), .0022, 1.25, a, 1, .3, 3)     # old thatch
        out.append(B.object(f"g{i:02d} lawn", mats, coll))
    for i in range(4):
        B = Builder()
        for _ in range(int(g.integers(34, 50))):
            r, a = .05 * math.sqrt(g.random()), g.uniform(0, 6.28)
            blade(B, g, (r * math.cos(a), r * math.sin(a), -.01), g.uniform(.13, .34), g.uniform(.0025, .0055), abs(g.normal(.2, .22)), a + g.normal(0, .5), 0, 1.25, 8)
        for _ in range(int(g.integers(1, 4))):                                            # seed stalks
            a, L = g.uniform(0, 6.28), g.uniform(.3, .46); d = np.array((math.cos(a), math.sin(a), 0)); sp = [d * .12 * L * t ** 2 + np.array((0, 0, L * t)) for t in np.linspace(0, 1, 7)]
            B.strip(np.array(sp), [.0013] * 7, np.array((-d[1], d[0], 0.)), .1, 1)
            for k in range(16): q = sp[-1] - np.array((0, 0, .075 * k / 16)); b = k * 2.4; e = np.array((math.cos(b), math.sin(b), 1.6)); B.strip(np.array([q, q + e * .0045, q + e * .008]), [.001, .0026, .0004], np.array((-math.sin(b), math.cos(b), 0.)), .1, 1)
        out.append(B.object(f"g{8 + i:02d} long", mats, coll))
    for i in range(3):
        B = Builder()
        for _ in range(170): r, a = .16 * math.sqrt(g.random()), g.uniform(0, 6.28); blade(B, g, (r * math.cos(a), r * math.sin(a), -.006), g.gamma(9, .008) + .015, g.uniform(.003, .0055), abs(g.normal(.15, .3)), g.uniform(0, 6.28), 0, 1, 3)
        out.append(B.object(f"g{12 + i:02d} patch", mats, coll))
    for i in range(2):
        B = Builder()
        for _ in range(20):
            r, a, h = .075 * math.sqrt(g.random()), g.uniform(0, 6.28), g.uniform(.025, .06); top = np.array((r * 1.3 * math.cos(a), r * 1.3 * math.sin(a), h)); foot = np.array((r * math.cos(a), r * math.sin(a), 0.)); rr = g.random()
            B.strip(np.array([foot, (foot + top) / 2 + (0, 0, .004), top]), [.0014] * 3, np.array((math.sin(a), -math.cos(a), 0.)), rr, 2)
            tilt = g.normal(0, .25, 2); s = g.uniform(.0045, .0085); spin = g.uniform(0, 6.28)
            for k in range(3):
                q = spin + k * 2.094; c = top + s * .95 * np.array((math.cos(q), math.sin(q), 0)); ring = []
                for u in np.linspace(0, 6.283, 9)[:-1]: ro = s * (1 - .20 * max(0, math.cos(u)) ** 10); x, y = ro * math.cos(u), ro * .88 * math.sin(u); w = np.array((x * math.cos(q) - y * math.sin(q), x * math.sin(q) + y * math.cos(q), 0)); ring.append(c + w + np.array((0, 0, .003 + w[0] * tilt[0] + w[1] * tilt[1])))
                B.fan(c + np.array((0, 0, 0)), ring, rr, 2, .35, .9)
        out.append(B.object(f"g{15 + i:02d} clover", mats, coll))
    for i in range(2):
        B = Builder()
        for _ in range(3 + i * 2):
            a, r, h = g.uniform(0, 6.28), g.uniform(0, .05), g.uniform(.05, .095); foot = np.array((r * math.cos(a), r * math.sin(a), 0.)); top = foot + np.array((.012 * math.cos(a), .012 * math.sin(a), h)); B.strip(np.array([foot, (foot + top) / 2, top]), [.0015] * 3, np.array((math.sin(a), -math.cos(a), 0.)), .3, 2)
            n = int(g.integers(24, 34)); R = g.uniform(.008, .0115); tl = g.normal(0, .2, 2)
            for k in range(n): q = k * 6.283 / n + g.normal(0, .04); e = np.array((math.cos(q), math.sin(q), 0)); up = lambda x: np.array((0, 0, x[0] * tl[0] + x[1] * tl[1])); L = [top + e * x + up(e * x) + np.array((0, 0, .001 + .12 * x)) for x in (.002, R * .6, R)]; B.strip(np.array(L), [.0009, .0017, .0010], np.array((-e[1], e[0], 0.)), g.random(), 3)
            B.fan(top + np.array((0, 0, .0032)), [top + .0033 * np.array((math.cos(u), math.sin(u), .2)) for u in np.linspace(0, 6.283, 11)[:-1]], .5, 4)
        for k in range(9): a = k * .7 + g.normal(0, .1); blade(B, g, (0, 0, .002), g.uniform(.025, .04), .010, 1.15, a, 2, .2, 4)
        out.append(B.object(f"g{17 + i:02d} daisy", mats, coll))
    for i in range(2):                                                                     # plantain / dandelion rosettes
        B = Builder()
        for k in range(11): a = k * 2.4 + g.normal(0, .15); blade(B, g, (0, 0, .002), g.uniform(.06, .12), g.uniform(.018, .03) if i == 0 else g.uniform(.012, .02), g.uniform(.75, 1.2), a, 2, .55, 7)
        out.append(B.object(f"g{19 + i:02d} rosette", mats, coll))
    return out

def scatter(name, coll, pts, kind, rot, scale, tint, parent):
    """One point object whose points carry the instance choice, rotation, size and tint."""
    me = bpy.data.meshes.new(name); me.vertices.add(len(pts)); me.vertices.foreach_set("co", np.asarray(pts, np.float32).ravel())
    for n, t, d in (("kind", "INT", kind), ("size", "FLOAT", scale), ("tint", "FLOAT", tint)): me.attributes.new(n, t, "POINT").data.foreach_set("value", np.asarray(d, np.int32 if t == "INT" else np.float32))
    me.attributes.new("rot", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.asarray(rot, np.float32).ravel()); me.update()
    o = bpy.data.objects.new(name, me); parent.objects.link(o)
    g = bpy.data.node_groups.new(name, "GeometryNodeTree"); [g.interface.new_socket("Geometry", in_out=w, socket_type="NodeSocketGeometry") for w in ("INPUT", "OUTPUT")]
    new, link = g.nodes.new, g.links.new; inst = new("GeometryNodeInstanceOnPoints"); info = new("GeometryNodeCollectionInfo"); info.inputs["Collection"].default_value = coll; info.inputs["Separate Children"].default_value = True; info.inputs["Reset Children"].default_value = True
    def at(n, t): q = new("GeometryNodeInputNamedAttribute"); q.data_type = t; q.inputs["Name"].default_value = n; return q.outputs[0]
    link(new("NodeGroupInput").outputs[0], inst.inputs["Points"]); link(info.outputs[0], inst.inputs["Instance"]); inst.inputs["Pick Instance"].default_value = True
    link(at("kind", "INT"), inst.inputs["Instance Index"]); e = new("FunctionNodeEulerToRotation"); link(at("rot", "FLOAT_VECTOR"), e.inputs[0]); link(e.outputs[0], inst.inputs["Rotation"]); link(at("size", "FLOAT"), inst.inputs["Scale"])
    link(inst.outputs[0], new("NodeGroupOutput").inputs[0]); o.modifiers.new("Scatter", "NODES").node_group = g; return o

LIBS = {}
def library(name):
    c = LIBS[name] = bpy.data.collections.new(name); return c                                           # not linked to the scene: only instanced

def sample(g, cam, half, bands, xr, yr):
    """Random ground points inside the camera's view, thinner and larger with distance. bands: (far, per m2, size)."""
    out = []; near = 0
    if yr[1] <= yr[0]: return np.zeros((0, 3))
    for far, dens, size in bands:
        R = far * 1.45; bx, by = (max(xr[0], cam[0] - R), min(xr[1], cam[0] + R)), (max(yr[0], cam[1] - R), min(yr[1], cam[1] + R))
        if bx[1] <= bx[0] or by[1] <= by[0]: near = far; continue
        n = int((bx[1] - bx[0]) * (by[1] - by[0]) * dens); x, y = g.uniform(*bx, n), g.uniform(*by, n); dx, dy = x - cam[0], y - cam[1]; d = np.hypot(dx, dy) * np.clip(1 + g.normal(0, .10, n), .7, 1.3); a = np.abs((np.arctan2(dx, dy) - cam[2] + np.pi) % (2 * np.pi) - np.pi)
        k = (d >= near) & (d < far) & ((a < half + .08) | (d < 1.2)); out.append(np.stack([x[k], y[k], np.full(k.sum(), size)], 1)); near = far
    return np.concatenate(out) if out else np.zeros((0, 3))

def terrain(coll, cam):
    xs = np.unique(np.concatenate([cam[0] + np.arange(-90, 90.1, .9), cam[0] + np.arange(-7, 7, .05)])); ys = np.unique(np.concatenate([np.arange(cam[1] - BACK, LAWN_END + .01, .3), np.arange(cam[1] - 1, cam[1] + 12, .05), [LAWN_END]])); ys = ys[ys <= LAWN_END]
    X, Y = np.meshgrid(xs, ys); Z = height(X, Y); me = bpy.data.meshes.new("Soil"); n = len(xs)
    f = [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(len(ys) - 1) for i in range(n - 1)]
    me.from_pydata(np.stack([X, Y, Z], -1).reshape(-1, 3).tolist(), [], f); me.polygons.foreach_set("use_smooth", [True] * len(f))
    me.attributes.new("path", "FLOAT", "POINT").data.foreach_set("value", path_d(X, Y).ravel().astype(np.float32)); me.attributes.new("worn", "FLOAT", "POINT").data.foreach_set("value", trodden(X, Y).ravel().astype(np.float32))
    m, t, b, new, link = material("Soil"); at = new("ShaderNodeAttribute"); at.attribute_name = "path"
    soil = ramp(new, link, tex(new, link, 9, 10, .7).outputs[0], [(.3, (.030, .021, .013)), (.7, (.085, .062, .038))])
    moss = mixc(new, link, ramp(new, link, tex(new, link, 2.2, 6).outputs[0], [(.45, (0, 0, 0)), (.62, (1, 1, 1))]), soil, (.050, .066, .018))
    sand = ramp(new, link, tex(new, link, 60, 8, .75).outputs[0], [(.3, (.17, .145, .115)), (.7, (.39, .35, .29))])
    dirt = ramp(new, link, tex(new, link, 1.3, 5).outputs[0], [(.35, (.72, .70, .68)), (.7, (1.05, 1.03, 1))]); sand = mixc(new, link, 1.0, sand, (1, 1, 1), "MULTIPLY"); mm = new("ShaderNodeMix"); mm.data_type = "RGBA"; mm.blend_type = "MULTIPLY"; mm.inputs[0].default_value = 1; link(sand, mm.inputs[6]); link(dirt, mm.inputs[7])
    e = new("ShaderNodeMapRange"); link(at.outputs["Fac"], e.inputs[0]); e.inputs[1].default_value, e.inputs[2].default_value, e.inputs[3].default_value, e.inputs[4].default_value = -.10, .05, 1, 0
    tw = new("ShaderNodeAttribute"); tw.attribute_name = "worn"; trod = ramp(new, link, tex(new, link, 30, 9, .7).outputs[0], [(.3, (.075, .055, .037)), (.72, (.175, .135, .095))])
    link(mixc(new, link, tw.outputs["Fac"], mixc(new, link, e.outputs[0], moss, mm.outputs[2]), trod), b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .92
    n1 = bump(new, link, tex(new, link, 18, 8, .7).outputs[0], .02); link(bump(new, link, tex(new, link, 160, 4, .7).outputs[0], .004, n1), b.inputs["Normal"])
    me.materials.append(m); o = bpy.data.objects.new("Soil", me); coll.objects.link(o)

def stones(coll, cam, half, g):
    lib = library("Stones"); m, t, b, new, link = material("Gravel"); q = new("ShaderNodeAttribute"); q.attribute_name = "tint"; q.attribute_type = "INSTANCER"
    c = ramp(new, link, q.outputs["Fac"], [(0, (.10, .085, .07)), (.35, (.26, .225, .18)), (.7, (.40, .36, .30)), (1, (.55, .52, .47))]); sp = ramp(new, link, tex(new, link, 700, 3).outputs[0], [(.35, (.7, .7, .7)), (.65, (1.1, 1.1, 1.1))]); mm = new("ShaderNodeMix"); mm.data_type = "RGBA"; mm.blend_type = "MULTIPLY"; mm.inputs[0].default_value = 1; link(c, mm.inputs[6]); link(sp, mm.inputs[7]); link(mm.outputs[2], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .75
    for i in range(10):
        bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=2, radius=.5); off = Vector((i * 9.1, 3, 7)); s = Vector((g.uniform(.8, 1.25), g.uniform(.65, 1), g.uniform(.45, .75)))
        for v in bm.verts: k = 1 + .55 * mn.noise(v.co * 2.1 + off) + .2 * mn.noise(v.co * 5 + off); v.co = Vector((v.co.x * s.x, v.co.y * s.y, v.co.z * s.z)) * k
        me = bpy.data.meshes.new(f"s{i}"); bm.to_mesh(me); bm.free(); me.polygons.foreach_set("use_smooth", [i % 3 > 0] * len(me.polygons)); me.materials.append(m); lib.objects.link(bpy.data.objects.new(f"s{i}", me))
    p = sample(g, cam, half, [(3.5, 5200, 1), (7, 2300, 1.35), (14, 700, 2.0), (24, 260, 2.9), (40, 90, 4.2)], (cam[0] - 24, cam[0] + 24), (cam[1] - min(BACK, 24), LAWN_END)); d = path_d(p[:, 0], p[:, 1]); keep = (d < -.03) | ((d < .22) & (g.random(len(p)) < .10)); p = p[keep]
    size = np.clip(g.lognormal(math.log(.0075), .42, len(p)), .003, .028) * p[:, 2]; z = height(p[:, 0], p[:, 1]) + size * .12
    scatter("Gravel", lib, np.stack([p[:, 0], p[:, 1], z], 1), g.integers(0, 10, len(p)), np.stack([g.normal(0, .3, len(p)), g.normal(0, .3, len(p)), g.uniform(0, 6.28, len(p))], 1), size, g.beta(2, 2, len(p)), coll); return len(p)

def grass(coll, cam, half, g, keep_out=()):
    mats = [plant_mat("Grass", (.135, .215, .034), (.15, .165, .055), (.42, .33, .16), .08), plant_mat("Straw", (.40, .32, .17), (.26, .20, .10), (.36, .28, .14), 1, .25, .6), plant_mat("Clover", (.100, .205, .040), (.17, .27, .095), (.30, .25, .10), .03, .42, .55), plant_mat("Petal", (.80, .80, .76), (.78, .78, .70), (.8, .78, .74), 0, .35, .6), plant_mat("Pollen", (.75, .48, .02), (.7, .42, .02), (.7, .4, .02), 0, .1, .8)]
    lib = library("Tufts"); tufts(lib, mats)
    p = sample(g, cam, half, [(2.2, 520, .95), (4.5, 330, 1.0), (8, 170, 1.15), (13, 60, 1.0), (22, 34, 1.15), (40, 20, 1.35), (78, 9, 2.0)], (cam[0] - 78, cam[0] + 78), (cam[1] - (BACK if BACK > 20 else 1.3), LAWN_END + .06)); n = len(p); x, y = p[:, 0], p[:, 1]; dist = np.hypot(x - cam[0], y - cam[1])
    d = path_d(x, y); clump = fbm(x, y, .55, 3, 9); big = fbm(x, y, 4.5, 3, 12)
    ok = (d > -.02 + .10 * (g.random(n) - .4)) & (g.random(n) < np.clip(.35 + 1.5 * (clump - .25), .25, 1)); ok &= g.random(n) < np.clip(.35 + d * 2.2, 0, 1)     # thinner where people step off the path
    we = trodden(x, y); ok &= g.random(n) > we * .93
    for (cx, cy, r) in keep_out: ok &= np.hypot(x - cx, y - cy) > r * (.9 + .4 * g.random(n))
    p, x, y, dist, d, clump, big = (a[ok] for a in (p, x, y, dist, d, clump, big)); n = len(p); kind = g.integers(0, 8, n); size = p[:, 2] * np.clip(.62 + .85 * clump + g.normal(0, .12, n), .45, 1.5) * (.8 + .4 * big) * (1 - .5 * np.clip(trodden(x, y) * 1.6, 0, 1))      # trampled short round the edge
    far = dist > 8; kind[far] = g.integers(12, 15, far.sum())
    cl = (fbm(x, y, 1.4, 3, 21) > .63) & ~far & (g.random(n) < .34); kind[cl] = g.integers(15, 17, cl.sum()); size[cl] = g.uniform(.85, 1.3, cl.sum())
    da = (fbm(x, y, 2.2, 2, 33) > .52) & ~far & (g.random(n) < .030); kind[da] = g.integers(17, 19, da.sum()); size[da] = g.uniform(.9, 1.25, da.sum())
    ro = ~far & (g.random(n) < .006); kind[ro] = g.integers(19, 21, ro.sum()); size[ro] = g.uniform(.7, 1.2, ro.sum())
    edge = np.minimum(np.where(d > 0, d, 9), LAWN_END - y); near_obj = np.zeros(n, bool)
    for (cx, cy, r) in keep_out: near_obj |= np.hypot(x - cx, y - cy) < r + .28
    lo = ((edge < .16) & (g.random(n) < .16)) | (near_obj & (g.random(n) < .55)) | (g.random(n) < .012); kind[lo] = g.integers(8, 12, lo.sum()); size[lo] = g.uniform(.45, .95, lo.sum())
    wind = .10; rot = np.stack([g.normal(0, .12, n), g.normal(wind, .12, n), g.uniform(0, 6.28, n)], 1)
    scatter("Lawn", lib, np.stack([x, y, height(x, y)], 1), kind, rot, size, np.clip(.25 + .5 * fbm(x, y, 1.1, 3, 40) + .25 * big + g.normal(0, .10, n), 0, 1), coll); return n

def litter(coll, cam, half, g, trees=()):
    """Fallen leaves, mostly under the trees, curled and in autumn to brown tones."""
    lib = library("Litter"); m = plant_mat("Dead leaf", (.30, .17, .045), (.24, .13, .04), (.16, .085, .035), .45, .3, .55)
    for i in range(7):
        B = Builder(); L = g.uniform(.055, .085); ring = []; cu, cv = g.uniform(3, 9), g.uniform(2, 8)
        for u in np.linspace(0, 6.283, 25)[:-1]: r = L / 2 * (1 - .10 * abs(math.sin(5.5 * u))) * (1 + .25 * max(0, math.cos(u)) ** 6); x, y = r * math.cos(u), .78 * r * math.sin(u); ring.append(np.array((x, y, .012 + cu * y * y * 2.2 + cv * x * x * .9 + .003 * math.sin(3 * u + i))))
        B.fan(np.array((0, 0, .010)), ring, g.random(), 0, .3, .9); B.strip(np.array([(-L * .48, 0, .014), (-L * .7, .004, .012), (-L * .95, .003, .004)]), [.0016] * 3, np.array((0, 1., 0)), .4, 0); lib.objects.link(B.object(f"l{i}", [m], coll)); coll.objects.unlink(lib.objects[-1])
    p = sample(g, cam, half, [(5, 7, 1), (12, 6, 1), (30, 4, 1)], (cam[0] - 30, cam[0] + 30), (cam[1] - min(BACK, 30), ROAD_END if STREET else LAWN_END)); w = np.full(len(p), .12)
    for tx, ty, r in trees: w += .8 * np.exp(-((p[:, 0] - tx) ** 2 + (p[:, 1] - ty) ** 2) / r ** 2)
    e = path_d(p[:, 0], p[:, 1]); y = p[:, 1]; w += .30 * np.exp(-(e / .16) ** 2) * (y < LAWN_END) + .55 * np.exp(-((y - LAWN_END) / .14) ** 2)      # wind sweeps leaves against edges
    w[y > LAWN_END] *= .30; w += .75 * np.exp(-((y - KERB1 - .12) / .12) ** 2); p = p[g.random(len(p)) < w]; n = len(p); z = height(p[:, 0], p[:, 1]); d = path_d(p[:, 0], p[:, 1]); up = np.where((d > .02) & (p[:, 1] < LAWN_END), g.uniform(.015, .055, n), .003); up[p[:, 1] > LAWN_END] = .012; z[p[:, 1] > LAWN_END] = np.where(p[p[:, 1] > LAWN_END][:, 1] > KERB1, -.10, 0)
    scatter("Leaves", lib, np.stack([p[:, 0], p[:, 1], z + up], 1), g.integers(0, 7, n), np.stack([g.normal(0, .3, n), g.normal(0, .3, n), g.uniform(0, 6.28, n)], 1), g.uniform(.75, 1.2, n), g.random(n), coll); return n

def weeds(coll, cam, half, g, gaps=()):
    """Small tufts, clover and leaves in the joint between house wall and pavement, and along the kerbs. gaps: (x0, x1) door steps."""
    lib = LIBS["Tufts"]; out = []
    for y0, y1, z, many, lo, hi in ((WALK2_END - .035, WALK2_END - .004, .010, 16, .5, 1.25), (KERB1 - .175, KERB1 - .15, .006, 5, .3, .7), (ROAD_END + .15, ROAD_END + .175, .006, 5, .3, .7)):
        n = int(90 * many); x = g.uniform(cam[0] - 45, cam[0] + 45, n); y = g.uniform(y0, y1, n); k = g.random(n) < np.clip((fbm(x, x * 0, 1.7, 3, 60 + int(y0)) - .47) * 5, .02, 1)
        for a, b in gaps: k &= (x < a) | (x > b) | (y0 < WALK2_END - 1)
        out.append(np.stack([x[k], y[k], np.full(k.sum(), z), g.uniform(lo, hi, k.sum())], 1))
    p = np.concatenate(out); n = len(p); kind = g.choice([0, 1, 2, 3, 4, 5, 8, 9, 10, 15, 16, 19, 20], n, p=[.09] * 6 + [.05] * 3 + [.09, .08, .07, .07]); big = (kind >= 8) & (kind < 12); size = p[:, 3] * np.where(big, .55, 1)
    scatter("Joint weeds", lib, p[:, :3], kind, np.stack([g.normal(.10, .15, n), g.normal(0, .15, n), g.uniform(0, 6.28, n)], 1), size, g.uniform(.1, .8, n), coll)
    m = int(420); x = g.uniform(cam[0] - 45, cam[0] + 45, m); k = g.random(m) < np.clip((fbm(x, x * 0, 3, 3, 71) - .42) * 4, .03, 1); x = x[k]; m = len(x); y = WALK2_END - np.abs(g.normal(0, .10, m)) - .03
    scatter("Wall leaves", LIBS["Litter"], np.stack([x, y, np.full(m, .022)], 1), g.integers(0, 7, m), np.stack([g.normal(0, .35, m), g.normal(0, .35, m), g.uniform(0, 6.28, m)], 1), g.uniform(.75, 1.15, m), g.random(m), coll); return n

def stain_slabs(spots):
    """Damp, algae-green runoff on the paving under each downspout. spots: world (x, y) of the outlets."""
    m = LIBS["Slab"]; t = m.node_tree; new, link = t.nodes.new, t.links.new; b = t.nodes["Principled BSDF"]; sep = new("ShaderNodeSeparateXYZ"); link(new("ShaderNodeNewGeometry").outputs["Position"], sep.inputs[0]); wob = tex(new, link, 7, 6, .65).outputs[0]
    def ma(op, a, c=0., d=0.):
        n = new("ShaderNodeMath"); n.operation = op
        for s, v in zip(n.inputs, (a, c, d)):
            if isinstance(v, bpy.types.NodeSocket): link(v, s)
            else: s.default_value = v
        return n.outputs[0]
    total = None
    for x, y in spots:                                                                   # a tongue that widens on its way to the kerb
        out = ma("SUBTRACT", y + .05, sep.outputs[1]); wide = ma("MULTIPLY_ADD", out, .16, .10); u = ma("DIVIDE", ma("SUBTRACT", sep.outputs[0], x), ma("MAXIMUM", wide, .05)); v = ma("DIVIDE", ma("SUBTRACT", out, .45), .75)
        d = ma("ADD", ma("ADD", ma("MULTIPLY", u, u), ma("MULTIPLY", v, v)), ma("MULTIPLY_ADD", wob, 2.0, -1.0)); w = new("ShaderNodeMapRange"); w.interpolation_type = "SMOOTHSTEP"; link(d, w.inputs[0]); w.inputs[1].default_value, w.inputs[2].default_value, w.inputs[3].default_value, w.inputs[4].default_value = 1.35, .25, 0, 1
        total = w.outputs[0] if total is None else ma("MAXIMUM", total, w.outputs[0])
    old = b.inputs["Base Color"].links[0].from_socket; damp = mixc(new, link, 1.0, old, (.36, .37, .30), "MULTIPLY"); algae = mixc(new, link, ma("MULTIPLY", ma("GREATER_THAN", wob, .50), .45), damp, (.045, .062, .020)); link(mixc(new, link, ma("MULTIPLY", total, .88), old, algae), b.inputs["Base Color"])
    link(ma("MULTIPLY_ADD", total, -.38, .82), b.inputs["Roughness"])

def street(coll, g):
    """Slab pavement, kerbs and asphalt. Slabs are separate stones, each slightly out of level."""
    m, t, b, new, link = material("Slab"); LIBS["Slab"] = m; r = new("ShaderNodeAttribute"); r.attribute_name = "rand"
    base = ramp(new, link, r.outputs["Fac"], [(0, (.20, .19, .175)), (.6, (.29, .28, .26)), (1, (.37, .355, .33))]); st = ramp(new, link, tex(new, link, 2.2, 8, .65).outputs[0], [(.35, (.62, .60, .56)), (.62, (1.05, 1.05, 1.05))]); fi = ramp(new, link, tex(new, link, 240, 4, .8).outputs[0], [(.3, (.75, .75, .75)), (.7, (1.15, 1.15, 1.15))])
    for a in (st, fi): mm = new("ShaderNodeMix"); mm.data_type = "RGBA"; mm.blend_type = "MULTIPLY"; mm.inputs[0].default_value = 1; link(base, mm.inputs[6]); link(a, mm.inputs[7]); base = mm.outputs[2]
    sep = new("ShaderNodeSeparateXYZ"); link(new("ShaderNodeNewGeometry").outputs["Position"], sep.inputs[0]); wob = tex(new, link, 3.5, 7, .7).outputs[0]
    def near(y, reach):
        q = new("ShaderNodeMath"); q.operation = "SUBTRACT"; link(sep.outputs[1], q.inputs[0]); q.inputs[1].default_value = y; a = new("ShaderNodeMath"); a.operation = "ABSOLUTE"; link(q.outputs[0], a.inputs[0])
        w = new("ShaderNodeMath"); w.operation = "MULTIPLY_ADD"; link(wob, w.inputs[0]); w.inputs[1].default_value = -1.1 * reach; link(a.outputs[0], w.inputs[2]); m_ = new("ShaderNodeMapRange"); m_.interpolation_type = "SMOOTHSTEP"; link(w.outputs[0], m_.inputs[0]); m_.inputs[1].default_value, m_.inputs[2].default_value, m_.inputs[3].default_value, m_.inputs[4].default_value = -.45 * reach, .45 * reach, 1, 0; return m_.outputs[0]
    for y, reach, tone in ((WALK2_END, .42, (.42, .43, .36)), (LAWN_END, .30, (.46, .45, .34)), (KERB1, .22, (.40, .39, .37)), (ROAD_END, .22, (.40, .39, .37))):
        base = mixc(new, link, near(y, reach), base, mixc(new, link, 1.0, base, tone, "MULTIPLY"))
    link(base, b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .82; sand = bump(new, link, tex(new, link, 900, 3, .8).outputs[0], .0006); link(bump(new, link, tex(new, link, 240, 5, .8).outputs[0], .0016, bump(new, link, tex(new, link, 14, 4).outputs[0], .003, sand)), b.inputs["Normal"])
    bm = bmesh.new(); lay = bm.verts.layers.float.new("rand")
    def block(x0, x1, y0, y1, top, thick=.07, tilt=.004, gap=.004, bev=.004):
        made = bmesh.ops.create_cube(bm, size=1)["verts"]; tx, ty, dz, q = g.normal(0, tilt), g.normal(0, tilt), g.normal(0, .0018), g.random()
        for v in made: ux, uy = v.co.x, v.co.y; v.co = Vector(((x0 + x1) / 2 + ux * (x1 - x0 - gap), (y0 + y1) / 2 + uy * (y1 - y0 - gap), top - thick / 2 + v.co.z * thick + dz + ux * tx + uy * ty)); v[lay] = q
    s = .40
    for y0, y1 in ((LAWN_END + .02, KERB1 - .16), (ROAD_END + .16, WALK2_END)):
        rows = int(round((y1 - y0) / s)); h = (y1 - y0) / rows
        for j in range(rows):
            for i in range(-105, 106): block(X0 + (i + .5 * (j % 2)) * s, X0 + (i + 1 + .5 * (j % 2)) * s, y0 + j * h, y0 + (j + 1) * h, .012)
    for y0 in (KERB1 - .15, ROAD_END): [block(X0 + i, X0 + i + 1, y0, y0 + .15, .018, .3, .003, .008, .014) for i in range(-60, 60)]
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=.005, segments=2, affect="EDGES")
    me = bpy.data.meshes.new("Slabs"); bm.to_mesh(me); bm.free(); me.materials.append(m); coll.objects.link(bpy.data.objects.new("Slabs", me))
    def flat(name, y0, y1, z, mat, step=.5):
        xs, ys = X0 + np.arange(-90, 90.1, step), np.linspace(y0, y1, max(2, int((y1 - y0) / step) + 1)); X, Y = np.meshgrid(xs, ys); Z = z + .03 * (fbm(X, Y, 5, 3, 50) - .5) * (name == "Asphalt") + (name == "Asphalt") * .05 * (1 - ((Y - (y0 + y1) / 2) / ((y1 - y0) / 2)) ** 2); n = len(xs)
        me = bpy.data.meshes.new(name); me.from_pydata(np.stack([X, Y, Z], -1).reshape(-1, 3).tolist(), [], [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(len(ys) - 1) for i in range(n - 1)]); me.polygons.foreach_set("use_smooth", [True] * len(me.polygons)); me.materials.append(mat); coll.objects.link(bpy.data.objects.new(name, me))
    sm, t, b, new, link = material("Joint sand"); link(ramp(new, link, tex(new, link, 5, 8).outputs[0], [(.4, (.055, .050, .038)), (.62, (.035, .048, .014))]), b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .95
    flat("Joints 1", LAWN_END, KERB1 - .15, .002, sm); flat("Joints 2", ROAD_END + .15, WALK2_END + 30, .002, sm)
    am, t, b, new, link = material("Asphalt"); agg = tex(new, link, 95, 2, .5, kind="ShaderNodeTexVoronoi"); c = ramp(new, link, agg.outputs["Color"], [(0, (.030, .030, .031)), (.75, (.062, .061, .060)), (1, (.15, .145, .14))]); w = ramp(new, link, tex(new, link, .8, 7, .6).outputs[0], [(.35, (.75, .75, .77)), (.65, (1.25, 1.22, 1.18))]); mm = new("ShaderNodeMix"); mm.data_type = "RGBA"; mm.blend_type = "MULTIPLY"; mm.inputs[0].default_value = 1; link(c, mm.inputs[6]); link(w, mm.inputs[7]); link(mm.outputs[2], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .8; link(bump(new, link, agg.outputs["Distance"], .004), b.inputs["Normal"])
    flat("Asphalt", KERB1, ROAD_END, -.12, am, .25)

def build(cam, half, seed, trees, benches, spouts, gaps):
    """cam: x, y and heading in radians from +Y toward +X. half: half the horizontal view angle. trees: (x, y, trunk radius, crown radius)."""
    WEAR[:] = benches; LIBS.clear(); g = rnd(seed); coll = bpy.data.collections.new("Ground"); bpy.context.scene.collection.children.link(coll); terrain(coll, cam)
    if STREET: street(coll, g)
    n = {"gravel": stones(coll, cam, half, g) if len(PATH) else 0, "tufts": grass(coll, cam, half, g, [(x, y, r) for x, y, r, _ in trees]), "leaves": litter(coll, cam, half, g, [(x, y, c) for x, y, _, c in trees])}
    if STREET:
        n["weeds"] = weeds(coll, cam, half, g, gaps)
        if spouts: stain_slabs(spouts)
    return n

# --- bench and street lamp, true size ---
def _obj(name, bm, mats, coll, bevel=0):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); [me.materials.append(m) for m in mats]; me.polygons.foreach_set("use_smooth", [True] * len(me.polygons)); o = bpy.data.objects.new(name, me); coll.objects.link(o)
    if bevel: b = o.modifiers.new("b", "BEVEL"); b.width, b.segments, b.limit_method, b.angle_limit = bevel, 3, "ANGLE", .6
    return o
def _tube(bm, pts, r, sides=12, mat=0):
    pts = [Vector(p) for p in pts]; rings = []; ref = None
    for i, p in enumerate(pts):
        w = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized(); ref = ref or w.orthogonal(); ref = (ref - w * ref.dot(w)).normalized(); q = w.cross(ref); rad = r[i] if hasattr(r, "__len__") else r
        rings.append([bm.verts.new(p + rad * (math.cos(a) * ref + math.sin(a) * q)) for a in [2 * math.pi * k / sides for k in range(sides)]])
    f = [bm.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k])) for a, b in zip(rings, rings[1:]) for k in range(sides)] + [bm.faces.new(rings[0][::-1]), bm.faces.new(rings[-1])]
    for x in f: x.material_index = mat
def wood():
    m, t, b, new, link = material("Bench wood"); tc = new("ShaderNodeTexCoord").outputs["Object"]; mp = new("ShaderNodeMapping"); link(tc, mp.inputs[0]); mp.inputs["Scale"].default_value = (1.2, 26, 26); at = new("ShaderNodeAttribute"); at.attribute_name = "rand"; ad = new("ShaderNodeVectorMath"); link(mp.outputs[0], ad.inputs[0]); sc = new("ShaderNodeVectorMath"); sc.operation = "SCALE"; sc.inputs[0].default_value = (17, 31, 7); link(at.outputs["Fac"], sc.inputs["Scale"]); link(sc.outputs[0], ad.inputs[1])
    gr = tex(new, link, 2.4, 9, .68, ad.outputs[0]).outputs[0]; c = ramp(new, link, gr, [(.3, (.075, .040, .020)), (.5, (.20, .115, .058)), (.72, (.31, .205, .118))]); grey = ramp(new, link, tex(new, link, 3.1, 6, .6, tc).outputs[0], [(.42, (0, 0, 0)), (.68, (.75, .75, .75))]); link(mixc(new, link, grey, c, (.27, .25, .225)), b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .62; link(bump(new, link, gr, .0022), b.inputs["Normal"]); return m
def iron(name, col, rough=.38):
    m, t, b, new, link = material(name); n = tex(new, link, 14, 8, .7).outputs[0]; rust = ramp(new, link, tex(new, link, 5, 10, .75).outputs[0], [(.60, (0, 0, 0)), (.70, (1, 1, 1))]); link(mixc(new, link, rust, col, (.13, .050, .020)), b.inputs["Base Color"]); r = new("ShaderNodeMapRange"); link(n, r.inputs[0]); r.inputs[3].default_value, r.inputs[4].default_value = rough - .1, rough + .25; link(r.outputs[0], b.inputs["Roughness"]); link(bump(new, link, tex(new, link, 130, 3).outputs[0], .0006), b.inputs["Normal"]); return m
def bench(x, y, face, coll, seed=4):
    """Slatted bench 1.8 m long. face: direction the sitter looks, radians from +X."""
    g = np.random.default_rng(seed); W, I = wood(), iron("Bench iron", (.014, .022, .017)); root = bpy.data.objects.new("Bench", None); coll.objects.link(root); bm = bmesh.new(); lay = bm.verts.layers.float.new("rand")
    prof = [((.02 + .068 * i), .445 - .012 * math.sin(i / 5 * math.pi) - .010 * (5 - i) / 5, .0) for i in range(6)] + [(-.045 - .030 * i, .55 + .083 * i, 1.32) for i in range(5)]      # (forward, height, tilt)
    for f, z, tilt in prof:
        vs = bmesh.ops.create_cube(bm, size=1)["verts"]; q = g.random(); a = tilt + g.normal(0, .012); sag = g.normal(.002, .0015)
        for v in vs: u = Vector((v.co.x * .056, 0, v.co.z * .030)); r = Matrix.Rotation(-a, 3, "Y") @ u; v.co = Vector((r.x + f, v.co.y * 1.80 + g.normal(0, .0015), r.z + z)); v[lay] = q
    s = _obj("Bench slats", bm, [W], coll, .005); s.parent = root; bm = bmesh.new()
    for sy in (-.72, .72):
        o = lambda *p: [(a, sy, c) for a, c in p]
        _tube(bm, o((.40, .415), (.41, .30), (.37, .16), (.43, .03), (.50, .0)), .019); _tube(bm, o((.0, .41), (-.05, .26), (-.02, .12), (-.12, .02), (-.19, .0)), .019); _tube(bm, o((.42, .418), (.2, .405), (.0, .415), (-.045, .50), (-.09, .66), (-.17, .92)), [.017, .017, .02, .018, .016, .012])
        arm = [(-.075, .66), (.05, .672), (.2, .675), (.34, .66), (.425, .60), (.40, .545), (.36, .57)]; _tube(bm, o(*arm), .015); _tube(bm, o((.40, .42), (.395, .50), (.345, .66)), .012); _tube(bm, o((.37, .17), (.2, .23), (-.02, .13)), .011)
    f = _obj("Bench iron", bm, [I], coll, .002); f.parent = root; root.location = (x, y, 0); root.rotation_euler.z = face; return root
def lamp(x, y, z, coll, height=4.4):
    I = iron("Lamp iron", (.012, .015, .014), .34); gl, t, b, new, link = material("Lamp glass"); t.nodes.remove(b); a, c, mx, fr = new("ShaderNodeBsdfTransparent"), new("ShaderNodeBsdfGlossy"), new("ShaderNodeMixShader"), new("ShaderNodeFresnel"); a.inputs[0].default_value = (.90, .91, .87, 1); c.inputs["Roughness"].default_value = .05; fr.inputs[0].default_value = 1.6; link(fr.outputs[0], mx.inputs[0]); link(a.outputs[0], mx.inputs[1]); link(c.outputs[0], mx.inputs[2]); link(mx.outputs[0], next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    wh, t, b, new, link = material("Lamp mantle"); b.inputs["Base Color"].default_value = (.8, .78, .7, 1); root = bpy.data.objects.new("Lamp", None); coll.objects.link(root); bm = bmesh.new()
    P = [(0, .17), (.05, .17), (.07, .14), (.45, .125), (.50, .145), (.54, .145), (.58, .10), (.95, .085), (1.0, .10), (1.04, .10), (1.08, .062), (height - .75, .045), (height - .70, .066), (height - .66, .066), (height - .62, .040), (height - .48, .035)]
    _tube(bm, [(0, 0, h) for h, _ in P], [r for _, r in P], 24); _tube(bm, [(-.36, 0, height - .95), (.36, 0, height - .95)], .014); [_tube(bm, [(s * .36, 0, height - .95), (s * .385, 0, height - .95)], .026) for s in (-1, 1)]
    lo, hi, z0, z1 = .125, .20, height - .46, height - .02; cor = lambda r, h: [(r * math.cos(k * math.pi / 3), r * math.sin(k * math.pi / 3), h) for k in range(6)]; A, B = cor(lo, z0), cor(hi, z1)
    for k in range(6): _tube(bm, [A[k], B[k]], .009, 8); _tube(bm, [A[k], A[(k + 1) % 6]], .011, 8); _tube(bm, [B[k], B[(k + 1) % 6]], .013, 8)
    _tube(bm, [(0, 0, h) for h in (z0 - .03, z0 + .005)], [.04, .125], 6); _tube(bm, [(0, 0, h) for h in (z1, z1 + .10, z1 + .16, z1 + .19, z1 + .25, z1 + .30)], [.235, .13, .075, .085, .03, .012], 24)
    _obj("Lamp post", bm, [I], coll, .003).parent = root; bm = bmesh.new()
    for k in range(6): j = (k + 1) % 6; bm.faces.new([bm.verts.new(Vector(p) * 1) for p in (A[k], A[j], B[j], B[k])])
    _obj("Lamp panes", bm, [gl], coll).parent = root; bm = bmesh.new(); _tube(bm, [(0, 0, h) for h in (z0, z0 + .10, z0 + .14, z0 + .22, z0 + .27)], [.02, .02, .038, .040, .012], 16); _obj("Lamp mantle", bm, [wh], coll).parent = root; root.location = (x, y, z); root.rotation_euler.z = .3; return root
