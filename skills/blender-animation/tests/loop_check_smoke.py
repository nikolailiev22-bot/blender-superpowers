"""Run in a throwaway Blender process. No scene is saved.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/loop_check_smoke.py
"""
import math
import sys
from pathlib import Path

import bpy
from bpy_extras import anim_utils

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from loop_check import run


def fixture(name, path, keys):
    obj = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_mode = "QUATERNION"
    for frame, value in keys:
        setattr(obj, path, value)
        obj.keyframe_insert(path, frame=frame)
    ad = obj.animation_data
    curves = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot).fcurves
    for fc in curves:
        for key in fc.keyframe_points:
            key.interpolation = "LINEAR"
    return obj


def check():
    scene = bpy.context.scene
    scene.frame_set(9, subframe=0.25)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    # A full rotation ends at -q. The physical pose is unchanged.
    spin = fixture("Spin", "rotation_quaternion", [
        (1 + 14.4 * i / 32, (math.cos(i * math.pi / 32), 0, 0, math.sin(i * math.pi / 32)))
        for i in range(33)])
    result = run(object=spin.name, require_motion=True, pivot_local=[0, 0, 0])
    assert result["pass"] and abs(result["frames"][1] - 15.4) < 1e-5, result
    assert not run(object=spin.name, frames=[1, 15])["loops"]
    wrong = run(object=spin.name, pivot_local=[1, 0, 0], samples=32)
    assert not wrong["pass"] and abs(wrong["pivot_drift_m"] - 2) < 1e-5, wrong
    still = fixture("Still", "location", [(-0.2, (0, 0, 0)), (0.2, (0, 0, 0))])
    assert not run(object=still.name, require_motion=True)["pass"]
    shuttle = fixture("Shuttle", "location", [(1, (0, 0, 0)), (13, (1, 0, 0)), (25, (0, 0, 0))])
    res = run(object=shuttle.name)
    assert res["loops"] and not res["pass"] and res["hitches"][0]["channel"] == "location"
    scale = fixture("Scale", "scale", [(1, (1, 1, 1)), (25, (1, 1, 2))])
    assert not run(object=scale.name)["loops"]
    assert run(object=scale.name, fix=True)["loops"]
    scene.unit_settings.scale_length = 0.01
    assert abs(run(object=spin.name, pivot_local=[1, 0, 0], samples=32)["pivot_drift_m"] - 0.02) < 1e-5
    bpy.ops.object.armature_add()
    rig = bpy.context.object
    bone = rig.pose.bones[0]
    for f, x in [(1, 0), (25, 1)]:
        bone.location.x = x
        bone.keyframe_insert("location", frame=f)
    assert not run(object=rig.name)["loops"]
    assert run(object=rig.name, root_motion=bone.name)["pass"]
    assert scene.frame_current == 9 and scene.frame_subframe == 0.25
    print("loop_check regression checks passed")


if __name__ == "__main__":
    check()
