"""Build a row of realistic European town houses: real bricks, cut windows with rooms behind, laid roof tiles, wear.

Each house is STYLE:WIDTH:FLOORS from left to right as seen from the street. Neighbours share a party wall with a zinc
cap and lead flashing. Fronts face -Y before turning. Rerunning with the same name replaces only this row. Metres.
Usage:
  blender -b f.blend -P terrace.py -- --houses plaster:15:3 brick:18:4 plaster:14:4 brick:16:4 --at 0 27.6
      [--seed 11] [--depth 12] [--turn 0] [--name Terrace] [--save out.blend]
  blender -b f.blend -P terrace.py -- --name Terrace --remove
  MCP: import terrace; print(terrace.run(houses=["brick:18:4", "plaster:14:4"], at=(0, 27.6)))
"""
import math
import os
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402
import _env_common as env  # noqa: E402
import _house_lib as lib  # noqa: E402

TOOL = "terrace"


def _read(spec):
    try:
        style, width, floors = str(spec).split(":")
        width, floors = float(width), int(floors)
    except ValueError:
        raise ValueError(f"house {spec!r}: write STYLE:WIDTH:FLOORS, for example brick:18:4") from None
    low = 12 if style == "plaster" else 10
    if style not in ("brick", "plaster") or not low <= width <= 30 or not 2 <= floors <= 6:
        raise ValueError(f"house {spec!r}: style brick (width 10-30 m) or plaster (12-30 m), 2-6 floors")
    return style, width, floors


def run(houses=None, at=(0, 0), seed=11, depth=12.0, turn=0.0, name="Terrace", remove=False):
    bx.object_mode()
    if remove:
        return {"ok": True, "removed": env.clear(TOOL, name)}
    row = [_read(h) for h in (houses or ())]
    if not row or not 8 <= depth <= 20 or seed < 0:
        raise ValueError("need at least one house, depth 8-20 m and a seed of 0 or more")
    (x0, y0), = env.points(at)
    if not math.isfinite(turn) or seed < 0:
        raise ValueError("turn must be finite and seed non-negative")
    env.clear(TOOL, name)
    old, made = env.before(), []
    tell = [dict(style=s, floors=f, depth=depth) for s, _, f in row]
    left = -sum(w for _, w, _ in row) / 2
    place = Matrix.Translation((x0, y0, 0)) @ Matrix.Rotation(math.radians(turn), 4, "Z")
    for i, (style, width, floors) in enumerate(row):
        house = lib.make_building(f"{name} {i + 1} {style}", seed + i, width, depth, floors, style,
                                  party_left=tell[i - 1] if i else None, party_right=tell[i + 1] if i + 1 < len(row) else None)
        house.matrix_world = place @ Matrix.Translation((left + width / 2, 0, 0.012))
        house["kind"], left = "house", left + width
        made.append(house)
    env.adopt(old, TOOL, name)
    return {"ok": True, "houses": [h.name for h in made], "faces": sum(len(c.data.polygons) for h in made for c in h.children),
            "bricks": sum(int(h["bricks"]) for h in made), "length_m": round(sum(w for _, w, _ in row), 2),
            "next": "run park_ground after this: it lays the street in front and stains the paving under the downspouts"}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--houses", nargs="+", default=None, help="STYLE:WIDTH:FLOORS, left to right. brick or plaster")
    p.add_argument("--at", type=float, nargs=2, default=(0, 0), help="X Y of the middle of the row's front line")
    p.add_argument("--seed", type=int, default=11, help="each next house takes the next seed, so entrances differ")
    p.add_argument("--depth", type=float, default=12.0, help="house depth, metres")
    p.add_argument("--turn", type=float, default=0.0, help="degrees about Z")
    p.add_argument("--name", default="Terrace")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
