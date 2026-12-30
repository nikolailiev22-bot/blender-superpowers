# Animate a rigid part

Use `rigid_loop` for one complete revolution of a rotor, fan or wheel, or an out-and-back trolley on a straight rail. Start with a visible, independent mesh or empty in Object Mode. Choose the moving part alone, leaving its housing and the fixed axle behind. Confirm clearance at the extremes and halfway between them.

The tool refuses hierarchy, animation data, constraints, rigid bodies, locked channels it needs, nonidentity delta transforms and shared scenes. It leaves mesh data, scale, scene fps and the timeline range alone. Spins use quaternion rotation. The new action holds repeating F-curves with fractional frame positions. No drivers or add-ons are required.

## Try it on Blender's factory cube

Set `SKILLS_DIR` to the directory containing the skill folders. Choose a new output path.

```bash
runner="$SKILLS_DIR/blender-core/scripts/run_in_blender.py"
python "$runner" --tool rigid_loop -- --object Cube --axis 0 0 1 --pivot 2 0 0 --seconds 0.6 --save orbit.blend
python "$runner" --blend orbit.blend --tool loop_check --require-pass -- --object Cube --require-motion --pivot-local 2 0 0 --samples 31
```

The cube orbits point (2, 0, 0). At 24 fps the duplicate endpoint is frame **15.4** for a start of 1. A quarter turn places the cube's origin at (2, −2, 0). At half a turn it reaches (4, 0, 0). The default cube's local coordinates happen to match world coordinates at rest.

## Apply it to a model

```bash
python "$runner" --blend parts.blend --tool rigid_loop -- --object Rotor --axis 0 -1 0 --seconds 0.75 --save spin.blend
python "$runner" --blend spin.blend --tool rigid_loop -- --object Trolley --travel 3 0 0 --seconds 8 --save both.blend
python "$runner" --blend both.blend --tool loop_check --require-pass -- --object Trolley --require-motion
```

- **Spin.** The axis is a world direction. Reverse its sign to reverse the spin. The pivot defaults to the object's origin. Supply a world point in Blender units with `--pivot` for an offset shaft. For the check, use the tool's returned **pivot_local** coordinates. This incorporates the object's original translation, rotation and scale.
- **Travel.** The vector is the world displacement in Blender units at half the period. Motion eases in and out at both ends. Use a separate path or rig for one-way traffic.
- **Timing.** Set `--start` to change the rest frame. The default is the scene start. Use at least two frames per period and preferably many more to avoid apparent backward rotation. Doubling a period doubles the time for the complete motion.
- **Precision.** Key interpolation approximates an arc. Short periods and long lever arms increase drift between samples. If the pivot check fails, move the origin to the physical joint on a working copy or increase the time resolution. Check both ends of a long shaft.
- **Delivery.** Inspect the moving part against its housing in the target view. Confirm duration, pivot and direction again after export. An integer-frame bake can change the timing. A matching endpoint alone cannot show whether the motion survived.

See the [verified GLB timing example](../../blender-export-pipelines/references/glb-delivery.md) to check the duration after export. An importer can find a clip even when its last fractional key was lost.
