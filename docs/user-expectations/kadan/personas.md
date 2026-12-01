# Personality

Each agent in Kadan has one saved personality: written instructions describing how it acts, talks, and works with you. Your agent can read and update its own personality during chat, and you can edit it directly under **Personality** in [Settings › Your agent](../settings/your-agent.md) (reachable from **Agent settings** on the [agent card](navigation.md#agent-card)). **Tsuchi** stores the personality and its version history.

## Getting started

A brand-new agent begins with a starter personality containing six `TODO` prompts (its name, your name, vibe and tone, role, communication style, and appearance) plus brief onboarding guidance. As you chat, the agent renames itself once when you give it a name, gathers the remaining preferences before saving its finished personality and removing the onboarding section, and relies on background memory extraction after brief pauses to save durable facts such as your name (and fill in remaining onboarding details if chat pauses).

Later text replies reflect the agent's name and saved personality. Asking for a change in chat does not guarantee it was saved, and a personality guides behavior without guaranteeing that the model follows every instruction.

Queued messages use the latest saved personality when they start; replies already running or resuming keep the instructions they started with, so saving does not change an in-progress reply.

## Editing and version history

The editor is a single text box with **Save** (plus **Undo changes** while you have unsaved edits):

- Every save preserves the previous version under **Earlier versions**. Choose **View** to preview an older version or **Restore** to make it current without erasing history.
- Any failed save is reported clearly. If someone edited the personality elsewhere after you opened it, saving stops instead of overwriting those changes: your draft stays in the box, Kadan loads the latest saved version so you can compare it under **Earlier versions**, and only choosing **Try again** saves your text over it.
- After an interrupted save, the agent checks the saved personality rather than automatically repeating the write. Stopping work does not undo a save already in progress.
- If the personality record is in Trash, new text replies report the problem until it is restored—Kadan never silently swaps in another personality.

A personality adds instructions; it does not change the AI model or clear chat history. Unsaved edits can be lost if you reload the page or close the editor. See [Tsuchi personas](../tsuchi/personas.md) for storage controls and [Persona instructions](../../architecture/kadan/personas.md) for the persistence and reply contract.
