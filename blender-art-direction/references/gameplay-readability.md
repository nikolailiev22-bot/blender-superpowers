# Gameplay readability

Judge game art from the game camera, at its real pixel size, with its interface on top.

| Genre | Must read first | Modelling consequence |
|---|---|---|
| Strategy, city, colony | Building type, owner, state (damaged, building, selected) | Roof and top silhouette carry identity. Reserve one zone for team colour. Leave room for icons |
| Action, brawler | Attack direction, safe floor | Quiet floors, contrast rim on enemies |
| Shooter | Cover, routes, enemies | Cover at consistent heights (about 1.0 m crouched, 1.6 to 1.8 m standing), landmark in every sightline |
| Role-playing | Region, class, loot rarity | One shape motif per region. Rarity by silhouette **and** colour |
| Survival | Resource type, safe or unsafe | Distinct silhouette per resource, visible container state |
| Stealth | Light and dark lanes, sight cones | Visible light sources, floor materials that suggest noise |
| Puzzle, platformer | What moves, what kills, where feet land | Landing edges contrasted. Same look always means same behaviour |
| Metroidvania, roguelike | Exits, gates, secrets | Fixed door sockets, one repeated visual clue per ability |
| Soulslike | Enemy silhouette, shortcut landmarks | Vast background, simple values behind enemies |
| Racing, sports | Track edge, next corner, team | High-contrast kerbs, large shapes. Detail blurs at speed |
| Narrative, visual novel | Faces, focal prop | Reserve space for characters and text |
| Card, party, idle | Piece and state | Plain stage, loopable motion |
| Open world | Next destination | One unique skyline shape per region |

## Rules that hold across genres

- Colour alone fails for colour-blind players. Back every colour code with shape, position or an icon.
- Team colour needs its own area, not a tint over the whole model. Test it on snow, desert, forest and sea.
- Exaggerate the identifying part. A true-scale antenna or gun barrel vanishes on a map, so thicken it until it is at least 2 px wide.
- State changes need a silhouette change: scaffold, missing roof, smoke. A texture change is invisible at distance.
- Check at the smallest supported screen and the furthest zoom, not only the default.

## Isometric and tile sets

Lock camera, sun direction, tile size and pivot for the whole set and write them down. Camera angles are in [verified recipes](recipes-5x.md#isometric-cameras).
