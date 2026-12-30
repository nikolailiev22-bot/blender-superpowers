"""Bookkeeping shared by real_tree, terrace, park_props and park_ground: what was made, and how to take it back."""
import math
import bpy
import _bpyx as bx

STORES = ("objects", "meshes", "materials", "node_groups", "collections", "curves", "images")


def before():
    return {s: {b.as_pointer() for b in getattr(bpy.data, s)} for s in STORES}


def adopt(old, tool, name):
    """Mark every new data block as this tool's, and the new scene objects as part of the set called `name`."""
    bpy.context.view_layer.update()
    placed = {o.as_pointer() for o in bpy.context.scene.objects}
    for s in STORES:
        for b in getattr(bpy.data, s):
            if b.as_pointer() not in old[s]:
                bx.tag(b, tool)
                if s == "objects" and b.as_pointer() in placed:
                    b["set"] = name


def clear(tool, name):
    """Remove the set, then whatever shared parts nobody uses any more. Returns how many objects went."""
    gone = [o for o in bpy.context.scene.objects if bx.owns(o, tool) and o.get("set") == name]
    for o in gone:
        if len(o.users_scene) > 1:
            raise ValueError(f"{o.name} is in multiple scenes. Make this set local before rebuilding")
        for c in o.children:
            if c not in gone:
                raise ValueError(f"{c.name} hangs on the generated {o.name}. Unparent it before rebuilding")
    for o in gone:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in [c for c in bpy.data.collections if bx.owns(c, tool) and not c.objects and not c.children]:
        bpy.data.collections.remove(c)
    left = True
    while left:
        left = False
        for s in ("meshes", "curves", "node_groups", "collections", "objects", "materials", "images"):
            dead = [b for b in getattr(bpy.data, s) if bx.owns(b, tool) and not b.users]
            for b in dead:
                getattr(bpy.data, s).remove(b)
            left = left or bool(dead)
    return len(gone)


def found(tool, kind=None):
    """Top objects made by one of the tools, wherever the user has moved them."""
    bpy.context.view_layer.update()
    return [o for o in bpy.context.scene.objects if bx.owns(o, tool) and not o.parent and (kind is None or o.get("kind") == kind)]


def points(flat, what="at"):
    flat = [float(v) for v in (flat or ())]
    if not flat or len(flat) % 2 or not all(map(math.isfinite, flat)):
        raise ValueError(f"{what} needs X Y pairs in metres")
    return list(zip(flat[::2], flat[1::2]))
