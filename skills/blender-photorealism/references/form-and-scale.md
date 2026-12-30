# Form and scale

A model reads as rigid when its sections are boxes, its long lines are straight and every edge has the same sharpness. Fix those before touching materials.

## Shape

- **Loft, do not extrude.** Hulls, car bodies, fuselages and furniture change section along their length. Define 5 to 9 sections and interpolate. A box with bevels stays a box.
- **No long line is straight.** Decks rise toward the bow (sheer), roofs crown for drainage (about 1 to 2 % of the width), facades step, cables sag.
- **Taper and lean.** Walls of ships and towers lean inward, a hull is narrower at the water than at the deck (flare).
- **Three sizes of form.** Large volumes, medium parts at 1/5 to 1/20 of them, small parts below that. Most blocky models have only the first.
- **Uneven spacing.** Real equipment clusters where people work and leaves other areas empty. Even spacing looks generated.
- **Thickness.** Plates, window frames, roof edges and flags have an edge the viewer can see.

## Edges

The highlight on an edge tells the material. Use the true radius:

| Edge | Radius |
|---|---|
| Machined metal, glass edge | 0.2 to 1 mm |
| Folded sheet metal, plastic housing | 1 to 4 mm |
| Welded ship plate corner, cast metal | 10 to 60 mm |
| Concrete, masonry arris | 5 to 20 mm |

Below about a third of a pixel, the radius does nothing in the picture. In that case a slightly larger one (up to one pixel) is a fair cheat, because a real lens also spreads that glint. Use a Bevel modifier when the outline shows, or the edge radius of `realism_pass` when only the shading matters. Imported low-poly parts must first be welded by distance and dissolved to flat faces, or the bevel follows every triangle.

Curved parts need enough sides: at least one segment per 3 to 4 pixels of outline, otherwise a dome shows corners.

## Parts of known size

The eye reads size from things it knows. Without them a 160 m ship looks like a toy.

| Part | Size |
|---|---|
| Door in a building | 0.9 x 2.1 m |
| Ship's watertight door | 0.75 x 1.7 m, sill 0.25 m |
| Guard rail | 1.05 m high, posts every 1.5 m, 3 lines |
| Ladder | 0.4 m wide, rungs every 0.3 m |
| Storey | 3 m homes, 2.6 to 2.8 m ships, 3.8 m offices |
| Raft canister | 1.5 x 0.7 m |
| Lifebuoy | 0.75 m across |

Place them where they are used: a door needs floor in front of it, a rail needs a drop behind it. `guard_rails` tests for that.
