# Renaming agents

Kadan offers the agent's **Name** with **Save** in [Settings › Your agent](../settings/your-agent.md), which **Agent settings** on the [agent card](navigation.md#agent-card) in chat opens. Renaming changes the display name saved by Tsuchi. The permanent key, chats, drafts, files, personality records and selected pet stay with the same agent. Saving updates its name in Kadan without restarting the chat; other open views pick up the name after refreshing. Names cannot be blank.

Leaving without saving keeps the name unchanged. While saving, the field waits for the result. If saving fails, Kadan reports the problem, keeps what was typed, and quietly loads the name saved now; **Try again** saves the typed name over it. If the outcome is uncertain, Kadan checks whether the name was already saved before reporting a problem. A concurrent rename must not be silently overwritten. Closing the browser after saving starts does not undo a name already saved.

See [Conversation architecture](../../architecture/kadan/agent-conversations.md) for storage ownership and conflict handling.
