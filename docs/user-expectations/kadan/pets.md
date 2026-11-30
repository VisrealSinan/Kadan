# Pets

Kadan lets users create or import an animated pet for each agent. Every agent starts with Kadan's shipped default animated pet, which includes core animations, sleep and activity animations, emotional reactions, and cursor-following look directions. Open **Edit pet** on the [agent card](navigation.md#agent-card) that opens when you click the pet in chat, or under the pet on an empty chat, to browse candidates and preview their animations and look directions. Creating or importing a candidate does not change the current pet. **Use pet** selects it for the agent identity, home and chat; **Use default pet** returns to Kadan's default pet.

If Kadan cannot load the selected pet, it reports the failure and offers **Retry** to load it again. The default pet remains visible until the selected pet is available.

In chat, the pet can react to the tone of the agent’s reply, show when the agent is reading, writing, working, or waiting for approval, and briefly animate during a periodic [Heartbeat](routines.md#heartbeat) check. Sleep and active work take priority over conversational moods. When a reaction ends, the pet settles back to idle and can follow the cursor again. Double-clicking an idle pet gives a brief playful reaction while opening the agent card as usual.

Under **New pet**, describe the character and art style, then choose **Create pet**. Hikari generates the artwork in 30 steps. It makes one still image of the character, then uses it and built-in pose templates to make 29 strips for animations and look directions. Tsuchi saves the progress and results. Creation can wait for models or available hardware. Closing the dialog does not cancel it. Only one creation or repair can be active for an agent at a time.

Existing pets and creations made with earlier per-frame methods keep their original method and saved artwork; resuming or repairing a candidate keeps its method and saved artwork. **Edit pet** groups previews under **Core**, **Sleep & Activity**, **Emotions**, and **Look directions**. Preview the candidate before selecting it.

**Add new expressions** uses the original artwork from an eligible older pet you created in Kadan. It makes a new candidate with the additional animations and keeps the earlier animations and look directions intact. Your current pet stays in use until you choose **Use pet** on the new candidate.

**Cancel creation** can remain pending while inference finishes cleanup. Failed, cancelled or interrupted creation can be resumed explicitly, reusing completed steps. A failed job must leave the current pet unchanged. After an uncertain submission, reopen the candidate list and check saved progress before creating another job.

**Import** accepts a supported spritesheet, a folder containing its pet description and sheet, or a ZIP of that folder. Imports require no inference and become candidates for explicit selection. Older sheets use the animations they already have when a newer reaction is missing. A small **Zzz** appears when the pet is asleep or dreaming. Cursor following requires a sheet with look directions. Invalid packages produce an error.

For generated candidates, **Repair** creates a revised candidate while keeping the other saved animations (or frames, for earlier pets) and the previous candidate. Describe the problem, regenerate, then preview before selecting the revision. Imported pets do not support repair. Successful generation does not guarantee consistent appearance or motion; users judge the preview.

Trashing artwork used by the selected pet clears its selection. Restoring that artwork does not automatically select the pet again.
