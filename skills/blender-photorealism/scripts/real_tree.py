"""Grow realistic broadleaf trees or shrubs with real leaves, limbs, bark, roots and moss, for eye-level Cycles stills.

Species: linden, oak, birch, hazel. Give several positions for a row, park or hedge: `variants` different plants are grown
and reused with other turns and sizes. Rerunning with the same name replaces only that set. Metres, Z up.
Usage:
  blender -b f.blend -P real_tree.py -- --species linden --at -6 5 [--seed 2] [--height 13] [--width 9.5]
      [--season summer] [--detail 1] [--variants 1] [--name "Linden"] [--save out.blend]
  blender -b f.blend -P real_tree.py -- --shrub --at 0 0 1.4 0 2.8 0 --variants 3 --name "Hedge"
  blender -b f.blend -P real_tree.py -- --name "Hedge" --remove
  MCP: import real_tree as rt; print(rt.run(species="birch", at=(8, 8), seed=5))
"""
import math
import os
import random
import sys

import bpy

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402
import _env_common as env  # noqa: E402
import _tree_lib as lib  # noqa: E402

TOOL = "real_tree"
SIZE = {"linden": (12.0, 9.0), "oak": (13.0, 13.0), "birch": (14.0, 6.5), "hazel": (1.6, 2.0)}


def run(species=None, at=(0, 0), seed=0, height=None, width=None, season="summer", detail=1.0, variants=1, shrub=False,
        name=None, remove=False):
    bx.object_mode()
    species = species or ("hazel" if shrub else "linden")
    shrub = shrub or species == "hazel"
    name = name or ("Shrub" if shrub else species.capitalize())
    if remove:
        return {"ok": True, "removed": env.clear(TOOL, name)}
    if species not in lib.SPECIES or season not in ("spring", "summer", "autumn", "winter"):
        raise ValueError(f"species: {', '.join(lib.SPECIES)}. season: spring, summer, autumn, winter")
    default_size = SIZE["hazel"] if shrub else SIZE[species]
    spots = env.points(at)
    tall = default_size[0] if height is None else height
    wide = default_size[1] if width is None else width
    if not 1 <= variants <= 12 or seed < 0:
        raise ValueError("need 1-12 variants and a seed of 0 or more")
    if shrub and not (0.3 <= tall <= 6 and 0.3 <= wide <= 8) or not shrub and not (2 <= tall <= 40 and 1 <= wide <= 30):
        raise ValueError("shrubs: height 0.3-6, width 0.3-8 m. Trees: height 2-40, width 1-30 m")
    if not 0.2 <= detail <= 2:
        raise ValueError("detail goes from 0.2 to 2")
    env.clear(TOOL, name)
    old, made, first = env.before(), [], []
    luck = random.Random(seed + 41)
    for i in range(min(variants, len(spots))):
        make = lib.make_shrub if shrub else lib.make_tree
        first.append(make(name if i == 0 else f"{name} {i + 1}", seed + i, tall, wide, species=species, season=season, detail=detail))
    for i, (x, y) in enumerate(spots):
        ob = first[i] if i < len(first) else first[i % len(first)].copy()
        if i >= len(first):
            ob.name = f"{name} {i + 1}"
            bpy.context.scene.collection.objects.link(ob)
        if len(spots) > 1:                                     # no two alike, none leaning the same way
            k = luck.uniform(0.92, 1.08)
            ob.scale = (k * luck.uniform(0.95, 1.05), k * luck.uniform(0.95, 1.05), k)
            ob.rotation_euler = (luck.uniform(-0.03, 0.03), luck.uniform(-0.03, 0.03), luck.uniform(0, 2 * math.pi))
        ob.location = (x, y, 0)
        girth = 0.05 if shrub else lib.SPECIES[species]["girth"] * tall
        ob["kind"], ob["trunk_radius"], ob["crown_radius"] = "shrub" if shrub else "tree", 1.25 * girth, 0.46 * wide
        made.append(ob)
    env.adopt(old, TOOL, name)
    return {"ok": True, "plants": [o.name for o in made], "grown": len(first), "leaves_each": first[0]["leaves"],
            "vertices_each": len(first[0].data.vertices),
            "next": "run park_ground after placing trees: it seats them and grows grass, soil and leaves round the roots"}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--species", default=None, choices=tuple(lib.SPECIES), help="linden, or hazel with --shrub, when omitted")
    p.add_argument("--at", type=float, nargs="+", default=(0, 0), help="X Y [X Y ...] trunk positions, metres")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--height", type=float, default=None, help="metres")
    p.add_argument("--width", type=float, default=None, help="crown width, metres")
    p.add_argument("--season", default="summer", choices=("spring", "summer", "autumn", "winter"))
    p.add_argument("--detail", type=float, default=1.0, help="0.2-2: leaf and wood density. 0.7 for far trees")
    p.add_argument("--variants", type=int, default=1, help="different plants to grow, 1-12, reused over all positions")
    p.add_argument("--shrub", action="store_true", help="many-stemmed bush instead of a tree")
    p.add_argument("--name", default=None)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    bx.cli(run, p)
