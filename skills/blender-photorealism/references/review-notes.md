# Review notes

Faults that came up while a real ship was reviewed round by round, in about the order a viewer noticed them.

| What the viewer says | Usual cause | Fix |
|---|---|---|
| "Too rigid", "blocky" | Box sections, equal sharp edges | Loft the body, round by true radius |
| "Looks like a miniature" | No parts of known size, waves too large, blur | Rails, doors, ladders. Sea from wind speed. No depth of field |
| "Uniform paint" | One colour and one roughness | Plates, repaint patches, roughness 0.25 to 0.65 |
| "Black windows" | Dark faces instead of openings | `window_band` |
| "Dark notches in the trim" | Two parts share one surface, so they cut into each other | End one part cleanly against the other and set it 2 cm back |
| "Floating strut" | Ends typed by eye | Ends taken from the parts it joins, then `contact_check` |
| "Sticking-out box" | A door made as a block | Recess with frame and seams |
| "Flat mirror sea" | Small slopes missing | `ocean_surface`, and look at a full-size crop |
| "Knife-sharp horizon", "sterile sky" | No air, no clouds | `cloud_sky` |
| "Swirls of paint in the sky" | High cloud bent too strongly | Straight fibres, `veil` near 0.5 |
| "Coarse noise in the sky" | Added film grain, not too few samples | Grain near 0.004 |
| Spray looks like specks | Droplets larger than a pixel | Many more, much smaller droplets |

## Colour under a warm sky

- Judge paint in the finished light, not in the viewport. Golden haze adds warm light over every distant surface. A neutral grey hull came out olive, so its paint had to be bluer than the target: linear (0.120, 0.172, 0.245) read as cool haze grey.
- Then set the camera's white balance, as a photographer would. 6000 K instead of 6500 K cooled the shade and kept the gold in the clouds.
- Low sun turns glass tan, because glass shows the sky behind the camera. Tint the reflection as well, as coated glass does.
- After changing a colour, check everything that should match it: doors, covers, panels.
- Shade needs its own colour. If the shaded side is brown, more blue sky has to reach it, or the paint is too warm.

## Work in drafts

1. Draft at 800 to 960 px and 14 to 16 samples. It is enough for form, light and colour.
2. For foam, spray, rigging and glass, render a **border crop at the final resolution**. Small drafts hide faults in them, and ripples and clouds adapt to the resolution.
3. Test two suns or two skies side by side before polishing one.
4. Look from at least three places: the main view, a close view and a high view. Faults hide from the main camera.
5. Final at 1920 px with 48 samples and denoising took about 9 minutes on two processor threads.
6. View the final at full size and write down what still looks false. If the list is short and specific, the picture is nearly done.
