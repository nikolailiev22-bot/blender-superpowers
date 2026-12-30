"""Check that a cycle loops: the pose at the last frame equals the first (no pop), and the motion
across the seam keeps its speed (no hitch). --fix closes transform curves in the active slot.
--require-motion checks for an actual excursion. --pivot-local X Y Z checks a fixed spindle. Root-motion clips: --root-motion BONE ignores that bone's X/Y travel.

Compares evaluated poses (constraints, drivers included) per bone in armature space; works on
plain objects too (object transform). Include the duplicate endpoint in the measurement.
Usage:
  blender -b f.blend -P loop_check.py -- --object GAME_RIG [--action Walk] [--frames 1 25]
      [--tol-deg 0.5] [--tol-m 0.001] [--root-motion root] [--fix] [--save out.blend]
  MCP: import loop_check; print(loop_check.run(object="GAME_RIG", action="Walk", fix=True))
"""
import math
import os
import sys

import bpy
from bpy_extras import anim_utils
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402


def _frame(f):
    whole = math.floor(f)
    bpy.context.scene.frame_set(whole, subframe=f - whole)


def _poses(ob, f, root=None, world=None):
    _frame(f)
    ob = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if ob.type != "ARMATURE":
        return {"<object>": ob.matrix_world.copy()}
    pose = {pb.name: world @ pb.matrix for pb in ob.pose.bones}  # meters and a true ground plane
    if root in pose:  # remove the root's ground travel from it and its children (they inherit it)
        t = pose[root].translation.copy()
        t.z = 0.0
        off = Matrix.Translation(-t)
        moved = {root, *(c.name for c in ob.pose.bones[root].children_recursive)}
        pose = {k: (off @ m if k in moved else m) for k, m in pose.items()}
    return pose


def _diff(a, b, meters):
    # Include the largest change of decomposed axis scale.
    scale = max(abs(x - y) for x, y in zip(a.to_scale(), b.to_scale()))
    return _w(a, b).length, (a.translation - b.translation).length * meters, scale


def _w(a, b):
    """Signed angular velocity a -> b (deg, as a vector) so direction reversals are visible."""
    q = a.to_quaternion().rotation_difference(b.to_quaternion())
    if q.w < 0:
        q.negate()
    # atan2 remains sensitive to small turns even if w rounds to 1.
    v = Vector((q.x, q.y, q.z))
    return v.normalized() * math.degrees(2 * math.atan2(v.length, q.w))


def _hitch(steps, tol):
    v1, v2, v3, v4 = steps
    a_before, a_seam, a_after = v2 - v1, v3 - v2, v4 - v3
    jerk = (a_seam - (a_before + a_after) / 2).length
    if jerk > max(tol, a_before.length, a_after.length):
        return "kink"
    # Distinguish an intentional reversal from slowing and resuming in the same direction.
    lo, hi = min(v2.length, v3.length), min(v1.length, v4.length)
    if lo < 0.5 * hi and hi - lo > tol and all(a.dot(b) > 0 for a, b in zip(steps, steps[1:])):
        return "dip"


