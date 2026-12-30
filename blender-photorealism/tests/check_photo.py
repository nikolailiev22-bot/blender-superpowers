"""Run from blender-photorealism in a disposable process only.
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/check_photo.py
"""
from pathlib import Path
import math
import sys
import bpy

if not bpy.app.background or bpy.data.filepath:
    raise RuntimeError("Use a fresh background session")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import contact_check
import guard_rails
import hull_door
import hull_loft
import park_props
import real_tree
import realism_audit
import terrace


def rejected(fn, text):
    try:
        fn()
    except ValueError as exc:
        assert text in str(exc), exc
    else:
        raise AssertionError(f"Expected rejection containing {text!r}")


s = bpy.context.scene
cube, cam = bpy.data.objects["Cube"], s.camera
cam.location = (0, 0, 10)
cam.rotation_euler = (0, 0, 0)
for mode in ("PERSP", "ORTHO"):
    cam.data.type = mode
    for where in ((100, 0, 0), (0, 0, -2000), (0, 0, 30)):
        cube.location = where
        result = realism_audit.run(objects="Cube", min_pixels=0)
        assert not result["pass"] and result["outside_camera"] == 1
        assert result["checked"]["objects"] == 0
    cube.location = (0, 0, 0)
    assert realism_audit.run(objects="Cube")["checked"]["objects"] == 1
    assert realism_audit.run(min_pixels=10000)["below_min_pixels"] == 1
cam.data.type = "PERSP"
s.unit_settings.scale_length = 0.1
assert realism_audit.run()["lens"]["focus_m"] == 1
s.unit_settings.scale_length = 1
empty = bpy.data.objects.new("Empty mesh", bpy.data.meshes.new("Empty mesh"))
s.collection.objects.link(empty)
rejected(lambda: contact_check.run(parts="Cube", base=empty.name), "faces")
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 1.5))
fitting = bpy.context.object
assert contact_check.run(parts=fitting.name, base="Cube")["pass"]
fitting.location.z = 1.6
assert contact_check.run(parts=fitting.name, base="Cube")["floating"] == 1
fitting.location.z = 0
assert contact_check.run(parts=fitting.name, base="Cube")["buried"] == 1


def totals():
    return len(bpy.data.meshes), len(bpy.data.objects), len(bpy.data.materials)


assert hull_loft.run(stations=40, rails=True)["open_edges"] == 0
first = totals()
hull_loft.run(stations=40, rails=True)
assert totals() == first
hull_loft.run(stations=40)
cube.name = "Hull rails"
rejected(lambda: hull_loft.run(stations=40, rails=True), "another")
assert bpy.data.objects.get("Hull")
cube.name = "Cube"


def door(name):
    result = hull_door.run(object=name, y=(-18, -11), z=(2.8, 5.7))
    assert result["recess_measured_m"] == [0.12, 0.12]


door("Hull")
first = totals()
door("Hull")
assert totals() == first
hull_loft.run(name="Ferry", stations=40)
door("Ferry")
rejected(lambda: hull_loft.run(stations=40), "fittings")
rejected(lambda: hull_door.run(object="Hull", y=(550, 557), z=(2.8, 5.7)), "side wall")
assert all(m.show_viewport for m in bpy.data.objects['Hull'].modifiers)
assert hull_door.run(object="Ferry", remove=True)["removed"] == 4
assert hull_door.run(object="Hull", remove=True)["removed"] == 4
rejected(lambda: guard_rails.run(objects=["Hull"], spacing=0), "positive")
rejected(lambda: real_tree.run(height=0), "height")
rejected(lambda: real_tree.run(shrub=True, width=0), "height")
rejected(lambda: terrace.run(houses=["brick:10:2"], turn=math.inf), "finite")
park_props.run(kind="bench")
rejected(lambda: park_props.run(kind="bench", at=(0, math.nan)), "pairs")
rejected(lambda: park_props.run(kind="bench", seed=-1), "seed")
assert park_props.run(kind="bench", remove=True)["removed"] > 0
assert terrace.run(houses=["plaster:12:2", "brick:10:2"])["length_m"] == 22
print("Photorealism regression checks passed")
