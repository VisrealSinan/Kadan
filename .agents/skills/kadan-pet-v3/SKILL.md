---
name: kadan-pet-v3
description: Create a Kadan v3 expressive pet or upgrade an existing Codex v2 pet in place while preserving its original animation and look rows.
---

# Kadan expressive pets

First load `~/.codex/skills/hatch-pet/SKILL.md`. Follow its identity-reference, deterministic assembly, and visual QA instructions for rows 0–10. Use its installed resources in place.

## Atlas contract

A v3 pet folder contains `pet.json` with `spriteVersionNumber: 3` and `spritesheetPath: "spritesheet.webp"`, and a lossless RGBA WebP atlas measuring 1536 × 6032. The grid is eight columns by 29 rows of 192 × 208 cells. Rows and columns are zero-indexed. Start each animation in column 0 and leave unused cells fully transparent.

This is an append-only format. Rows 0–8 keep the Codex v1 geometry and timing. Rows 9–10 keep the Codex v2 clockwise look directions, starting at up. Copy all decoded RGBA pixels of the v2 atlas into rows 0–10 exactly, including alpha and hidden RGB. Lossless WebP encoding must preserve hidden RGB too. For Pillow, use `lossless=True, exact=True` and compare decoded pixels after saving.

### Lifecycle, sleep and activity

| Row | Animation | Frames | Durations (ms) | Motion |
| --- | --- | --- | --- | --- |
| 11 | drowsy | 6 | 220, 180, 260, 220, 180, 260 | Heavy half-lidded eyes, big yawn, sleepy head nod |
| 12 | sleeping | 6 | 320, 260, 260, 320, 260, 260 | Curled up or tucked in, closed eyes, slow peaceful breathing |
| 13 | dreaming | 6 | 280, 200, 180, 280, 200, 240 | Curled up asleep, subtle twitch, glowing dream cloud or sparks |
| 14 | stretching | 6 | 180, 180, 260, 220, 180, 240 | Big arms-up, arched-back wake-up stretch and relaxed settle |
| 15 | reading | 6 | 220, 180, 180, 220, 180, 220 | Nose in a tiny open book or scroll, eyes scanning |
| 16 | writing | 6 | 150, 150, 150, 150, 150, 240 | Intently scribbling on a tiny notepad with a quill |

### Conversational emotions

| Row | Animation | Frames | Durations (ms) | Motion |
| --- | --- | --- | --- | --- |
| 17 | happy | 6 | 140, 130, 130, 140, 130, 220 | Bright closed-eye smile, cheerful bounce or shimmy, tiny joy sparkles |
| 18 | proud | 6 | 180, 150, 160, 180, 150, 260 | Chest puffed, hands on hips, confident chin-up grin |
| 19 | excited | 6 | 110, 110, 110, 110, 110, 180 | Rapid bouncy hops, starry eyes, raised waving arms |
| 20 | laughing | 6 | 120, 120, 120, 120, 120, 220 | Head tilted back, giggling shake, happy squeezed eyes |
| 21 | flirty | 6 | 180, 160, 180, 180, 160, 260 | Playful wink, gentle blush, tiny heart or sparkle, slight hip or head tilt |
| 22 | shy | 6 | 180, 160, 160, 180, 160, 260 | Deep blush, fidgeting fingertips, bashful glance away |
| 23 | caring | 6 | 200, 180, 180, 200, 180, 260 | Soft warm smile, leaning in or opening up into a comforting posture |
| 24 | confused | 6 | 180, 160, 180, 180, 160, 260 | Tilted head, furrowed brow, quizzical look, tiny question mark |
| 25 | startled | 5 | 100, 120, 140, 140, 220 | Quick upward hop, wide eyes, tiny exclamation mark, quick settle |
| 26 | smug | 6 | 180, 160, 160, 180, 160, 260 | Cheeky side-eye smirk, mischievous chuckle or paws rubbing together |
| 27 | sad | 6 | 220, 200, 220, 220, 200, 280 | Droopy posture or ears, watery downcast eyes, slow sigh |
| 28 | annoyed | 6 | 160, 140, 160, 160, 140, 240 | Puffed cheeks or crossed arms, furrowed brow, grumpy huff or tap |

## Create or upgrade

- **Fresh creation.** Use hatch-pet to generate and verify the complete v2 atlas in staging. Keep the approved canonical character reference and use it for every new row. Use the verified v2 atlas as the preserved prefix of the v3 package.
- **In-place upgrade.** Read the existing `pet.json` and `spritesheet.webp`. Check for version 2 and validate the decoded 1536 × 2288 sheet with hatch-pet. Keep a backup of both files. Crop the neutral idle cell at row 0, column 0 as the canonical character reference. Generate only rows 11–28. Keep the same pet folder, ID, name, description, and any other manifest fields. Change the version to 3 and keep the atlas path pointing to `spritesheet.webp`.

Generate one coherent pose strip per new row from the canonical reference. Keep the design, palette, line weight, proportions, and costume consistent. Use the same prop design language for the reading and writing rows. For magenta-key strips, use a flat `#ff00ff` background with a clear vertical gap between each pair of frames. Use the approved anatomy and scale in the neutral cell to judge cropped, reclining, and prop-heavy poses.

Extract frames and place them in the atlas deterministically. Use one consistent scale across a row and register the body to the neutral pose. Set `baseline_y = 202` in cell coordinates, with grounded contact ending just above that line. Preserve lift relative to that baseline for `jumping`, `running-right`, `running-left`, `excited`, `startled`, and the `happy` bounce. Keep a curled sleeper at character scale and let the lower pose occupy less height.

Inspect each row both at 192 × 208 and in timed playback. Faces, gestures and props should read at a glance. Keep accessories and effects within the cell and clear of the face. Reject clipping, merged or empty frames, repeated poses, garbled anatomy, extra limbs, identity drift, text labels, halos, holes and unintended changes in scale or footing. Repair the whole strip when needed to preserve motion continuity. Apply key cleanup only to the new cells and clear RGB under zero alpha there.

Start assembly with a zeroed RGBA 1536 × 6032 image. Paste the decoded v2 atlas at the origin without an alpha mask. Paste each cleaned new frame at `(column * 192, row * 208)`. Stage the lossless WebP and manifest together. Reopen them, check the dimensions, row counts, unused cells, timing order, and version. Compare the decoded RGBA prefix with the v2 source byte for byte. Review a contact sheet and timed previews of the new rows before publishing. For an in-place upgrade, replace the original files only after staging passes QA. Restore both originals if replacement fails.
