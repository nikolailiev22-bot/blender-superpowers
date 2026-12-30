"""Put a reference image and a render side by side, in colour and greyscale, and report framing and value differences.

Usage:
  python run_in_blender.py --empty --tool match_sheet -- --reference ref.png --render hero.png --out sheet.png
      [--crop X Y W H] [--height 512] [--tolerance 0.08]
--crop takes reference pixels from the top left, for a picture that shows several subjects.
The subject is found from alpha when there is any, else by its difference from the border colour, so subject
numbers need a fairly plain background. Returns measurements and warnings. Likeness still needs a person or
model to look at the sheet, so there is no `pass`.
"""
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402

GAP = 8
MARK_COLOR = (1.0, 0.5, 0.0)
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def _load(path):
    """Stored (display-encoded) pixels as rows from the top, float RGBA."""
    path = os.path.abspath(bpy.path.abspath(path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        if not width or not height:
            raise ValueError(f"not a readable image: {path}")
        if image.is_float:
            raise ValueError(f"use a PNG, JPEG or WebP saved with its view transform, not {path}")
        if width * height > 32_000_000:
            raise ValueError("use a smaller input image (maximum 32 megapixels)")
        data = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(data)
    finally:
        bpy.data.images.remove(image)
    return data.reshape(height, width, 4)[::-1]


def _resize(a, height):
    """Area average down, nearest up."""
    h, w = a.shape[:2]
    width = max(1, round(w * height / h))
    for axis, (old, new) in enumerate(((h, height), (w, width))):
        if new >= old:
            a = np.take(a, np.arange(new) * old // new, axis=axis)
        else:
            edges = np.arange(new) * old // new
            counts = np.diff(np.append(edges, old)).astype(np.float32)
            a = np.add.reduceat(a, edges, axis=axis) / counts.reshape([-1 if i == axis else 1 for i in range(3)])
    return a


def _subject(a, tolerance):
    """Mask of the subject and how it was found."""
    if a[..., 3].min() < 0.5:
        return a[..., 3] >= 0.5, "alpha"
    rgb = a[..., :3]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    return np.abs(rgb - np.median(border, axis=0)).max(axis=2) > tolerance, "background difference"


def _measure(a, tolerance):
    mask, method = _subject(a, tolerance)
    h, w = mask.shape
    out = {"subject_from": method, "aspect": round(w / h, 3)}
    # Ignore rows and columns holding only stray pixels.
    rows = np.flatnonzero(mask.sum(axis=1) > max(1, w * 0.003))
    cols = np.flatnonzero(mask.sum(axis=0) > max(1, h * 0.003))
    if not rows.size or not cols.size:
        out["subject"] = None
        return out, None
    top, bottom, left, right = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    luma = (a[..., :3] @ LUMA)[mask]
    out["subject"] = {
        "width": round((right - left) / w, 3), "height": round((bottom - top) / h, 3),
        "center": [round(float(left + right) / 2 / w, 3), round(float(top + bottom) / 2 / h, 3)],
        "width_to_height": round((right - left) / (bottom - top), 3),
        "coverage": round(float(mask.mean()), 3),
        "dark_mid_light": [round(float(v), 3) for v in np.percentile(luma, (10, 50, 90))],
        "mean_rgb": [round(float(v), 3) for v in a[..., :3][mask].mean(axis=0)]}
    return out, (left / w, top / h, right / w, bottom / h)


def _warnings(ref, ren):
    notes = []
    if abs(ref["aspect"] - ren["aspect"]) > 0.02 * ref["aspect"]:
        notes.append(f"image aspect differs: reference {ref['aspect']}, render {ren['aspect']}")
    a, b = ref["subject"], ren["subject"]
    if not a or not b:
        notes.append("no subject found in " + " and ".join(n for n, s in (("reference", a), ("render", b)) if not s))
        return notes
    if min(a["coverage"], b["coverage"]) > 0.9 or max(a["width"], a["height"], b["width"], b["height"]) >= 0.999:
        notes.append("subject touches the frame or the background is busy: check the orange box and try a higher --tolerance")
    if abs(a["width_to_height"] / b["width_to_height"] - 1) > 0.05:
        notes.append(f"subject proportions differ: {a['width_to_height']} against {b['width_to_height']}")
    if abs(a["height"] - b["height"]) > 0.05:
        notes.append(f"subject height in frame differs: {a['height']} against {b['height']}")
    if max(abs(p - q) for p, q in zip(a["center"], b["center"])) > 0.04:
        notes.append(f"subject position differs: {a['center']} against {b['center']}")
    for name, p, q in zip(("shadows", "midtones", "highlights"), a["dark_mid_light"], b["dark_mid_light"]):
        if abs(p - q) > 0.08:
            notes.append(f"render {name} are {'darker' if q < p else 'lighter'}: {p} against {q}")
    return notes


def _outline(rgb, box):
    """Show what was measured as the subject. Drawn on the colour picture only."""
    h, w = rgb.shape[:2]
    left, right = (min(w - 1, int(v * w)) for v in (box[0], box[2]))
    top, bottom = (min(h - 1, int(v * h)) for v in (box[1], box[3]))
    for y in (top, bottom):
        rgb[max(0, y - 1):y + 1, left:right + 1] = MARK_COLOR
    for x in (left, right):
        rgb[top:bottom + 1, max(0, x - 1):x + 1] = MARK_COLOR


def _crop(a, box):
    h, w = a.shape[:2]
    x, y, cw, ch = box
    if x < 0 or y < 0 or cw < 1 or ch < 1 or x + cw > w or y + ch > h:
        raise ValueError(f"--crop {x} {y} {cw} {ch} is outside the {w}x{h} reference")
    return a[y:y + ch, x:x + cw]


def run(reference="", render="", out="", crop=None, height=512, tolerance=0.08, **_):
    if not reference or not render or not out:
        raise ValueError("--reference, --render and --out are required")
    if not out.lower().endswith(".png"):
        raise ValueError("--out needs a .png filename")
    if not 64 <= height <= 4096:
        raise ValueError("--height must be 64 to 4096")
    target = os.path.abspath(bpy.path.abspath(out))
    if not 0 <= tolerance <= 1:
        raise ValueError("--tolerance must be in [0, 1]")
    if any(bx.same_path(target, bpy.path.abspath(p)) for p in (reference, render)):
        raise ValueError("--out would overwrite an input image")
    images = [_load(reference), _load(render)]
    if crop:
        images[0] = _crop(images[0], crop)
    widths = [max(1, round(a.shape[1] * height / a.shape[0])) for a in images]
    if (sum(widths) + GAP) * (2 * height + GAP) > 24_000_000:
        raise ValueError("sheet exceeds 24 megapixels. Reduce --height or use a less extreme crop.")
    measured, boxes = zip(*(_measure(a, tolerance) for a in images))
    panels = []
    for a, box in zip(images, boxes):
        # Composite straight alpha before averaging to keep invisible RGB out of edges.
        rgb = _resize(a[..., :3] * a[..., 3:] + 0.5 * (1 - a[..., 3:]), height)
        grey = np.repeat((rgb @ LUMA)[..., None], 3, axis=2)
        if box:
            _outline(rgb, box)
        panels.append(np.concatenate([rgb, np.ones((GAP, rgb.shape[1], 3), np.float32), grey]))
    divider = np.ones((panels[0].shape[0], GAP, 3), np.float32)
    sheet = np.concatenate([panels[0], divider, panels[1]], axis=1)
    h, w = sheet.shape[:2]
    pixels = np.ones((h, w, 4), dtype=np.float32)
    pixels[..., :3] = np.clip(sheet, 0, 1)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    image = bpy.data.images.new("Match sheet", w, h, alpha=False)
    try:
        image.pixels.foreach_set(pixels[::-1].ravel())
        image.filepath_raw, image.file_format = target, "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)
    if not os.path.isfile(target):
        raise RuntimeError(f"could not write {target}")
    return {"ok": True, "sheet": target, "layout": "left reference, right render, greyscale below, orange box = measured subject",
            "reference": measured[0], "render": measured[1], "warnings": _warnings(*measured)}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--reference", required=True, help="image to match")
    p.add_argument("--render", required=True, help="render or viewport capture from the matched camera")
    p.add_argument("--out", required=True, help="PNG to write")
    p.add_argument("--crop", type=int, nargs=4, default=None, help="reference region: left, top, width, height in pixels")
    p.add_argument("--height", type=int, default=512, help="height of each picture in pixels")
    p.add_argument("--tolerance", type=float, default=0.08, help="difference from the border colour that counts as subject")
    bx.cli(run, p)
