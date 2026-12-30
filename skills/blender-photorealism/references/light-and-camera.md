# Light and camera

## Light

- **One sun.** The lamp, the sky's sun and the reflections must point the same way. `scene_mood` in `blender-weather-fx` sets them together.
- **Read the sun height from a photograph:** `elevation = atan(object height / shadow length)` on level ground.
- **Sun to shade ratio** on a clear day is about 9:1 near noon and 5:1 with the sun at 20 degrees. Below 10 degrees it falls towards 2:1. Shade that is too bright is the usual reason a render looks like a viewport.
- **Rake it.** Light at 60 to 80 degrees from the surface normal shows plates, dents and grain. Light from behind the camera hides all of it.
- **Fill comes from the sky,** so shade outdoors is bluer than the sunlit side. Do not add fill lamps outdoors.
- **Reflections need something to reflect.** A plain gradient sky makes metal, glass and water look synthetic. Add clouds with `cloud_sky`, or use a CC0 HDRI.
- **Air.** Contrast falls as `exp(-3.912 x distance / visibility)`. Clear marine air has 20 to 40 km visibility, light haze 10 to 18 km.
- Practical lamps matter only when they compete with daylight: at golden hour they should be just visible.

## Camera

- Put it where a person could be: 1.6 m on land, 3 to 5 m from a small boat, 30 to 150 m from a drone or helicopter. A low camera makes a ship imposing.
- Use a longer lens from farther away for large subjects: 50 to 85 mm for ships and buildings. A wide lens close up makes them look like models.
- **Depth of field gives scale away.** With a large subject at 200 m, everything is in focus. Visible blur says miniature.
- Exposure: keep detail in the sunlit side and let small areas of shade go nearly black.
- View transform AgX with `AgX - Medium High Contrast`. Plain AgX is a flat starting point, not a finished picture. In Python the name needs the `AgX - ` prefix.

## Render and finish

1. Cycles, adaptive sampling with a noise threshold near 0.01 to 0.02, OpenImageDenoise with albedo and normal passes.
2. If the denoiser smears rigging, foam or grain, raise the samples before blaming the texture.
3. `camera_finish` last. For a clean modern picture keep grain near 0.004, falloff 0.3 to 0.5, distortion up to 0.01, fringe up to 0.002 and glow up to 0.05. Coarse grain in a smooth sky is the first thing viewers notice.

Denoise first, then add grain. Motion blur uses a 180 degree shutter (0.5 frame).
