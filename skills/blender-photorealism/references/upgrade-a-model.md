# Upgrade a blocky model

For taking a low-poly or game model to a photograph. Always work on a copy. The game file stays as it is.

## Decide: keep, round or replace

| Part | Do |
|---|---|
| Right outline, sharp edges | Keep. Weld, dissolve flat faces, real Bevel modifier |
| Faceted dome, tank or pole | `round_parts --posts` |
| Main body with straight sides (hull, fuselage, car body) | Replace with a loft |
| Small crude block that stands for a machine (gun, winch, radar) | Replace. Bevels do not turn a box into a machine |
| Painted-on window, door or number | Replace with a real opening or a decal |
| Box stuck on a wall to suggest a door | Delete, then cut a recess: `hull_door` |
| Bar that ends in the air | Delete, then build a new one between two real points |

## Steps

1. `mesh_parts --object X --min-size 1` lists every loose piece with position and size. Note which ones go.
2. Remove those with `mesh_parts --box ... --delete`. Do it before placing new parts, because placing rays hit whatever is still there.
3. Fit the real dimensions first, then place human-size parts in true metres. Never scale doors and rails with the body.
4. Place parts by casting a ray onto the surface, not by typed heights. A curved deck or leaning wall is never where the old box was.
5. For braces and pipes, take both end points from the parts they join.
6. `contact_check --parts ... --base ...` must pass: nothing floating, nothing buried.
7. Look for leftovers of the old style: toy colours, single flat colours, details from another class or navy.

## Break up large plain walls

After form and surface are right, big empty walls are what still looks modelled. Add what the crew or owner needs there: a framed panel with bolts, a ladder, a cable run that starts and ends in a box, louvres, a lamp. Group them. Leave some wall empty.
