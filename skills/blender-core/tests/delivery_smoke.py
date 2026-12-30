"""Fresh Blender only. Exercise a hidden mesh, real GLB, missing maps and render masks."""
from pathlib import Path
import tempfile
import struct
import zlib
import sys
import json
import bpy

if not bpy.app.background or bpy.data.filepath:
    raise RuntimeError("Run in a fresh Blender background process")
sys.dont_write_bytecode = True
for name in ("director", "export-pipelines", "game-optimization", "pipeline-automation"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ("blender-" + name) / "scripts"))
import glb_delivery
import variant_compare
import match_sheet
import batch_process


def png(path, width, colour):
    def chunk(key, data):
        return struct.pack('>I', len(data)) + key + data + struct.pack('>I', zlib.crc32(key + data))
    header = struct.pack('>2I5B', 64, 64, 8, 6, 0, 0, 0)
    rows = b''.join(b'\0' + b''.join(
        colour if 5 <= x < (5 + width) and 12 <= y < 45 else bytes(4)
        for x in range(64)) for y in range(64))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
                     chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


with tempfile.TemporaryDirectory() as work:
    cube = bpy.data.objects['Cube']
    cube.modifiers.new('Test', 'SUBSURF').levels = 2
    cube.hide_viewport = True
    assert batch_process.inventory()['tris'] == 192 and cube.hide_viewport
    cube.hide_viewport = False
    cube.modifiers.clear()
    export = Path(work) / 'cube.glb'
    assert bpy.ops.export_scene.gltf(filepath=str(export), export_format='GLB') == {'FINISHED'}
    report = glb_delivery.run(file=export, require=['normals','self-contained','indexed'])
    assert report['pass'] and report['triangles_mode4'] == 12, report
    assert not glb_delivery.run(file=export, require=['base-color-map','animation'])['pass']
    bad = Path(work) / 'bad.glb'
    bad.write_bytes(export.read_bytes()[:-2])
    try:
        glb_delivery.read(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('truncated GLB accepted')
    a, b, c = [Path(work) / (n + '.png') for n in ('a', 'b', 'c')]
    png(a, 40, bytes((80, 120, 40, 255)))
    png(b, 40, bytes((190, 120, 40, 255)))
    png(c, 50, bytes((80, 120, 40, 255)))
    tint = variant_compare.run(str(a), str(b), .2)
    assert not tint['pass'] and tint['overlap_display_rgb_mae_255'] > 35
    assert variant_compare.run(str(a), str(c), .2)['pass']
    out = Path(work) / 'compare.png'
    assert match_sheet.run(str(a), str(b), str(out), height=64)['ok'] and out.exists()
    for target, crop in [(a, None), (out, (0, 0, 64, 1))]:
        try:
            match_sheet.run(str(a), str(b), str(target), crop=crop)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid sheet accepted')
print('Delivery checks passed')
