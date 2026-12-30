# World on Edge • Textured equipment

Trace a unit from the campaign through `src/arsenal/models.js` and `high.js`. Record role, issued key, supplier, grade, quality and view. A supplier's model can appear under a different operator. A custom geometry override has priority.

## Pick the correct source

| Selection | Source and delivery |
|---|---|
| Light or Medium | The national collection in `public/figures/`. Paint, badges and moving parts depend on the catalogue and exported extras. |
| High with an exact role and design key in `src/arsenal/highVariants.js` | Read `art/hyper/README.md`. These 16 matches apply across eligible grades. Each `public/relief/units/hv-*.glb` contains one fitted, identity-transformed mesh matching the filename stem, indexed triangles, normals, UVs and one embedded 2048 × 2048 base-colour JPEG. No external resources. |
| High without a match | Standard grade can use the Meshy designs in `art/meshy/README.md`. The shipped GLB **and** same-stem .bin form a single asset. The binary holds a geometry check, UVs and JPEG. The national model remains available when the detailed art cannot load. |

Check issued keys before generating replacements. For a Bulgarian Standard submarine, `ssKilo` selects `hv-kilo`. A Romanian unit imported from a supplier can carry a different design than a home-built one. Test the actual purchase record. Never silently change a roster to make new artwork appear.

## Keep the working rig

- Preserve the edited masters, UV islands, colours and pivots. Unwrap, weld and reduce **before** fitting a rig. Reordering vertices after fitting invalidates stored indices. Rebuild motion data after topology changes. Use a disposable staging directory when following install commands in either source README.
- Hyper units use +Y up, +Z forward in the game. `art/hyper/rotors.py` and `ground.py` write bindings to primitive extras. Check moving parts in the interactive viewer. A static thumbnail cannot validate recoil, axle alignment or concentric rotors.
- Meshy infantry uses `march.bin`. Confirm that the soldier walks while the carrier remains rigid. Compare the squad, vehicle and combined views.
- Preserve waterline fractions for ships. Inspect deck clearance during the launch demo. Meridian and Invincible use different aircraft layouts. Invincible adds parked aircraft in the large viewer, so its compact pose can legitimately look emptier.
- For pale paint, compare the base-colour texture, UV orientation and sRGB decoding under the same game lighting before changing saturation. Compare a shaded side, deck and sunlit panel. Check near and far views for detail loss. A missing texture may have caused a fallback to an entirely different mesh.

Run from the full game checkout, then check one issued model, one imported design and a fallback in play.

```bash
WOE_REQUIRE_HIGH=1 node --test --test-isolation=none test/high-models.test.js test/high-variants.test.js test/unit-art.test.js test/marching.test.js test/meridian.test.js
```
