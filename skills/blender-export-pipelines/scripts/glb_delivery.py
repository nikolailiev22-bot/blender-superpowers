"""Check GLB delivery features on disk before importing or replacing a game asset.

Read only the JSON chunk. Never open external URIs. Check only a declared
delivery contract, then validate the binary and test the actual loader separately.
"""
import json
import math
import os
from collections import Counter
import struct
import sys

import bpy
sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

FEATURES = ("colors", "normals", "uv", "base-color-map", "indexed", "animation", "self-contained")


def read(path):
    with open(bpy.path.abspath(os.fspath(path)), "rb") as stream:
        magic, version, total, length, kind = struct.unpack("<4sIII4s", stream.read(20))
        if (magic, version, kind) != (b"glTF", 2, b"JSON") or total != os.fstat(stream.fileno()).st_size:
            raise ValueError(f"{path}: expected an intact GLB 2.0 header")
        if not 0 < length <= min(total-20, 64*1024**2) or length % 4:
            raise ValueError("invalid or oversized JSON chunk (maximum 64 MiB)")
        doc = json.loads(stream.read(length).decode("utf-8"))
        if doc["asset"]["version"] != "2.0":
            raise ValueError("expected glTF 2.0")
        remaining = total - 20 - length
        binary = 0
        if remaining:
            binary, kind = struct.unpack("<I4s", stream.read(8))
            if kind != b"BIN\0" or binary + 8 != remaining or binary % 4:
                raise ValueError("expected only an optional final BIN chunk")
        if not doc.get("buffers") or not doc.get("meshes"):
            raise ValueError("expected a mesh delivery")
        for i, buf in enumerate(doc["buffers"]):
            if "uri" not in buf and (i != 0 or not 0 < buf["byteLength"] <= binary):
                raise ValueError("missing or truncated binary data")
        return doc


def at(items, key):
    if type(key) is not int or not 0 <= key < len(items):
        raise ValueError(f"invalid index {key!r}")
    return items[key]


def base_map(d, prim):
    if "material" not in prim:
        return False
    mat = at(d["materials"], prim["material"])
    t = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
    if t is None:
        return False
    tex = at(d["textures"], t["index"])
    refs = [tex] + [e for k, e in tex.get("extensions", {}).items()
                    if k in ("KHR_texture_basisu", "EXT_texture_webp", "EXT_texture_avif")]
    used = t.get("extensions", {}).get("KHR_texture_transform", {}).get("texCoord", t.get("texCoord", 0))
    if f"TEXCOORD_{used}" not in prim["attributes"]:
        return False
    valid = False
    for ref in refs:
        if "source" not in ref:
            continue
        image = at(d["images"], ref["source"])
        if "bufferView" in image:
            view = at(d["bufferViews"], image["bufferView"])
            buf = at(d["buffers"], view["buffer"])
            offset, length = view.get("byteOffset", 0), view["byteLength"]
            if offset < 0 or length <= 0 or offset + length > buf["byteLength"] or not image.get("mimeType"):
                raise ValueError("invalid embedded base color image descriptor")
        elif not image.get("uri"):
            raise ValueError("missing image source")
        valid = True
    return valid


