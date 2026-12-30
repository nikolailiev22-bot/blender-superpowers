# Match a reference image

The aim is a result a viewer accepts as the same thing: camera, silhouette, proportions, values, colour, then detail, in that order. A wrong camera makes every later comparison meaningless.

## Read the image first

Look for the original first. If the picture came from this project, its model, camera or lights may be in the repository or an open file. Reuse a copy, saved outside the source folders, instead of modelling it again, and say so.

Then open the image and write this down before modelling.

| Record | How to get it |
|---|---|
| Subject and match goal | Whole look, or only shape, palette or lighting? If several subjects are shown, name the one being matched and its pixel box. If the request fits two of them, choose, say so in the first line and offer the other. |
| Projection | Do parallel edges stay parallel? Then it is orthographic or a very long lens. Otherwise estimate where they converge. |
| View | Which faces are visible. A circle lying **flat** (a dome base, a table) gives elevation: `asin(short / long)`. For an upright circle such as a wheel the same ratio is the cosine of the angle between view and axle, not the elevation. Near-orthographic views only. |
| Proportions | Main masses as fractions of overall length, measured in pixels along the matching axis |
| Scale | One object of known size. Without it, mark the size `assumed`. |
| Palette | 5 to 8 sampled hex values with roles: light side, shadow side, recess, accent, background |
| Light | Direction from the shadow, hardness from its edge, ratio of lit to shadowed values |
| Must-have features | 3 to 5, each one checkable |
| Picture type | Photo, path-traced render, or game or web capture? A capture may have flat drop shadows, a gradient backdrop and custom shading that no lamp setup reproduces |
| Unseen sides | What must be invented. Say so. |

Sampled pixels include light and view transform. Use them to compare **renders**, and choose base colours so the render lands on them. Do not paste a lit pixel into Base Color. Hex is sRGB, while Blender colour sockets are linear: `c/12.92` if `c <= 0.04045`, else `((c + 0.055)/1.055) ** 2.4`.

## Build towards it

1. **Camera and frame.** Set the reference's aspect ratio. Load it with `cam.data.show_background_images = True` and `cam.data.background_images.new().image = img`. Place a box with the recorded proportions and adjust until its corners land. For perspective, set distance first for convergence, then focal length for size.
2. **Silhouette.** Main masses only. Compare before continuing.
3. **Secondary forms.** Steps, recesses, thickness, curved breaks.
4. **Values and colour.** Set the view transform first and keep it fixed: Standard for game captures and flat art, AgX for photos unless its highlights look wrong. Match in greyscale before hue.
5. **Light.** Key direction and hardness, then fill level, then rim. For a capture, match painted light with emission or vertex colour and add drop shadow and backdrop as separate 2D layers.
6. **Must-have features**, then small detail.

Give moving lights or blinking lamps their own material. Animating emission on a shared material lights up every part that uses it.

## Compare

After each step render from the matched camera and build a sheet:

```bash
python .claude/skills/blender-core/scripts/run_in_blender.py --empty --tool match_sheet -- --reference ref.png --render hero.png --out sheet.png
```

Use display-encoded byte images. The sheet compares stored code values, including greyscale computed from those values. It cannot measure physical light ratios. Limit inputs to 32 megapixels each and the output sheet to 24 megapixels.

Add `--crop X Y W H` to cut one subject out of a larger picture. The orange boxes show what the tool took for the subject. If a box is too big, as happens with a gradient backdrop, raise `--tolerance` (0.16 is a good second try) before trusting any number.

The sheet puts reference, render and both greyscale versions side by side at the same height. Open it. `warnings` and the numbers locate gross errors in framing, size and value. They cannot judge likeness, so there is no `pass`.

Write at most five gaps, worst first, each with its fix. Rate camera, silhouette, forms, values, colour and light as **match**, **close** or **miss**, and quote what in the sheet supports the rating.

For a tightly matched reference under controlled lighting, use these initial review thresholds, at the reference's own size: main landmarks within 1 % of the image width, and five or more sampled colours within about 10 of 255 per channel. For a photo of a different object, compare proportions and values instead.

- Any miss in camera or silhouette: fix it before touching the rest.
- No misses, and every must-have feature present: finished.
- After repeated failures on one gap, revisit the camera, reference or construction method. Report any remaining gap alongside its sheet.

Finish with the sheet, the ratings, what was invented for unseen sides and the gaps that remain.
