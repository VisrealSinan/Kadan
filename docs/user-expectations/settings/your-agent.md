# Your agent

**Settings › Your agent** gathers everything about the AI agent in one place. The agent card in chat opens it with **Agent settings**, and **See memories** on that card opens Memories directly.

From top to bottom:

- **Name and pet.** The agent's pet with **Change pet**, and a **Name** field with **Save**. See [Renaming agents](../kadan/renaming-agents.md) and [Pets](../kadan/pets.md).
- **Personality.** "How {name} acts and talks." A text box with **Save**, and **Undo changes** while there are unsaved edits. See [Personas](../kadan/personas.md).
- **Memories**, **Chat history** and **Trash** open inside the section, with a **Your agent** button to go back.
- **Backup** with **Download backup**.
- **You**: your own pet with **Change pet** and **Your name** with **Save**. Your name and pet appear on your Group Chat messages. See [Your profile](../kadan/profile.md).
- **Delete {name}** permanently deletes the agent and everything it saved.

While Kadan can't reach its storage, the name, profile and delete controls are turned off.

The same memories, personality, chat history, Trash and backup also have their own page in a browser, shown with the agent's name and pet and tabs for **Memories**, **Personality**, **Chat history**, **Trash** and **Backup**. Both places behave as described below.

## Personality

Saving keeps every earlier version. **Earlier versions**, collapsed by default, lists them; **View** previews one and **Restore** makes it the current one without erasing history. If the personality changed somewhere else, saving fails, the current version loads quietly, your typed text stays, and **Try again** saves it on top. See [Personas](../kadan/personas.md).

## Memories

Lists what the agent chose to remember, newest first, with search. Opening a memory lets you fix its title and text and **Save**; changes take effect on the agent's next reply. **Move to Trash** asks first, then moves the memory to Trash, where it can be restored. If the memory changed somewhere else since it was opened, saving fails, the saved version loads quietly, your typed text stays, and **Try again** saves it on top. See [Agent memory](../kadan/memories.md).

## Chat history

Shows your chat with the agent, newest messages last, with a button that shows earlier messages in long histories. Kadan asks before deleting a message; once deleted, it is gone for good. If removing fails, for example because the chat changed since it was opened, **Try again** reloads the chat so you can try once more. Chatting continues in the chat itself.

## Trash

Lists removed memories, personality versions, pages, slides, chats, folders and files, newest first, with **Restore**. Items in Trash keep their contents and files and are hidden from the agent. Restoring can fail when something it depends on is also in Trash; **Details** on the problem says what to restore first. There is no way to permanently empty Trash here. See [Trash](../tsuchi/trash.md) and [Restore](../tsuchi/restore.md).

## Backup

**Download backup** saves a copy of everything the agent has saved. Downloading it changes nothing in Kadan. See [Export](../tsuchi/export.md).

## Deleting the agent

**Delete** asks you to type the agent's name, in any letter case, before it deletes the agent along with its memories, chat history, personality, Space items and pets. This can't be undone. Kadan then starts fresh with a new agent.
