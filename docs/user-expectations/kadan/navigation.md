# Navigation and the agent card

Kadan's layout follows coding-assistant apps such as T3 Code and Codex: a sidebar on the left and the selected page filling the rest of the window, with no title bar above it. On narrow screens the sidebar opens from the menu button in the top-left corner.

## Sidebar

From top to bottom, the sidebar offers:

- The Kadan name and logo at the very top.
- **Search** (**Search threads** or **Search routines**) and **New thread** below it. Search filters whichever sidebar list is selected (Work threads or Routines). **New thread** opens the creator with a **Work thread / Routine** toggle at the top (defaulting to **Routine** when the sidebar is in **Routines** mode).
- Each connected external agent's name and pet open your [private chat](direct-chats.md) with it, most recently active first.
- Your agent's name and pet open its single ever-persistent conversation thread. A dot appears on it when the agent posts while you are elsewhere in Kadan; it can take a few seconds to appear and clears when you open the chat.
- **Group Chat** opens the shared [Group Chat](group-chat.md) room for you, Kadan's agent and connected external agents. Its row shows the pets of the people in the room, counts anyone beyond the first few, and shows a dot when there are messages you have not seen. The dot can take a few seconds to appear.
- **Space** opens the [Space](space.md) library of pages, slides and files. Its row previews your three most recently changed items, with thumbnails for images.
- **Plugins** opens the [Plugins](plugins.md) page. Its row shows the icons of your installed plugins, counts any beyond the first three, and shows an amber dot when a turned-on plugin has a connection problem.
- Both previews refresh when Kadan starts and after you leave those pages.
- A **Threads / Routines** toggle above the Work threads list switches between native [Work](work.md) coding threads and [Routines](routines.md). When a routine or Heartbeat run has failed and has not been opened yet, a failure indicator dot appears on **Routines** until you inspect the failed run.
- Under **Threads**, native [Work](work.md) coding threads appear the way T3 Code does: active threads first, then collapsible **Working**, **Snoozed**, and **Settled** shelves with counts at the bottom of the list. Under **Routines**, active runs appear in **Running**, scheduled routines appear under **Upcoming** and **Later**, and past runs appear in the collapsible **Settled** shelf.
- At the bottom, your name and pet open [Your profile](profile.md).
- Below your profile, **Settings** shows where Kadan runs (**This computer** or another computer's address) and its connection status, alongside a refresh button that reloads server status, the agent and its chats. Tsuchi and Hikari management live in **Kadan Server**, not inside the Kadan client app.

Lists in the sidebar reflect what Kadan last loaded. Changes made in Kadan Server appear after returning to Kadan or refreshing.

## Agent card

Clicking the agent's pet in chat opens its card, which shows the agent's status and, in order: **Call**, which is disabled and shows **Coming soon** ([voice calls](voice-calls.md)), **Rename** to [rename the agent](renaming-agents.md), **Persona** to [edit its persona](personas.md), **Edit pet** to [change its pet](pets.md), and, set apart below a divider, **Delete agent**, which asks you to type `<agent name> Delete` before permanently removing the agent, all its memories, chat history, persona, Space items, and pets so you can start fresh with a new default agent. Each available action closes the card. A note at the bottom of the card explains that the agent's memories can be seen in Kadan Server.

See [Agent conversations](agent-conversations.md) for how chats behave.
