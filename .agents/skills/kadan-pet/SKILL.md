---
name: kadan-pet
description: Create, repair, import, or upgrade an animated pet for a Kadan agent. Use for per-agent pet artwork and eight-column sprite atlases in the Kadan desktop app.
---

# Kadan pet

Use Kadan's **Edit pet** to create, preview, select, import, repair, or upgrade a candidate. For manual atlas authoring, see [Kadan expressive pets](../kadan-pet-v3/SKILL.md). Its in-place package workflow applies to files you author outside Kadan. Kadan's editor creates a separate upgrade candidate.

## Atlas and package

Use eight columns of 192 × 208 cells. Leave unused cells fully transparent. The v3 atlas is 1536 × 6032 with 29 rows. Rows 0–8 keep Codex v1's core animations and rows 9–10 keep the v2 look directions clockwise from up. Rows 11–16 add lifecycle, sleep and activity. Rows 17–28 add conversational emotions. Use the [row and timing tables](../kadan-pet-v3/SKILL.md#atlas-contract) for the appended rows.

Package the lossless RGBA atlas with a manifest.

```json
{
  "id": "my-pet",
  "displayName": "My Pet",
  "description": "One short sentence",
  "spriteVersionNumber": 3,
  "spritesheetPath": "spritesheet.webp"
}
```

Kadan also imports v1 (1536 × 1872) and v2 (1536 × 2288) sheets. These use available animations as fallbacks and show a sleep indicator for sleeping and dreaming. Cursor following requires look rows.

## Create, review and repair

- Under **New pet**, describe the character and style. Kadan uses Hikari's FLUX.2 Klein 4B in `template_strips` mode. It generates a neutral still and then 29 pose-template-guided strips conditioned on the saved still. Kadan removes the magenta background, slices the strips and packs the atlas.
- Preview **Core**, **Sleep & Activity**, **Emotions**, and **Look directions** in **Edit pet**. Play each animation at display size. Check that the character stays recognizable and that movement and gaze read clearly. Look for clipping, empty frames, jitter and visible color spill. Structural checks can validate the sheet layout. Visual review establishes whether the artwork works in motion.
- Use **Repair** to regenerate a row in a new candidate while retaining the still and other completed artwork. Saved per-frame jobs retain their original mode for resume and repair. Use **Resume** on an interrupted candidate to keep completed work.
- Use **Add new expressions** on a ready generated v2 candidate with saved original artwork. Kadan reuses the original still and preserves rows 0–10 pixel for pixel, then generates rows 11–28 in a new candidate. The parent remains available with its original artwork.
- Select a candidate with **Use pet**. **Use default pet** restores the shipped 29-row pet, `services/frontend/public/kadan-default-spritesheet.png`, which includes all animations and look directions.

See the [pet generation architecture](../../../docs/architecture/kadan/pet-generation.md) for job persistence, API contracts, and expression playback. Automated validation uses unit tests and image fixtures without running inference.
