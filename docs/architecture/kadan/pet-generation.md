# Pet generation references

Kadan coordinates pet creation, Hikari runs image inference (`flux.2-klein-4b`), and Tsuchi owns candidates, immutable artwork and provenance, leases and progress. See the user expectations for [pets](../../user-expectations/kadan/pets.md).

## Creation modes and compatibility

Creation accepts `reference_mode: template_strips | single_image | character_sheet`, defaulting to `template_strips` for new creations. Historical saved jobs in Tsuchi without a `reference_mode` field deserialize as `single_image` (`total_steps = 74`) so existing candidates, imports and active/failed legacy jobs remain intact without a database migration. The mode is part of the creation UUID's idempotency contract and cannot change during updates. Revisions inherit their parent's `reference_mode`.

## Atlas contract

New pets use the append-only v3 atlas, a 1536 × 6032 RGBA image of eight columns by 29 rows with 192 × 208 cells. Exported packages declare `spriteVersionNumber: 3` in `pet.json`. Rows 0–8 retain the Codex v1 layout and timing, and rows 9–10 retain the Codex v2 look directions. A v2 upgrade preserves the decoded RGBA bytes of all 11 rows, including RGB under transparent pixels. Rows 11–16 add lifecycle, sleep and activity animations. Rows 17–28 add conversational emotions. See the [row and timing tables](../../../.agents/skills/kadan-pet-v3/SKILL.md#atlas-contract).

## Template-strip workflow (`template_strips`)

Kadan checks in 30 pose template PNGs on flat `#ff00ff` under `services/kadan/kadan/api/pet_templates/`:

- `still.png` (`768×832`): front-facing neutral pose template.
- 29 horizontal animation/look strip templates (`1536×512`). The compatible prefix contains `idle`, `running-right`, `running-left`, `waving`, `jumping`, `failed`, `waiting`, `running` (with the shared terracotta potted green sprout working motif), `review`, `look-0` (0°–157.5°), and `look-1` (180°–337.5°). The remaining 18 templates cover rows 11–28.

Generation runs in 30 checkpointed steps:

1. **`base` (serial, `768×832`):** Calls Hikari `POST /v1/images/edits` (`mode: "reference"`, `image: still.png`) to transfer the user's character prompt onto the neutral still pose. `prepare_still` chroma-keys `#ff00ff`, removes enclosed pure-magenta pockets, despills fringe pixels, and verifies clear margins.
2. **29 row strips (`1536×512`, batched through Hikari's cohort loop):** Calls Hikari `POST /v1/images/edits` (`mode: "reference"`, `image: <row_template>.png`, `reference_images: [compose_on_magenta(base)]`). `prepare_strip` cuts out the strip and validates that `slice_strip` finds all `row.frame_count` non-blank silhouettes with distinct animation frames.
3. **Atlas assembly:** `assemble_atlas_from_strips` splits each prepared `1536×512` strip along minimum-ink column valleys into `row.frame_count` segments, computes one shared scale per row (preserving vertical lift for `jumping` and `running-*`, pinning grounded rows to a shared floor `baseline_y = 202`), packs each frame into a `192×208` cell on the v3 RGBA canvas, zeroes transparent RGB channels, and encodes lossless WebP (`exact=True`).

For `template_strips` candidates, repair requests target whole animation/look rows (and also map legacy `row/frame` names to their parent row strip), retaining `base` and all other saved strips. Neither `base` nor legacy `character-sheet` can be replaced through repair.

## Upgrading a generated v2 pet

`POST /api/agents/{key}/pets/{pet_id}/upgrade-v3` creates a separate candidate from a ready generated v2 pet with a saved `base` still. Tsuchi checks the parent version and uses the caller's upgrade ID for idempotency. The child starts with its reused `base` step complete and references the parent's atlas via `preserved_atlas_id`. It generates 18 new strips for a total of 19 steps. Assembly copies rows 0–10 byte-for-byte in decoded RGBA and fills rows 11–28 from the generated strips. The parent remains intact, and the user selects the child explicitly.

A later repair can regenerate a specific preserved row. The revision records that row and its correction prompt in `preserved_row_repairs`, adds a generation step, and copies the remaining preserved rows as before.

## Legacy per-frame modes (`single_image` / `character_sheet`)

Existing 12-step v2 template-strip jobs retain their layout and step count on resume and repair. Existing `single_image` (74 steps: `base` + 73 frames) and `character_sheet` (75 steps: `character-sheet`, `base`, + 73 frames) jobs remain supported in Tsuchi and Kadan so saved candidates can still be resumed or repaired.

## Shipped default pet

The frontend serves `/kadan-default-spritesheet.png` (`services/frontend/public/kadan-default-spritesheet.png`, `1536×6032` v3 RGBA atlas) as the default pet for every agent without a selected custom pet.

## Live expressions

After a user-triggered chat run completes with a delivered reply, Kadan's runner schedules expression evaluation in the background. Hikari's `POST /v1/decisions` scores the persona and dialogue excerpts in one forward pass, with zero generated tokens and the chat KV cache preserved. A `Choice` selects an emotion or neutral, and a `Score` rates intensity from 0 to 3. Neutral or zero intensity yields no expression. Intensities 1, 2 and 3 last 2.5, 7.0 and 15.0 seconds respectively. A newer turn preempts evaluation for the agent. Timeouts, errors and unusable answers are skipped without delaying the reply.

Deterministic hooks use zero Decisions calls. Kadan publishes `reading` and `writing` for recognized tool actions. Tsuchi publishes `startled` for approval requests and Heartbeat wake events, and `proud` for completed routines. The frontend plays `happy` on an idle double-click. The Work harness does not call Decisions for expressions.

Tsuchi holds transient `PetExpressionState` values in memory, following the `heartbeat_pulses` pattern without writing expression updates to SQLite. Each value carries its state, intensity, source, set and expiry timestamps, and optional conversation scope. Kadan exposes it in `GET /api/agents/{key}/heartbeat`, chat `RunSnapshot`, and `GET /api/agents/{key}/pet-expression`.

The frontend gives live sleep states first priority, then tool activity and other active work, then a timed Decision emotion for the current conversation, then the Heartbeat pulse, and finally idle with cursor following when supported. The renderer resolves states missing from v1 and v2 sheets as follows.

| Available animation | Fallback for |
| --- | --- |
| Idle | Sleeping, dreaming, stretching, caring |
| Waiting | Drowsy, shy, startled, annoyed |
| Running | Reading, writing |
| Jumping | Happy, excited, laughing |
| Waving | Proud, flirty, smug |
| Review | Confused |
| Failed | Sad |

Older sheets add a `Zzz` indicator for sleeping and dreaming. Layered or rigged renderers such as Live2D can consume the same renderer-agnostic `PetExpressionState` stream and map states to their own poses and transitions. The runner and Tsuchi do not need to know how a pet is drawn.

## Verification

Unit tests mock inference and exercise template loading, strip slicing, mode persistence, multi-reference routing, retries, recovery and atlas assembly. Image checks establish structure only: they cannot prove one character, correct pose, identity consistency or better quality. Those claims require owner review of real generated artwork; no model inference is part of these checks.
