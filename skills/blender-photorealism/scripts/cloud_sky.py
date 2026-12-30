"""Add cumulus, a cloud bank at the horizon, high thin cloud and distance haze to the sky that a scene already has.

Clouds are a real 3D field, lit and self-shadowed from the scene's sun lamp, computed once into sky images. They add no
render noise and show in reflections. The camera's own view gets a sharp image, so rerun after turning the camera.
Haze is a shallow layer of air with absorption and glow only, coloured from the scene's own horizon. Set the sun and
sky first, for example with blender-weather-fx. An HDRI, if given, replaces the clear sky for light, reflections and
backdrop: turned to the sun lamp, matched in brightness, its own sun and skyline taken out. --hdri sunset uses the
CC0 coastal sunset that ships with Blender. Takes about 20-60 s for a full HD view.
Usage:
  blender -b f.blend -P cloud_sky.py -- [--cover 0.25] [--bank 0.6] [--bank-height 5] [--veil 0.4] [--softness 0.5]
      [--hdri sky.exr] [--hdri-rotation DEG] [--hdri-floor 15] [--visibility 12000] [--haze-top 120] [--detail 1] [--seed 0] [--save out.blend]
  blender -b f.blend -P cloud_sky.py -- --remove
  MCP: import cloud_sky as cs; print(cs.run(cover=0.25, bank=0.6))
"""
import json
import math
import os
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402
import _cloud_field as field  # noqa: E402

KEY, NODE = "cloud_sky", "CS_clouds"


