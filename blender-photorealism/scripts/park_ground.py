"""Lay the ground of an eye-level park or street still: lawn of real blades, clover, daisies, leaves, gravel path, paving, road.

Run it last, after real_tree, terrace, park_props and the camera. It fills only what the scene camera sees, thinner with
distance, seats those trees, benches and lamps on the soil, wears the grass at benches, and stains paving under
downspouts. The street runs along X: house fronts stand 10.2 m behind the lawn. Rerun it after moving the camera. Metres.
Usage:
  blender -b f.blend -P park_ground.py -- [--path 2 -14 1.6 -4 3.6 6 2.5 17.4] [--path-width 1.7] [--lawn-end 17.4]
      [--no-street] [--eye 1.6] [--seed 3] [--save out.blend]
  blender -b f.blend -P park_ground.py -- --remove
  MCP: import park_ground as pg; print(pg.run(path=(2, -14, 1.6, -4, 3.6, 6, 2.5, 17.4), eye=1.6))
"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402
import _env_common as env  # noqa: E402
import _ground_lib as lib  # noqa: E402

TOOL = "park_ground"


def run(path=None, path_width=1.7, lawn_end=None, street=True, eye=None, seed=3, remove=False):
    bx.object_mode()
    scene = bpy.context.scene
    if remove:
        return {"ok": True, "removed": env.clear(TOOL, "Ground")}
    if abs(scene.unit_settings.scale_length - 1) > 1e-6:
        raise ValueError("needs a scene where 1 unit is 1 metre")
    cam = scene.camera
    if cam is None or cam.type != "CAMERA" or cam.data.type != "PERSP":
        raise ValueError("needs a perspective scene camera: grass is laid only where it looks")
    if lawn_end is not None and not math.isfinite(lawn_end):
        raise ValueError("--lawn-end must be finite")
    line = env.points(path, "path") if path else []
    if not 0.6 <= path_width <= 6 or len(line) == 1 or seed < 0 or (eye is not None and not 0.05 <= eye <= 30):
        raise ValueError("path width 0.6-6 m, path of two or more points, eye 0.05-30 m, seed 0 or more")
    bpy.context.view_layer.update()
    houses = [h for h in env.found("terrace", "house")]
    fronts = [h.matrix_world.translation.y for h in houses if (h.matrix_world.to_3x3() @ Vector((0, -1, 0))).y < -0.99]
    if lawn_end is None:
        lawn_end = min(fronts) - 10.2 if fronts and street else 17.4 if street else cam.matrix_world.translation.y + 85
    look, spot = cam.matrix_world.to_3x3() @ Vector((0, 0, -1)), cam.matrix_world.translation
    if math.hypot(look.x, look.y) < 0.05:
        raise ValueError("the camera looks straight down. Tilt it a little")
    yaw = math.atan2(look.x, look.y)
    frame = cam.data.view_frame(scene=scene)
    half = max(math.atan2(abs(c.x), abs(c.z)) for c in frame) + 0.02
    if abs(math.degrees(half)) > 65:
        raise ValueError("lens too wide: use 14 mm or longer")
    warnings = []
    if street and fronts and any(abs(f - (lawn_end + 10.2)) > 0.05 for f in fronts):
        warnings.append(f"house fronts should stand at Y = {lawn_end + 10.2:.2f}: the pavement ends there")
    env.clear(TOOL, "Ground")
    trees, benches = env.found("real_tree"), env.found("park_props", "bench")
    where = lambda o: (o.matrix_world.translation.x, o.matrix_world.translation.y)  # noqa: E731
    roots = [(*where(t), t["trunk_radius"] * t.scale.x, t["crown_radius"] * t.scale.x) for t in trees]
    seats = [(*where(b), b.matrix_world.to_euler().z) for b in benches]
    spouts, gaps = [], []
    for h in houses if street else ():
        flat = list(h.get("downspouts", ()))
        out = [h.matrix_world @ Vector((x, y, 0)) for x, y in zip(flat[::2], flat[1::2])]
        spouts += [(q.x, q.y) for q in out if abs(q.y - (lawn_end + 10.2)) < 1]
        gaps.append(tuple(sorted((h.matrix_world @ Vector((x, 0, 0))).x for x in h.get("door", (0, 0)))))
    old = env.before()
    lib.lay_street(float(lawn_end), street)
    lib.lay_path(line, path_width)
    lib.X0 = round(spot.x)
    lib.BACK = 16.0 if abs(yaw) + half < math.radians(80) else 80.0
    count = lib.build((spot.x, spot.y, yaw), half, seed, roots, seats, spouts, gaps)
    env.adopt(old, TOOL, "Ground")
    for o in trees + env.found("park_props"):                      # only things these tools made are moved
        x, y = where(o)
        o.location.z += (float(lib.height(x, y)) if y < lawn_end else 0.012) - o.matrix_world.translation.z
    under = float(lib.height(spot.x, spot.y)) if spot.y < lawn_end else 0.012
    if eye is not None:
        if cam.parent:
            warnings.append("camera height not changed: it has a parent")
        else:
            cam.location.z = under + eye
    bpy.context.view_layer.update()
    return {"ok": True, **count, "lawn_end_y": round(lawn_end, 2), "house_front_y": round(lawn_end + 10.2, 2) if street else None,
            "camera_above_ground_m": round(cam.matrix_world.translation.z - under, 3), "seated": len(trees) + len(env.found("park_props")),
            "stained_spouts": len(spouts), "warnings": warnings}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--path", type=float, nargs="+", default=None, help="X Y pairs along the middle of a gravel path")
    p.add_argument("--path-width", type=float, default=1.7, help="metres")
    p.add_argument("--lawn-end", type=float, default=None, help="Y where grass meets pavement. Taken from the terrace when omitted")
    p.add_argument("--no-street", dest="street", action="store_false", help="open meadow without paving and road")
    p.add_argument("--eye", type=float, default=None, help="set the camera this high above the soil, metres")
    p.add_argument("--seed", type=int, default=3)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
