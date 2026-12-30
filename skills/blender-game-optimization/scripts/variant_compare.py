"""Measure silhouette and colour differences in matched 8-bit RGBA PNGs at delivery size.

Render with the same camera, scale, pose, lighting and display transform.
Leave a transparent border around each subject. No resampling or alignment.
"""
import os
import struct
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import _bpyx as bx  # noqa: E402


def _load(path):
    if not path:
        raise ValueError("Provide both --reference and --candidate")
    path = os.path.abspath(bpy.path.abspath(os.fspath(path)))
    with open(path, "rb") as stream:
        header = stream.read(26)
    if (header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            or header[24:26] != bytes((8, 6))):
        raise ValueError(f"{path} needs an 8-bit RGBA PNG with transparent film")
    width, height = struct.unpack(">II", header[16:24])
    if not width or not height or width * height > 4096 ** 2:
        raise ValueError(f"{path} has invalid dimensions or exceeds 16 megapixels")
    image = bpy.data.images.load(path, check_existing=False)
    try:
        if (tuple(image.size) != (width, height) or image.is_float
                or image.alpha_mode != "STRAIGHT" or image.channels != 4):
            raise ValueError(f"{path} needs a readable 8-bit straight-alpha image")
        # Blender's byte buffer exposes stored code values, unlike float EXR.
        pixels = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(pixels)
    finally:
        bpy.data.images.remove(image)
    pixels = pixels.reshape(height, width, 4)[::-1]
    a = pixels[..., 3]
    if not a.any():
        raise ValueError(f"{path} has no visible subject")
    if a.min() > 0 or a[0].any() or a[-1].any() or a[:, 0].any() or a[:, -1].any():
        raise ValueError(f"{path} needs a transparent background and clear border on all sides")
    rows = np.flatnonzero(a.any(axis=1))
    cols = np.flatnonzero(a.any(axis=0))
    return pixels, {"path": path, "width_px": int(cols[-1] - cols[0] + 1),
                    "height_px": int(rows[-1] - rows[0] + 1),
                    "coverage_px": float(a.sum(dtype=np.float64))}


def run(reference=None, candidate=None, min_silhouette=None):
    if min_silhouette is not None and not 0 <= min_silhouette <= 1:
        raise ValueError("--min-silhouette must be a fraction in [0, 1]")
    ref, info_ref = _load(reference)
    cand, info_cand = _load(candidate)
    if ref.shape != cand.shape:
        raise ValueError("Image dimensions differ. Render both at the same delivery resolution")
    a, b = ref[..., 3], cand[..., 3]
    overlap = np.minimum(a, b)
    common = float(overlap.sum(dtype=np.float64))
    if not common:
        raise ValueError("Subjects have no overlap. Check the camera and pivots")
    union = float(np.maximum(a, b).sum(dtype=np.float64))
    difference = (union - common) / union
    # Compare like-covered areas. Unseen RGB under clear film has zero weight.
    error = sum(float((overlap * np.abs(ref[..., c] - cand[..., c])).sum(dtype=np.float64))
                for c in range(3)) / (3 * common)
    result = {"ok": True, "resolution": [ref.shape[1], ref.shape[0]],
              "reference": info_ref, "candidate": info_cand,
              "silhouette_difference": difference,
              "overlap_display_rgb_mae_255": 255 * error}
    if min_silhouette is not None:
        result.update(min_silhouette=min_silhouette)
        result["pass"] = difference >= min_silhouette
    return result


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--reference", required=True, help="first 8-bit RGBA PNG")
    p.add_argument("--candidate", required=True, help="second 8-bit RGBA PNG with the same framing")
    p.add_argument("--min-silhouette", type=float, help="optional minimum changed fraction of combined alpha coverage (0 to 1)")
    bx.cli(run, p)