def _check(ob, f0, f1, tol_deg, tol_m, root, tol_scale, pivot, require_motion, samples):
    _frame(f0)
    world = ob.matrix_world.copy()  # compare bones independently of armature-object motion
    units = bpy.context.scene.unit_settings
    meters = units.scale_length if units.system != 'NONE' else 1.0
    dt = min(1.0, (f1 - f0) / 12)  # keep every sample inside even very short or fractional clips
    p0, p1, n0, n1, m0, m1 = (_poses(ob, f, root, world)
                              for f in (f0, f1, f0 + dt, f1 - dt, f0 + 2 * dt, f1 - 2 * dt))
    if not p0:
        raise ValueError("no bones to inspect")
    pops, hitch = [], []
    for k in p0:
        r, t, scale = _diff(p0[k], p1[k], meters)
        if r > tol_deg or t > tol_m or scale > tol_scale:
            pops.append({"bone": k, "rot_deg": round(r, 6), "loc_m": round(t, 8), "scale": round(scale, 7)})
        segments = ((m1[k], n1[k]), (n1[k], p1[k]), (p0[k], n0[k]), (n0[k], m0[k]))
        angles = [_w(a, b) / dt for a, b in segments]
        travel = [(b.translation - a.translation) * (meters / dt) for a, b in segments]
        for channel, steps, tol in (("rotation", angles, tol_deg), ("location", travel, tol_m)):
            kind = _hitch(steps, tol)
            if kind:
                hitch.append({"bone": k, "kind": kind, "channel": channel,
                              "deg_per_frame_in": round(angles[1].length, 6),
                              "deg_per_frame_out": round(angles[2].length, 6),
                              "m_per_frame_in": round(travel[1].length, 8),
                              "m_per_frame_out": round(travel[2].length, 8)})
    pops.sort(key=lambda x: -x["rot_deg"] - 100 * x["loc_m"] - x["scale"])
    result = {"loops": not pops, "pops": pops[:10], "hitches": hitch[:10], "seam_step": dt}
    passed = not pops and not hitch
    if pivot is not None or require_motion:
        drift, moved = 0.0, False
        for i in range(1, samples + 1):
            pose = p1 if i == samples else _poses(ob, f0 + (f1 - f0) * i / samples, root, world)
            if pivot is not None:
                origin, point = p0["<object>"] @ pivot, pose["<object>"] @ pivot
                drift = max(drift, (point - origin).length * meters)
            if i < samples and not moved:
                for k, mat in pose.items():
                    r, t, scale = _diff(p0[k], mat, meters)
                    if r > tol_deg or t > tol_m or scale > tol_scale:
                        moved = True
                        break
        result.update(moved=moved, sample_intervals=samples)
        if require_motion:
            passed &= moved
        if pivot is not None:
            result.update(pivot_drift_m=drift)
            passed &= drift <= tol_m
    result["pass"] = passed
    return result


def run(object=None, action=None, frames=None, tol_deg=0.5, tol_m=0.001, root_motion=None, fix=False,
        tol_scale=0.0001, pivot_local=None, require_motion=False, samples=31, **_):
    if not object:
        raise ValueError("--object is required")
    ob = bx.resolve_object(object)
    if any(not math.isfinite(t) or t < 0 for t in (tol_deg, tol_m, tol_scale)):
        raise ValueError("tolerances must be finite and nonnegative")
    if not isinstance(samples, int) or not 4 <= samples <= 4096:
        raise ValueError("--samples expects 4 to 4096 intervals")
    if pivot_local is not None:
        if ob.type == "ARMATURE" or len(pivot_local) != 3 or not all(map(math.isfinite, pivot_local)):
            raise ValueError("--pivot-local requires a non-armature object and three finite coordinates")
        pivot_local = Vector(pivot_local)
    sc = bpy.context.scene
    before = sc.frame_current, sc.frame_subframe
    original = ob.animation_data
    old_action = original.action if original else None
    old_slot = original.action_slot if original else None
    try:
        return _inspect(ob, action, frames, tol_deg, tol_m, root_motion, fix,
                        tol_scale, pivot_local, require_motion, samples)
    finally:
        if action and ob.animation_data:
            if original is None:
                ob.animation_data_clear()
            else:
                original.action = old_action
                if old_slot is not None:
                    original.action_slot = old_slot
        sc.frame_set(before[0], subframe=before[1])


