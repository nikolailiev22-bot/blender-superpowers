# Blender Superpowers

**32 skills · 66 command-line tools · Blender 5.3 · Claude Code & Codex**

Give your coding agent a Blender scene and a brief. It can work on a copy in the background, render previews, and inspect the exported file for problems that are easy to miss in the viewport.

Start with [Blender Director](blender-director/SKILL.md) for a project that spans several steps. Use [Blender Core](blender-core/SKILL.md) to find a tool or check your Blender installation.

## Courtyard study

<p align="center">
  <img src="examples/courtyard.png" width="100%" alt="Sunlit courtyard with a mature tree, park bench and brick apartments">
  <br>
  <img src="examples/bench.png" width="49%" alt="Grass-level view across the lawn toward the bench and apartments">
  <img src="examples/brickwork.png" width="49%" alt="Close view of brickwork, stone trim and paving along the building">
</p>

**Three views of one environment, rendered in Blender Cycles.** The wide shot shows how the tree shades the lawn. The low angle brings the grass into focus, and the close-up shows the transition from brick to stone to paving.

Explore [environment building](blender-environment-kits/SKILL.md), [camera framing](blender-camera-framing/SKILL.md) and [materials](blender-pbr-materials/SKILL.md).

## Two prompts to try

### Animate a desk fan

> Open `fan.blend` and save a working copy. Spin the separate Rotor object once every two seconds at 24 fps. Keep the hub fixed. Check that the rotor actually moves and that its speed stays constant across the loop. Render four quarter-turn previews.

[Animation tools](blender-animation/references/rigid-loops.md) can create the repeating action and measure pivot drift. A frozen rotor would match at both ends, so the motion check matters.

### Catch a broken game export

> Compare `robot.glb` with `robot-approved.glb`. Check that the base color textures are still embedded and the Walk clip has the same duration and targets. List any differences and leave both files untouched.

[GLB delivery checks](blender-export-pipelines/references/glb-delivery.md) inspect the exported data directly. They can flag a missing texture even when the material name survives.

## Install

Use Python 3.9+ and a local Blender installation. Put `blender` on your PATH or set `BLENDER_EXE` to the full executable path. No Blender add-on is required for background jobs.

1. [Download the ZIP](https://github.com/nikolailiev22-bot/blender-superpowers/archive/refs/heads/main.zip) and extract it, or run `git clone https://github.com/nikolailiev22-bot/blender-superpowers.git`.
2. Copy the **32 folders** at the repository root (`blender-*` and `world-on-edge-map-art`) into one destination below. Create the directory if needed. Keep the skill folders together with `LICENSE` and `PACK-GUIDE.md` and compare any existing files before replacing them.
3. Start a new session in your project and try the command below.

| Agent | This project | All your projects | First prompt |
| --- | --- | --- | --- |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/blender-core Check my Blender version` |
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$blender-core Check my Blender version` |

For example, a project install in Codex should give you `.agents/skills/blender-core/SKILL.md`. When following examples that use `.claude/skills/`, substitute your chosen directory.

## Verify the download

From the repository root, run these commands with `python` or `python3`.

```sh
python blender-core/tests/check_pack.py
python blender-core/scripts/run_in_blender.py --tool env_report -- --limit 5
```

The first command validates the pack. The second starts Blender in the background and reports the active build. See the [pack guide](PACK-GUIDE.md) and [v3.1 test notes](REVIEW-v3.1.md) for more checks.

## Credits and license

Blender Superpowers builds on [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills) and [arjun988/blender-skills](https://github.com/arjun988/blender-skills). The [source history and original notices](PACK-GUIDE.md#provenance) document the contributions and changes. Distributed under the [MIT License](LICENSE).