def inventory(d):
    def accessor(index):
        a = at(d["accessors"], index)
        if type(a["count"]) is not int or a["count"] < 1:
            raise ValueError("invalid accessor count")
        return a

    prims = [p for m in d["meshes"] for p in m["primitives"]]
    if not prims:
        raise ValueError("empty mesh delivery")
    counts = dict.fromkeys(FEATURES[:5], 0)
    tris = other = 0
    extras = Counter()
    for scope, entries in (("node", d.get("nodes", [])), ("mesh", d["meshes"]), ("primitive", prims)):
        for part in entries:
            if isinstance(part.get("extras"), dict):
                extras.update(f"{scope}.{k}" for k in part["extras"])
    for p in prims:
        attrs = p["attributes"]
        n = accessor(attrs["POSITION"])["count"]
        for key, index in attrs.items():
            if accessor(index)["count"] != n:
                raise ValueError(f"{key} count differs from POSITION")
        for feat, key in (("colors", "COLOR_0"), ("uv", "TEXCOORD_0"), ("normals", "NORMAL")):
            counts[feat] += key in attrs
        counts["base-color-map"] += base_map(d, p)
        counts["indexed"] += "indices" in p
        n = accessor(p["indices"])["count"] if "indices" in p else n
        if p.get("mode", 4) == 4:
            if n % 3:
                raise ValueError("incomplete triangle")
            tris += n // 3
        else:
            other += 1
    clips = []
    for i, clip in enumerate(d.get("animations", [])):
        targets = []
        times = []
        for channel in clip["channels"]:
            samp = at(clip["samplers"], channel["sampler"])
            keys, values = accessor(samp["input"]), accessor(samp["output"])
            target = channel["target"]
            if "node" not in target:
                raise ValueError("only node animation channels supported")
            idx = target["node"]
            node = at(d["nodes"], idx)
            targets.append([node.get("name") or f"#{idx}", target["path"]])
            scale = 3 if samp.get("interpolation") == "CUBICSPLINE" else 1
            if target["path"] != "weights" and values["count"] != scale * keys["count"]:
                raise ValueError("animation key count mismatch")
            start, end = keys["min"][0], keys["max"][0]
            if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end):
                raise ValueError("bad animation bounds")
            times.extend((start, end))
        if not targets:
            raise ValueError("empty animation")
        clips.append(dict(name=clip.get("name") or f"#{i}", targets=sorted(targets),
                          start=round(min(times), 6), end=round(max(times), 6)))
    external = sum("uri" in entry and not entry["uri"].lower().startswith("data:")
                   for k in ("buffers", "images") for entry in d.get(k, []))
    return dict(primitives=len(prims), triangles_mode4=tris, other_modes=other, coverage=counts,
                external_uris=external, extras=dict(extras), clips=clips,
                required_extensions=d.get("extensionsRequired", []))


def run(file=None, baseline=None, require=None, extra=None, seconds=None, **_):
    result = inventory(read(file))
    errors = []
    if seconds is not None:
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("--seconds must be positive and finite")
        clips = result["clips"]
        if len(clips) != 1 or clips[0]["start"] != 0 or abs(clips[0]["end"] - seconds) > 0.00001:
            errors.append(f"expected exactly one clip from 0 to {seconds:g} seconds")
    for item in require or []:
        if item == "animation":
            if not result["clips"]:
                errors.append("missing animation")
        elif item == "self-contained":
            if result["external_uris"]:
                errors.append("external buffer or image URI")
        elif result["coverage"][item] != result["primitives"]:
            errors.append(f"{item} missing from one or more primitives")
    for key in extra or []:
        if key not in result["extras"]:
            errors.append("missing extras key " + key)
    if baseline:
        old = inventory(read(baseline))
        for feat, count in old["coverage"].items():
            now = result["coverage"][feat]
            if count and (not now or (count == old["primitives"] and now < result["primitives"])):
                errors.append("lost feature coverage: " + feat)
        if not old["external_uris"] and result["external_uris"]:
            errors.append("introduced external dependencies")
        for name, count in old["extras"].items():
            if result["extras"].get(name, 0) < count:
                errors.append("lost extras occurrences: " + name)
        signatures = lambda facts: Counter(json.dumps(clip, sort_keys=True) for clip in facts["clips"])
        missing = signatures(old) - signatures(result)
        for sig, count in missing.items():
            errors.append(f"missing or changed clip: {json.loads(sig)['name']} ({count})")
    return {"ok": True, "pass": not errors, "errors": errors, **result}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--file", required=True, help="delivered GLB")
    p.add_argument("--seconds", type=float, help="expect one clip starting at 0 and ending at this time (10 microsecond tolerance)")
    p.add_argument("--baseline", help="previous GLB with the same delivery contract")
    p.add_argument("--require", nargs="+", choices=FEATURES, help="required features on every stored primitive, except file-level animation and self-contained")
    p.add_argument("--extra", nargs="+", help="required extras keys, e.g. node.motion primitive.rotorSpans")
    bx.cli(run, p)
