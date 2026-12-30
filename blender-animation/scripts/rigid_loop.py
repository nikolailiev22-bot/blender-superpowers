"""Create one cyclic action on a free, unanimated mesh or empty. Supply either
a world-space spin axis for one full turn or a world-space travel vector for
an eased round trip. An optional fixed world pivot may be off the mesh.
"""
import math
import os
import sys

import bpy
from mathutils import Quaternion, Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402


def _vector(value, flag):
    if len(value) != 3 or not all(map(math.isfinite, Vector(value))):
        raise ValueError(f"{flag} needs three finite coordinates")
    return Vector(value)


def _key(bag, path, frames, values, travel=None):
    for i, channel in enumerate(zip(*values)):
        curve = bag.fcurves.new(path, index=i)
        points = curve.keyframe_points
        points.add(len(frames))
        for point, frame, value in zip(points, frames, channel):
            point.co = frame, value
            point.interpolation = 'LINEAR'
        if travel is not None:
            # Cubic Hermite segments give the carriage zero velocity at each stop.
            n = len(frames) - 1
            dx = (frames[-1] - frames[0]) / (3 * n)
            for k, point in enumerate(points):
                dy = travel[i] * math.pi * math.sin(math.tau * k / n) / (3 * n)
                point.interpolation = 'BEZIER'
                point.handle_left_type = point.handle_right_type = 'FREE'
                point.handle_left = frames[k] - dx, channel[k] - dy
                point.handle_right = frames[k] + dx, channel[k] + dy
        curve.update()
        if len(points) != len(frames) or any(abs(p.co.x - f) > .05 * (frames[1] - frames[0])
                                             for p, f in zip(points, frames)):
            raise ValueError("insufficient key precision, move the start nearer frame 1 or lengthen the period")
        curve.modifiers.new(type='CYCLES')


def run(object=None, seconds=None, axis=None, pivot=None, travel=None, start=None):
    if (axis is None) == (travel is None) or (pivot is not None and axis is None):
        raise ValueError("choose --axis [--pivot] or --travel")
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    start = scene.frame_start if start is None else start
    if not seconds or not math.isfinite(seconds) or seconds * fps < 2:
        raise ValueError("--seconds must span at least two frames at scene fps")
    end = start + seconds * fps
    if not -1048574 <= start < end <= 1048574:
        raise ValueError("loop outside Blender's frame range")

    bpy.context.view_layer.update()
    ob = bx.resolve_object(object)
    if (ob.type not in {'MESH', 'EMPTY'} or ob.mode != 'OBJECT' or ob.library or ob.override_library
            or ob.parent or ob.children or ob.constraints or ob.rigid_body or ob.animation_data
            or len(ob.users_scene) != 1 or bpy.context.view_layer.objects.get(object) != ob
            or not ob.visible_get()):
        raise ValueError("use a visible local mesh or empty in one scene without hierarchy, animation, constraints or physics")
    if (any(ob.delta_location) or any(ob.delta_rotation_euler)
            or tuple(ob.delta_rotation_quaternion) != (1, 0, 0, 0) or tuple(ob.delta_scale) != (1, 1, 1)
            or min(map(abs, ob.scale)) < 1e-8):
        raise ValueError("requires identity delta transforms and invertible scale")
    if (axis is not None and (any(ob.lock_rotation) or ob.lock_rotation_w)
            or (pivot is not None or travel is not None) and any(ob.lock_location)):
        raise ValueError("the required transform channels are locked")
    loc = ob.location.copy()
    mode = ob.rotation_mode
    rotations, local = [], None
    if axis is not None:
        direction = _vector(axis, "--axis")
        length = math.hypot(*direction)
        if length < 1e-8:
            raise ValueError("--axis cannot be zero")
        direction = Vector(v / length for v in direction)
        center = loc if pivot is None else _vector(pivot, "--pivot")
        local = ob.matrix_world.inverted() @ center if pivot is not None else Vector((0, 0, 0))
        if mode == 'QUATERNION':
            if ob.rotation_quaternion.magnitude < 1e-8:
                raise ValueError("the object's quaternion has zero magnitude")
            rest = ob.rotation_quaternion.normalized()
        elif mode == 'AXIS_ANGLE':
            angle, *unit = ob.rotation_axis_angle
            rest = Quaternion(unit, angle)
        else:
            rest = ob.rotation_euler.to_quaternion()
        # Offset spindles need small chord errors. Keep keys >0.01 frames apart
        # so Blender cannot merge them on update, and sample the quarter turns.
        steps = min(1024, 4 * int((end - start) / .048)) if pivot is not None else 64
        positions = []
        for i in range(steps + 1):
            half = math.pi * i / steps
            spin = Quaternion((math.cos(half), *(direction * math.sin(half))))
            rotations.append(spin @ rest)
            if pivot is not None:
                positions.append(center + spin @ (loc - center))
        rotations[-1] = -rotations[0]  # Same pose, continuous quaternion signs.
        if positions:
            positions[0] = positions[-1] = loc
    else:
        delta = _vector(travel, "--travel")
        if delta.length < 1e-8 or loc + delta == loc:
            raise ValueError("--travel must produce a measurable displacement")
        steps = 32
        positions = [loc + delta * (.5 - .5 * math.cos(math.tau * i / steps)) for i in range(steps + 1)]

    frames = [start + (end - start) * i / steps for i in range(steps + 1)]
    if not (all(math.isfinite(x) for sample in positions + rotations for x in sample)
            and (local is None or all(map(math.isfinite, local)))):
        raise ValueError("motion exceeds Blender's numeric range")
    action = bpy.data.actions.new("Loop " + ob.name)
    try:
        slot = action.slots.new('OBJECT', ob.name)
        strip = action.layers.new("Rigid").strips.new(type='KEYFRAME')
        bag = strip.channelbag(slot, ensure=True)
        if positions:
            _key(bag, "location", frames, positions, delta if travel is not None else None)
        if rotations:
            _key(bag, "rotation_quaternion", frames, rotations)
            ob.rotation_mode = 'QUATERNION'
        action.use_cyclic = True
        ad = ob.animation_data_create()
        ad.action = action
        ad.action_slot = slot
        bpy.context.view_layer.update()
    except Exception:
        ob.animation_data_clear()
        ob.rotation_mode = mode
        bpy.data.actions.remove(action)
        raise
    return {"ok": True, "object": ob.name, "action": action.name, "frames": list(action.frame_range),
            "seconds": seconds, "fps": fps, "intervals": steps,
            "pivot_local": list(local) if local is not None else None}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True, help="exact name of the separate rigid part")
    p.add_argument("--seconds", type=float, required=True, help="duration of the entire loop")
    p.add_argument("--axis", type=float, nargs=3, help="spin once about this world direction")
    p.add_argument("--pivot", type=float, nargs=3, help="world point on the axis, defaults to object origin")
    p.add_argument("--travel", type=float, nargs=3, help="world displacement at the halfway point")
    p.add_argument("--start", type=float, help="first key in frames, defaults to scene start")
    p.add_argument("--save", help="new .blend working copy")
    bx.cli(run, p)
