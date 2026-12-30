# Trees, grass and buildings

For stills taken where a person could stand: parks, streets, gardens, house fronts. Everything here is real geometry for Cycles, about 1 to 2 million faces for a row of houses. It is not for games or for the World on Edge map.

## Order of calls

Each step uses what the one before it left in the scene. The ground comes after everything that stands on it.

```python
import terrace, real_tree, park_props, park_ground, scene_mood, cloud_sky, camera_finish
# 1. Houses. Fronts face -Y and stand 10.2 m behind the lawn
terrace.run(houses=["plaster:15:3", "brick:18:4", "plaster:14:4", "brick:16:4"], at=(3.25, 27.6), seed=11)
# 2. Trees. Name each set; several positions with variants make a row or a hedge
real_tree.run(species="linden", at=(-6.2, 5), seed=2, height=13, width=9.5)
real_tree.run(species="birch", at=(8.2, 8.5), seed=5, height=12, width=5.5)
real_tree.run(species="oak", at=(-36, 13, -47, 31, 42, 31, 55, 29), variants=3, detail=0.7, name="Far trees")
real_tree.run(shrub=True, at=[v for i in range(20) for v in (-32 - 1.5 * i, 29)], variants=3, name="Hedge")
# 3. Things of known size
park_props.run(kind="bench", at=(-2.6, 1.2), turn=-60)
park_props.run(kind="lamp", at=(4.9, 3.4))
# 4. Scene camera: 25 mm at (2.5, -9.5), level, vertical shift 0.15, clip end 30000. Set the resolution too
# 5. Ground. Rerun it whenever the camera, a tree or a bench moves
park_ground.run(path=(2.4, -14, 2.0, -6, 3.6, 2, 3.4, 10, 2.0, 17.4), eye=1.6)
# 6. Light, sky, lens
scene_mood.run(elevation=27, heading=-115, mood="none")
cloud_sky.run(cover=0.04, bank=0.25, veil=0.5, seed=7, visibility=25000)
camera_finish.run(look="modern", distort=0.004, glow_type="fog")
```

`scene_mood` is in `blender-weather-fx`. Render settings that held: AgX Medium High Contrast, exposure 1.5, 48 samples, denoising with albedo and normal, **diffuse bounces 6 and transparent bounces 24** so that crowns do not turn black inside.

## Composition

- Keep the camera level and use vertical shift. A tilted camera makes houses lean.
- Let a tree frame one side, a second kind of tree the other, and lead a path to a door.
- Sun from the side and behind the camera, 25 to 30 degrees high. Straight behind is flat. From the house side, the fronts go dark.
- Close every end of the street with hedges, trees or more houses. A bare strip of horizon gives the scene away.

## What viewers object to, and what fixes it

These come from four rounds of review on one scene.

| Seen | Cause | Fix |
|---|---|---|
| Crown is an even ball | Leaves fill one round volume | 18 masses of unequal size, each large one fed by its own limb. Thin the leaves in the shaded lower middle so limbs show |
| Crown falls into separate pom-poms | Masses only at limb ends | Spread the masses over the whole crown first, then steer the limbs into them |
| One arm pokes out | Growth followed a stray point | Compare each direction with its neighbours and cut what sticks out over 10 % |
| Bark looks like scales | Cell pattern | Furrows are the zero lines of stretched noise. They fork and close again |
| Bark looks pulled like toffee | Only vertical detail | Short cross cracks and flat flakes on the old lower trunk |
| Limbs as rough as the trunk | One bark for all ages | About 60 % less relief and a tighter pattern on limbs. Smooth twigs |
| Same root flare all round | Even waves | 4 to 6 roots of random strength, width and height, some running on through the soil |
| Branches look plugged in | Constant radius | Flare the first few centimetres of each branch |
| Leaves float | Stalk missing or too thin to see | Stalk from a twig node into the midrib. Measure the gaps |
| Leaves look like plastic | Flat, same both sides | Cup and curl, waxy top at roughness 0.27 to 0.35, matt pale underside at 0.65, about a third translucent, veins that block light, 4 % yellowing |
| Background trees lean alike | One tree copied | At least two or three seeds, random turn, tilt under 2 degrees, size within 10 % |
| Lawn is a carpet | One blade kind, even height | Clumps, thatch, clover, daisies, long grass at trunks and edges, bare soil where people step |
| Gravel ends in a line | Density cut by distance | Blend the density bands and make far stones fewer and larger |
| Neighbouring houses are twins | Same door kit | Vary lamp, letter boxes, handrail, stone and door by seed. Give sister houses other railings and window hoods |
| Shutters hit pipes or corners | Too many window columns | Check boxes for overlap. Drop columns before shrinking shutters |
| Cornice cuts into the next roof | No party wall | The higher house builds a capped wall. Tell each house its neighbours |
| Black outlines in stone | Joints too deep and dark | Grey mortar 5 mm deep, chipped edges |
| Windows look unglazed | Lamps outshine the reflection | IOR 1.52, roughness about 0.02, a different slight wobble per pane, dim lamps, something real opposite to reflect |
| New building on an old street | No water marks | Streaks from the outer sill corners, dirt under ledges, a damp foot of about 40 cm, green stains under each downspout, weeds in the wall joint |
| Clouds look like swirls of paint | Fibres bent too much | Long, nearly straight fibres in patches, `veil` 0.4 to 0.6 |

## Real sizes

| Thing | Size |
|---|---|
| Brick, joint | 215 x 65 mm, 10 to 12 mm |
| Window glass behind the wall face | 15 to 18 cm |
| Bench seat, length | 45 cm, 1.8 m |
| Street lamp | 4.4 m |
| Kerb, paving slab | 14 cm above the road, 40 cm |
| Lawn blade | 5 to 10 cm long, 2 to 4 mm wide |
| Linden, oak, birch leaf | 9.5, 10.5, 6 cm |
| Linden 12 m high | trunk 40 cm thick, about 100,000 leaves |

## Checks

1. Render each part alone from three distances first: whole, 3 m, and under 1 m.
2. `real_tree`, `terrace` and `park_ground` return counts. A rerun with the same settings must return the same numbers.
3. Judge brick at final size. Below about 1000 px it looks mottled, and that is the small picture, not the wall.
4. Look at the ground right under the bench, at the wall joint and at both ends of the street.
5. `realism_audit` calls the dull lead and zinc half metal. That is their oxide film and intended. `contact_check` can flag zinc collars on chimneys as floating. Look before moving them.

## Limits

- The street runs along X, and the lawn lies on its -Y side. Turn the camera, not the street.
- The ground exists only where the camera looks. A moving camera needs a rerun per shot, and the grass will differ.
- Window rows are very regular, and there are no people, cars or signs.
- Rear walls are simpler than fronts. Spring, autumn and winter trees build but have not been judged by eye.
- Turned rows (`--turn`) get no paving of their own: use them for the background.