def _sun(scene):
    """Direction to the brightest sun lamp and its light in W/m2 per channel."""
    lamps = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "SUN" and not o.hide_render]
    if not lamps:
        return None, None
    lamp = max(lamps, key=lambda o: o.data.energy)
    way = (lamp.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
    exposure = 2 ** getattr(lamp.data, "exposure", 0.0)
    return way, [lamp.data.energy * exposure * c for c in lamp.data.color]


def _image(name, picture):
    h, w = picture.shape[:2]
    image = bx.tag(bpy.data.images.new(name, w, h, alpha=False, float_buffer=True), KEY)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(np.dstack([picture, np.ones((h, w, 1), np.float32)]).astype(np.float32).ravel())
    image.pack()
    return image


def _view(scene):
    """Compass angle, elevation range and width in degrees that cover the camera frame, with the pixels it needs."""
    cam = scene.camera
    if not cam or cam.type != "CAMERA" or cam.data.type != "PERSP":
        return None
    turn = cam.matrix_world.to_3x3()
    corners = [(turn @ v).normalized() for v in cam.data.view_frame(scene=scene)]
    ahead = turn @ Vector((0, 0, -1))
    if Vector((ahead.x, ahead.y)).length < 0.3:
        return None                                              # looking steeply up or down: the panorama has to do
    middle = math.atan2(ahead.y, ahead.x)
    side = [math.remainder(math.atan2(v.y, v.x) - middle, 2 * math.pi) for v in corners]
    high = max([math.asin(v.z) for v in corners] + [math.asin(ahead.normalized().z)])
    wide = max(side) - min(side)
    if wide > 2.4 or high < 0:
        return None
    pixels = scene.render.resolution_x * scene.render.resolution_percentage / 100 / wide
    margin = 0.06 * wide + 0.02
    return middle + (max(side) + min(side)) / 2, wide + 2 * margin, min(high + margin, 1.3), pixels


def _paint(way, cover, bank, top, veil, softness, seed, view, detail):
    """Cloud pictures for the whole sky and for the camera's own view."""
    sun = tuple(way)
    sky = field.Field(sun, cover, bank, top, softness, seed) if cover or bank else None

    def look(az, el, step):
        out = sky.picture(az, el, sun, 60000.0, step) if sky else np.zeros((*np.broadcast(az, el).shape, 3), np.float32)
        return field.over(out, field.veil(az, el, sun, veil, seed)) if veil else out
    w, h = 2048, 224                                             # rows are denser near the horizon
    az = (np.arange(w) + 0.5) / w * 2 * math.pi - math.pi
    el = ((np.arange(h) + 0.5) / h) ** 2 * math.pi / 2
    images = [_image("Clouds all round", look(az[None], el[:, None], 0.012))]
    if view:
        middle, wide, high, pixels = view
        w = int(min(max(wide * pixels * detail, 256), 4096))
        h = max(int(w * high / wide), 16)
        az, el = middle + ((np.arange(w) + 0.5) / w - 0.5) * wide, (np.arange(h) + 0.5) / h * high
        out = np.concatenate([look(az[None], part[:, None], 0.0045) for part in np.array_split(el, max(1, w * h // 400000))])
        for axis in (0, 1):                                      # evens out the sampling speckle at cloud edges
            pad = np.pad(out, [(1, 1) if a == axis else (0, 0) for a in range(3)], mode="edge")
            out = 0.5 * out + 0.25 * (np.take(pad, range(2, pad.shape[axis]), axis) + np.take(pad, range(pad.shape[axis] - 2), axis))
        images.append(_image("Clouds in view", out))
    return images


def _hdri(path, turn, floor, way, clear):
    """A photographed sky as a picture by compass angle and elevation, ready to sit behind the clouds.

    `clear` is the scene's own sky as an equirectangular picture, used for brightness and for the lowest degrees."""
    known = set(bpy.data.images)
    source = bpy.data.images.load(path)
    try:
        w, h = source.size
        if not w or w != 2 * h or not source.is_float:
            raise ValueError("the HDRI must be a 2:1 equirectangular EXR or HDR file")
        px = np.empty(w * h * source.channels, np.float32)
        source.pixels.foreach_get(px)
    finally:
        if source not in known:
            bpy.data.images.remove(source)
    px = np.nan_to_num(px.reshape(h, w, -1)[h // 2:, ::-1, :3])       # upper half, compass angle rising to the right
    weigh = np.array((0.2126, 0.7152, 0.0722), np.float32)
    rows = px.shape[0]
    el = (np.arange(rows) + 0.5) / rows * 90
    col = int((px @ weigh * (el[:, None] < 80)).max(0).argmax())
    row = int((px[:, col] @ weigh).argmax())
    want = math.degrees(math.atan2(way.y, way.x)) if turn is None else math.degrees((col + 0.5) / w * 2 * math.pi - math.pi) + turn
    px = np.roll(px, round((want + 180) / 360 * w - 0.5) - col, 1)
    centre = round((want + 180) / 360 * w - 0.5) % w
    # The lamp is the sun, so cap the photographed disc at the glow about 5 degrees away from it.
    az = (np.arange(w) - centre + w / 2) % w - w / 2
    gap = np.hypot(az[None] * 360 / w * np.cos(np.radians(el))[:, None], el[:, None] - el[row])
    light = px @ weigh
    cap = float(np.quantile(light[(gap > 4.5) & (gap < 6) & (el[:, None] > 2)], 0.8))
    px *= np.minimum(1, cap / np.maximum(light, 1e-6))[..., None]
    # Trees and houses are darker than the same height on the other side of the sun. Take that side instead.
    other = px[:, (2 * centre - np.arange(w)) % w]
    a, b = px @ weigh, other @ weigh
    use = (np.clip((0.90 - a / np.maximum(b, 1e-6)) / 0.1, 0, 1) * np.clip((35 - el[:, None]) / 5, 0, 1))[..., None]
    px = px * (1 - use) + other * use
    # The scene's sky, sampled at the same directions.
    ch, cw = clear.shape[:2]
    base = clear[ch // 2:, ::-1][np.minimum((np.arange(rows) * (ch // 2) / rows).astype(int), ch // 2 - 1)]
    base = base[:, (np.arange(w) * cw / w).astype(int)]
    if floor > 0:
        # Near the horizon keep the photo's colour at the floor height and add the clear sky's change below it.
        at = int(min(np.searchsorted(el, floor), rows - 1))
        band = px[at:at + max(rows // 45, 1)].mean(0)
        soft = np.fft.irfft(np.fft.rfft(band, axis=0) * np.exp(-(np.arange(w // 2 + 1) / 12.0) ** 2)[:, None], n=w, axis=0)
        # Half of the clear sky's reddening: the photo's band already holds part of it.
        fall = base / np.maximum(base[at][None], 1e-6)
        grey = (fall @ weigh)[..., None]
        low = np.maximum(soft, 0)[None] * np.sqrt(np.maximum(fall * grey, 0))
        t = np.clip((el - floor * 0.6) / max(floor * 0.8, 1e-3), 0, 1)
        t = (t * t * (3 - 2 * t))[:, None, None]
        px = px * t + low * (1 - t)
    area = np.cos(np.radians(el)) * np.sin(np.radians(el))
    px *= float(((base @ weigh).mean(1) * area).sum() / max(((px @ weigh).mean(1) * area).sum(), 1e-9))
    mean = (px.mean(1) * np.cos(np.radians(el))[:, None]).sum(0) / np.cos(np.radians(el)).sum()
    return px, [float(v) for v in mean], os.path.basename(path)


def _clouds(images, view, light, ambient, strength, photo=None):
    ng = bx.tag(bpy.data.node_groups.new("Clouds", "ShaderNodeTree"), KEY)
    ng.interface.new_socket("Color", in_out="INPUT", socket_type="NodeSocketColor")
    ng.interface.new_socket("Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    new, link = ng.nodes.new, ng.links.new

    def put(s, v):
        if isinstance(v, bpy.types.NodeSocket):
            link(v, s)
        else:
            s.default_value = v

    def math_(op, a, b=0.0, c=0.0, clamp=False):
        n = new("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        for s, v in zip(n.inputs, (a, b, c)):
            put(s, v)
        return n.outputs[0]

    def vector(op, a, b=None, scale=None):
        n = new("ShaderNodeVectorMath")
        n.operation = op
        put(n.inputs[0], a)
        if b is not None:
            put(n.inputs[1], b)
        if scale is not None:
            put(n.inputs["Scale"], scale)
        return n.outputs["Value"] if op == "DOT_PRODUCT" else n.outputs[0]

    def picture(image, u, v, smooth="Linear"):
        n, at = new("ShaderNodeTexImage"), new("ShaderNodeCombineXYZ")
        n.image, n.extension, n.interpolation = image, "REPEAT", smooth
        half = 0.5 / image.size[1]
        put(at.inputs[0], u)
        put(at.inputs[1], math_("MINIMUM", math_("MAXIMUM", v, half), 1 - half))
        link(at.outputs[0], n.inputs["Vector"])
        return n.outputs["Color"]
    where = new("ShaderNodeTexCoord").outputs["Generated"]
    dx, dy = (vector("DOT_PRODUCT", where, axis) for axis in ((1, 0, 0), (0, 1, 0)))
    height = math_("ARCSINE", math_("MINIMUM", math_("MAXIMUM", vector("DOT_PRODUCT", where, (0, 0, 1)), -1.0), 1.0))
    up = math_("GREATER_THAN", height, 0.0)
    turn = math_("MULTIPLY_ADD", math_("ARCTAN2", dy, dx), 0.5 / math.pi, 0.5)
    found = picture(images[0], turn,
                    math_("SQRT", math_("MULTIPLY", math_("MAXIMUM", height, 0.0), 2 / math.pi)))
    if view:
        middle, wide, high, _ = view
        c, s = math.cos(middle), math.sin(middle)                # turned so the seam of the angle lies behind the camera
        side = math_("ARCTAN2", vector("DOT_PRODUCT", where, (-s, c, 0)), vector("DOT_PRODUCT", where, (c, s, 0)))
        u, v = math_("MULTIPLY_ADD", side, 1 / wide, 0.5), math_("DIVIDE", height, high)
        edge = math_("MINIMUM", math_("MINIMUM", u, math_("SUBTRACT", 1.0, u)), math_("SUBTRACT", 1.0, v))
        blend = new("ShaderNodeMix")
        blend.data_type = "RGBA"
        put(blend.inputs[0], math_("MULTIPLY", edge, 50.0, clamp=True))
        put(blend.inputs[6], found)
        put(blend.inputs[7], picture(images[1], u, v))
        found = blend.outputs[2]
    part = new("ShaderNodeSeparateColor")
    put(part.inputs[0], vector("SCALE", found, scale=up))
    # Cloud light is absolute, so undo the background's own multiplier.
    lit = vector("SCALE", [x / strength for x in light], scale=part.outputs[0])
    grey = vector("SCALE", [x / strength for x in ambient], scale=part.outputs[1])
    sky = new("NodeGroupInput").outputs[0]
    if photo:
        sky = vector("SCALE", picture(photo, turn, math_("MULTIPLY", math_("MAXIMUM", height, 0.0), 2 / math.pi), "Cubic"), scale=1 / strength)
    clear = vector("SCALE", sky, scale=math_("SUBTRACT", 1.0, part.outputs[2]))
    link(vector("ADD", vector("ADD", clear, grey), lit), new("NodeGroupOutput").inputs[0])
    return ng


def _probe(scene, whole=False):
    """Average light of the sky just above the horizon ahead of the camera, or of the whole upper sky.

    Renders the world alone at a few pixels in a temporary scene."""
    cam = scene.camera
    ahead = cam.matrix_world.to_3x3() @ Vector((0, 0, -1)) if cam else Vector((0, 1, 0))
    ahead = Vector((ahead.x, ahead.y, 0))
    ahead = ahead.normalized() if ahead.length > 1e-3 else Vector((0, 1, 0))
    probe = bpy.data.scenes.new("CS_probe")
    data = bpy.data.cameras.new("CS_probe")
    eye = bpy.data.objects.new("CS_probe", data)
    path = os.path.join(tempfile.mkdtemp(prefix="cloud_sky_"), "probe.exr")
    r = probe.render
    try:
        probe.collection.objects.link(eye)
        probe.camera, probe.world = eye, scene.world
        r.engine, r.resolution_percentage = "CYCLES", 100
        if whole:
            data.type, data.panorama_type = "PANO", "EQUIRECTANGULAR"
            # Turned so the picture's middle looks along +X, as Blender maps an environment image.
            eye.rotation_euler, r.resolution_x, r.resolution_y = (math.pi / 2, 0, -math.pi / 2), 256, 128
        else:
            data.angle = cam.data.angle if cam and cam.type == "CAMERA" and cam.data.type == "PERSP" else 0.8
            eye.rotation_euler = (ahead + Vector((0, 0, 0.018))).to_track_quat("-Z", "Y").to_euler()
            r.resolution_x, r.resolution_y = 96, 2
        r.image_settings.file_format, r.image_settings.color_depth = "OPEN_EXR", "32"
        r.filepath, r.use_compositing = path, False
        probe.cycles.samples, probe.cycles.device, probe.cycles.use_denoising = 16, "CPU", False
        r.threads_mode, r.threads = scene.render.threads_mode, scene.render.threads
        bpy.ops.render.render(write_still=True, scene=probe.name)
        image = bpy.data.images.load(path)
        px = np.array(image.pixels[:]).reshape(r.resolution_y, r.resolution_x, -1)[..., :3]
        bpy.data.images.remove(image)
    finally:
        bpy.data.scenes.remove(probe)
        bpy.data.objects.remove(eye, do_unlink=True)
        bpy.data.cameras.remove(data)
        if os.path.exists(path):
            os.remove(path)
        os.rmdir(os.path.dirname(path))
    if whole:                                                    # image rows run from straight down to straight up
        up = np.cos((np.arange(64) + 0.5) / 128 * math.pi)
        return px, [float(v) for v in (px[64:].mean(1) * up[:, None]).sum(0) / up.sum()]
    return [float(v) for v in px.mean((0, 1))]


def _haze(scene, color, visibility, top):
    loss = 3.912 / visibility                                     # Koschmieder: 2% contrast left at the visibility distance
    mat = bx.tag(bpy.data.materials.new("Sea air"), KEY)
    tree = mat.node_tree
    tree.nodes.clear()
    new, link = tree.nodes.new, tree.links.new
    fade, shine, both = new("ShaderNodeVolumeAbsorption"), new("ShaderNodeEmission"), new("ShaderNodeAddShader")
    fade.inputs["Color"].default_value, fade.inputs["Density"].default_value = (0, 0, 0, 1), loss
    peak = max(max(color), 1e-6)
    shine.inputs["Color"].default_value, shine.inputs["Strength"].default_value = (*[c / peak for c in color], 1), peak * loss
    link(fade.outputs[0], both.inputs[0])
    link(shine.outputs[0], both.inputs[1])
    link(both.outputs[0], new("ShaderNodeOutputMaterial").inputs["Volume"])
    mesh = bpy.data.meshes.new("Sea air")
    r, lo, n = 24000.0, -30.0, 96                                 # round, so no corner reaches past the camera's clip distance
    ring = [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    mesh.from_pydata([(*p, z) for z in (lo, top) for p in ring], [],
                     [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [(k, (k + 1) % n, (k + 1) % n + n, k + n) for k in range(n)])
    mesh.materials.append(mat)
    ob = bx.tag(bpy.data.objects.new("Sea air", mesh), KEY)
    ob.display_type = "BOUNDS"
    scene.collection.objects.link(ob)


def _unwire(world):
    """Take the cloud nodes out again and restore the sky's own links and values."""
    tree = world.node_tree
    for name, src in json.loads(world.get(KEY, "{}")).items():
        node, back = tree.nodes.get(NODE + name), tree.nodes.get(name)
        if node:
            tree.nodes.remove(node)
        if back and "node" in src and src["node"] in tree.nodes:
            tree.links.new(bx.output_socket(tree.nodes[src["node"]], src["out"]), back.inputs["Color"])
    if KEY in world:
        del world[KEY]
    for pool in (bpy.data.node_groups, bpy.data.images):
        for item in list(pool):
            if bx.owns(item, KEY) and not item.users:
                pool.remove(item)


def run(cover=0.25, bank=0.6, bank_height=5.0, veil=0.4, softness=0.5, hdri=None, hdri_rotation=None,
        hdri_floor=15.0, visibility=12000.0, haze_top=120.0, detail=1.0, seed=0,
        remove=False):
    scene = bpy.context.scene
    bpy.context.view_layer.update()                              # a sun placed a moment ago has no matrix yet
    world = scene.world
    if world is None or world.node_tree is None:
        raise ValueError("the scene has no world shader. Set up the sky first")
    values = [cover, bank, bank_height, veil, softness, visibility, haze_top, detail, hdri_floor, hdri_rotation or 0]
    if not all(math.isfinite(v) for v in values) or not all(0 <= v <= 1 for v in (cover, bank, veil, softness)):
        raise ValueError("cover, bank, veil and softness are shares from 0 to 1")
    if not 1 <= bank_height <= 20 or not (visibility == 0 or 200 <= visibility <= 200000) or not 20 <= haze_top <= 3000:
        raise ValueError("need bank height 1-20 degrees, visibility 200-200000 m or 0 for none, haze top 20-3000 m")
    if not 0.1 <= detail <= 2 or seed < 0 or not 0 <= hdri_floor <= 45:
        raise ValueError("need detail 0.1-2, a seed of 0 or more and an HDRI floor of 0-45 degrees")
    if abs(scene.unit_settings.scale_length - 1) > 1e-6:
        raise ValueError("needs a scene where 1 unit is 1 metre")
    painted = bool(cover or bank or veil or hdri)
    way, light = _sun(scene)
    if not remove and painted and (way is None or way.z <= 0):
        raise ValueError("no sun lamp above the horizon to light the clouds. Add one that matches the sky")
    backs = [n for n in world.node_tree.nodes if n.type == "BACKGROUND"]
    if not remove and painted and not backs:
        raise ValueError("the world has no Background node at its top level to paint clouds into")
    if hdri and not remove:                                      # checked before the old sky is taken down
        if hdri in ("sunset", "sunrise"):
            hdri = os.path.join(bpy.utils.system_resource("DATAFILES"), "studiolights", "world", hdri + ".exr")
        hdri = os.path.abspath(bpy.path.abspath(hdri))
        if not os.path.isfile(hdri):
            raise ValueError(f"HDRI not found: {hdri}")
    _unwire(world)
    bx.clear_generated(KEY)
    if remove:
        return {"ok": True, "removed": True}
    result, warnings = {"ok": True}, []
    if painted:
        tree, record = world.node_tree, {}
        view = _view(scene)
        clear, ambient = _probe(scene, whole=True)
        photo = None
        if hdri:
            px, ambient, name = _hdri(hdri, hdri_rotation, hdri_floor, way, clear)
            photo = _image("Photographed sky", px)
            result["hdri"] = {"file": name, "size": list(photo.size), "mean_color": [round(v, 3) for v in ambient]}
        images = _paint(way, cover, bank, bank_height, veil, softness, seed, view, detail)
        for back in backs:
            power = back.inputs["Strength"]
            if power.is_linked:
                warnings.append(f"{back.name}: strength is driven by a node, so cloud brightness may be off")
            power = 1.0 if power.is_linked else power.default_value
            if power <= 0:
                continue
            s = back.inputs["Color"]
            node = tree.nodes.new("ShaderNodeGroup")
            node.name, node.node_tree = NODE + back.name, _clouds(images, view, light, ambient, power, photo)
            node.location = (back.location.x - 200, back.location.y)
            if s.is_linked:
                src = s.links[0].from_socket
                record[back.name] = {"node": src.node.name, "out": src.identifier}
                tree.links.new(src, node.inputs[0])
            else:
                record[back.name] = {}
                node.inputs[0].default_value = s.default_value
            tree.links.new(node.outputs[0], s)
        world[KEY] = json.dumps(record)
        result.update(backgrounds=sorted(record), images=[[i.name, *i.size] for i in images],
                      sun_elevation=round(math.degrees(math.asin(min(way.z, 1))), 1))
        if view is None:
            warnings.append("no usable perspective camera: only the coarse all-round clouds were made")
    if visibility:
        color = _probe(scene)
        _haze(scene, color, visibility, haze_top)
        result["haze"] = {"visibility_m": visibility, "color": [round(c, 4) for c in color]}
        cam = scene.camera
        if cam and cam.matrix_world.translation.z > haze_top:
            warnings.append("the camera is above the haze layer: raise --haze-top")
        if cam and cam.type == "CAMERA" and cam.data.clip_end < 30000:
            warnings.append(f"camera clip_end is {cam.data.clip_end:g} m. Use 30000 so sea and haze reach the horizon")
    if warnings:
        result["warnings"] = warnings
    return result


if __name__ == "__main__":
    p = bx.parser(__doc__)
    for flag, default, text in (("cover", 0.25, "nearby cumulus overhead, 0-1"), ("bank", 0.6, "cumulus along the horizon, 0-1"),
                                ("bank-height", 5.0, "tallest tops, degrees above the horizon"),
                                ("veil", 0.4, "high thin streaked cloud, 0-1"), ("softness", 0.5, "cloud edge softness, 0-1"),
                                ("visibility", 12000.0, "metres. 40000 crisp, 12000 light marine haze, 5000 hazy, 0 none"),
                                ("haze-top", 120.0, "height of the hazy layer, metres. Lower keeps the clouds clear"),
                                ("detail", 1.0, "cloud image pixels per render pixel. 0.4 for drafts")):
        p.add_argument(f"--{flag}", type=float, default=default, help=text)
    p.add_argument("--hdri", default=None, help="equirectangular EXR or HDR, or sunset / sunrise for Blender's own CC0 files")
    p.add_argument("--hdri-rotation", type=float, default=None, help="degrees (default: turn its sun to the sun lamp)")
    p.add_argument("--hdri-floor", type=float, default=15.0, help="below this elevation use a clean horizon in the photo's colours. 0 keeps the photo")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