def _inspect(ob, action, frames, tol_deg, tol_m, root_motion, fix, tol_scale, pivot, require_motion, samples):
    ad = ob.animation_data
    if action:
        if action not in bpy.data.actions:
            raise ValueError(f"action not found: {action}")
        ob.animation_data_create()
        ob.animation_data.action = bpy.data.actions[action]
        ad = ob.animation_data
        if ad.action_slot is None:
            slots = list(ad.action_suitable_slots)
            if len(slots) != 1:
                raise ValueError("assign the intended action and slot first, then omit --action")
            ad.action_slot = slots[0]
    if ad is None or ad.action is None:
        raise ValueError(f"{ob.name} has no action")
    act = ad.action
    if not ad.action_slot or act.is_empty:
        raise ValueError(f"{act.name}: no usable animation slot on {ob.name}")
    if root_motion and (ob.type != "ARMATURE" or root_motion not in ob.pose.bones):
        raise ValueError(f"unknown root-motion bone: {root_motion}")
    f0, f1 = map(float, frames if frames is not None else act.frame_range)
    if not -1048574 <= f0 < f1 <= 1048574:
        raise ValueError("expected two increasing frames within Blender's frame range")
    args = (ob, f0, f1, tol_deg, tol_m, root_motion, tol_scale, pivot, require_motion, samples)
    res = {"ok": True, "object": ob.name, "action": act.name, "frames": [f0, f1], **_check(*args)}
    if fix and not res["loops"]:
        cb = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
        ground = set()
        if root_motion and ob.type == "ARMATURE":  # local location axes that point along the ground
            ml = (ob.matrix_world @ ob.data.bones[root_motion].matrix_local).to_3x3()
            ground = {i for i in range(3) if abs(ml.col[i].normalized().z) < 0.5}
        # Never turn a full revolution into a reverse jump by copying raw keys.
        # Preserve equivalent Euler turns and choose each quaternion's nearest sign.
        if not cb:
            raise ValueError("no editable curves in the active slot")
        edits = []
        root_path = ob.pose.bones[root_motion].path_from_id("location") if root_motion else None
        for fc in cb.fcurves:
            if fc.data_path == root_path and fc.array_index in ground:
                continue
            prop = fc.data_path.split(".")[-1]
            if prop not in {"location", "rotation_quaternion", "rotation_euler", "scale"}:
                continue
            if fc.lock or fc.mute or fc.modifiers or not fc.keyframe_points:
                continue
            start, end = fc.evaluate(f0), fc.evaluate(f1)
            if prop == "rotation_euler":
                start += math.tau * round((end - start) / math.tau)
            elif prop == "rotation_quaternion":
                group = [c for c in cb.fcurves if c.data_path == fc.data_path]
                if len(group) != 4 or any(c.lock or c.mute or c.modifiers or not c.keyframe_points for c in group):
                    continue
                if sum(c.evaluate(f0) * c.evaluate(f1) for c in group) < 0:
                    start = -start
            if abs(end - start) > 1e-7:
                edits.append((fc, start))
        for fc, value in edits:
            fc.keyframe_points.insert(f1, value, options={"FAST"})
            fc.update()
        res.update(fixed_curves=len(edits), **_check(*args))
    if res["hitches"]:
        res["note"] = "speed changes across the seam: match the tangents (Graph Editor, auto-clamped/cyclic) or re-pose frame 2/N-1"
    return res


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--object", required=True)
    p.add_argument("--action", default=None)
    p.add_argument("--frames", type=float, nargs=2, default=None)
    p.add_argument("--tol-deg", type=float, default=0.5)
    p.add_argument("--tol-m", type=float, default=0.001)
    p.add_argument("--tol-scale", type=float, default=0.0001)
    p.add_argument("--require-motion", action="store_true", help="reject clips with no sampled transform change")
    p.add_argument("--pivot-local", type=float, nargs=3, help="fixed spindle position in object-local Blender units")
    p.add_argument("--samples", type=int, default=31, help="intervals for pivot and movement tests (4 to 4096)")
    p.add_argument("--root-motion", default=None, help="bone whose X/Y travel is ignored")
    p.add_argument("--fix", action="store_true")
    p.add_argument("--save", default=None)
    bx.cli(run, p)
