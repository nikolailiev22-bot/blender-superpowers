"""Add a worn slatted park bench or an old street lamp at true size, for scale and life in an eye-level still.

Rerunning with the same name replaces only that set. Metres. The bench is 1.8 m long; `turn` is where the sitter looks.
Usage:
  blender -b f.blend -P park_props.py -- --kind bench --at -2.6 1.2 --turn -60 [--name "Bench"] [--save out.blend]
  blender -b f.blend -P park_props.py -- --kind lamp --at 4.9 3.4 [--height 4.4]
  blender -b f.blend -P park_props.py -- --name Bench --remove
  MCP: import park_props as pp; print(pp.run(kind="bench", at=(-2.6, 1.2), turn=-60))
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402
import _env_common as env  # noqa: E402
import _ground_lib as lib  # noqa: E402

TOOL = "park_props"


def run(kind="bench", at=(0, 0), turn=0.0, height=4.4, seed=4, name=None, remove=False):
    bx.object_mode()
    if kind not in ("bench", "lamp"):
        raise ValueError("kind must be bench or lamp")
    name = name or kind.capitalize()
    if remove:
        return {"ok": True, "removed": env.clear(TOOL, name)}
    if not 2.5 <= height <= 9:
        raise ValueError("lamp height goes from 2.5 to 9 m")
    spots = env.points(at)
    if not math.isfinite(turn) or seed < 0:
        raise ValueError("turn must be finite and seed non-negative")
    env.clear(TOOL, name)
    old, made, coll = env.before(), [], bpy.context.scene.collection
    for i, (x, y) in enumerate(spots):
        ob = lib.bench(x, y, math.radians(turn), coll, seed + i) if kind == "bench" else lib.lamp(x, y, 0, coll, height)
        ob.name, ob["kind"] = name if i == 0 else f"{name} {i + 1}", kind
        made.append(ob)
    env.adopt(old, TOOL, name)
    return {"ok": True, "made": [o.name for o in made], "next": "run park_ground after this: it seats them and wears the grass at the bench"}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--kind", default="bench", choices=("bench", "lamp"))
    p.add_argument("--at", type=float, nargs="+", default=(0, 0), help="X Y [X Y ...], metres")
    p.add_argument("--turn", type=float, default=0.0, help="bench: direction the sitter looks, degrees from +X")
    p.add_argument("--height", type=float, default=4.4, help="lamp height, metres")
    p.add_argument("--seed", type=int, default=4)
    p.add_argument("--name", default=None)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
