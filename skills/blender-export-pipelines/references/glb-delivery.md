# Inspect the actual GLB

Use this before and after a simplifier, exporter update or atlas conversion. Set `SKILLS_DIR` to the directory containing the skill folders. Choose the contract the receiving renderer uses.

```bash
run="$SKILLS_DIR/blender-core/scripts/run_in_blender.py"
python "$run" --tool glb_delivery --require-pass -- --file painted.glb --require indexed normals colors self-contained
python "$run" --tool glb_delivery --require-pass -- --file textured.glb --require uv base-color-map self-contained
python "$run" --tool glb_delivery --require-pass -- --file reduced.glb --baseline approved.glb --require animation --extra node.motion
```

- **Stored data.** The first five features apply to every mesh primitive stored in the GLB, including unused ones. `colors` tests COLOR_0, `uv` tests TEXCOORD_0. `base-color-map` follows a material's assigned base colour texture to an image and the UV set it requests. It doesn't decode the pixels. `self-contained` rejects external buffer and image URIs. Custom binary companions such as a separate UV atlas still need their own checks.
- **Motion.** `animation` expects a nonempty clip with node targets. `--extra node.motion primitive.rotorSpans` requires both named custom keys somewhere in their respective scopes. Choose the keys actually used. `--seconds 0.6` checks for exactly one clip starting at zero and ending at 0.6 seconds using the declared bounds. A multi-clip asset needs per-clip review.
- **Comparison.** The baseline must have the same purpose. The check catches lost features that covered all primitives or disappeared entirely, fewer occurrences of an extras key, new external dependencies, and missing clip signatures. Signatures use clip name, target names and channels, and time bounds rounded to microseconds. A deliberate rename can trigger a warning. A swapped track between identically named nodes, changed pixel content or a different pivot under the same key can pass. Inspect such changes in motion.
- **Scope.** This is a read-only JSON inventory for GLB 2.0 with a JSON chunk up to 64 MiB and an optional BIN chunk. It never follows URIs. It counts mode 4 triangles once per stored primitive. It does not expand instances, inspect the binary payload or support animation pointers. Run a glTF validator, [fresh re-import](verify-delivery.md) and actual renderer after this check. A zero exit without `--require-pass` means the script ran.

## A reproducible timing trap

The 24 fps factory scene gives 14.4 frames for a 0.6 second turn. In our Blender 5.3.1 test, ordinary integer sampling produced a clip ending at frame 15 instead of 15.4 for a start of 1. Its import passed a basic animation-presence test. To keep the sampled action's timing on a standalone rigid object, try the following in a fresh directory.

```bash
python "$run" --tool rigid_loop -- --object Cube --axis 0 0 1 --pivot 2 0 0 --start 0 --seconds 0.6 --save timed.blend
python "$run" --blend timed.blend --tool export_asset -- --preset gltf --objects Cube --out timed.glb --set export_force_sampling=false
python "$run" --tool glb_delivery --require-pass -- --file timed.glb --seconds 0.6 --require animation self-contained
python "$run" --blend timed.blend --tool check_export --require-pass -- --file timed.glb --source-objects Cube --frames 0-14 --require animation
```

The timing check covers the declared endpoint. The 15 position samples check integer frames only. Keeping subframe keys can substantially increase file size. For constrained rigs, bake a working copy at a compatible rate instead. For example, 30 fps gives 18 intervals for this exact turn. Never change an existing production timeline just to pass the test.
