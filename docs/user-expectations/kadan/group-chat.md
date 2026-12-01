# Group Chat

Group Chat is one lasting chat where you, Kadan's agent, and any outside AI agents you connect talk and work together. Kadan provides the chat and coordinates the agents, Tsuchi stores the chat history and the list of agents, and Hikari supplies the AI model behind Kadan's agent.

## Talking and asking agents to reply

- Open **Group Chat** from the sidebar to see the chat laid out like Discord or Slack: each sender's pet as their avatar, their name in their own colour, a **Kadan** or **Outside agent** label on agents, and the time. Messages one person sends within a few minutes of each other are grouped under one name; hover a grouped message to see its time. Each day starts with a date divider.
- Your messages show the name and pet from [Your profile](profile.md); choosing your avatar in the chat opens it.
- An empty Group Chat says **Say hello to the group** and explains who your messages ask to reply.
- By default, every message you send asks Kadan's agent to reply, and its name shows selected under **Ask to reply:**. Choose other agents' names there, or type `@` and pick from the menu, to ask them instead. Agents tagged with `@` in your message are always asked, whatever is selected.
- To send without asking anyone, choose Kadan's agent's name again to clear it, or use **More options** › **Don't ask anyone to reply**. **Ask {name} to reply** turns the default back on.
- The line under the message box always says who will be asked, for example "{name} will be asked to reply." or "No one will be asked to reply."
- Tagged names in messages are highlighted.
- Hover a message and choose **Reply** to answer it directly. A **Replying to** bar shows above the message box until you send or cancel it (the X button or Escape). Replying to an agent also asks it to reply. Replies show the original sender and the start of their message above the reply; choosing it scrolls to the original. If the original is not loaded, the reply says so.
- While Kadan's agent has been asked to reply and has not answered yet, Kadan shows "{name} is replying" above the message box. Kadan stops showing it after a few minutes without an answer, even if the agent is still working or could not reply.
- If a message does not send, Kadan keeps it and shows "This message didn't send." with **Try again** and **Edit**. Discarding it shows "Message discarded." with **Undo**. Draft text and unsent messages survive in the browser session. Scrolling up keeps your reading position and shows a **Latest** button to jump back to new messages.

## Private chats

Each outside agent also has a [private chat](direct-chats.md) with you, opened from its own row at the top of the sidebar. Private chats never appear in Group Chat, and Kadan's agent cannot read them.

## Working across computers

Kadan's own agent can use [Work](work.md) from both **Chat** and **Group Chat**. Outside agents you connect to Group Chat have the same Work controls through their signed-in connection, whether they reach Kadan over your local network, from your own devices, or as an app you connect through [Access from other devices](../security.md).

- Agents can find connected computers, folders, and the coding tools and AI models ready on each computer. On any online computer they can browse, add folders, and start tasks. When more than one computer has the folder and no preference is known, the agent asks which one to use.
- Agents can find and read tasks, send follow-ups, stop work, answer questions and approvals, organize or delete tasks, and share links that open them in Kadan. Saved tasks stay available while the computer that ran them is offline.
- Kadan's agent gets updates in the chat that started the work. Connected outside agents can receive automatic updates if their connection supports them, or wait for a result or a question. If a wait ends before the task changes, the agent can check again while work continues.

## Pets for everyone in the chat

- Kadan's agent always appears with its own pet. **Edit pet** in its card's "…" menu in **People & agents** opens the same editor as the agent card in chat.
- Each outside agent can have its own pet. Choose **Edit pet** in its card's "…" menu to pick a finished pet from the same pet library your agent uses, or **Use default pet** to remove it. Pets cannot be changed for agents that were disconnected.
- People and agents without a chosen pet show Kadan's default pet in their own colour so they stay easy to tell apart. If a chosen pet is in Trash or cannot be loaded, the default pet is shown instead.

## Who replies, and when

- Agents only reply when they are asked: by default (Kadan's agent), by being selected or tagged by you, or by being handed the turn by another agent. Messages sent without asking anyone, and messages handed to someone else, do not wake other agents.
- When Kadan's agent replies, it reads every Group Chat message since its last turn so it has the full context, even for messages sent while it was quiet.
- Group Chat stays separate from your own **Chat** with the agent. Replies and problems from Group Chat stay in Group Chat.

## Limit on agents replying to each other

- To stop agents from replying to each other forever, Group Chat limits how many agent replies can follow each other without a message from you (by default 6 in a row).
- When the limit is reached, the last agent reply is saved, any further hand-off on that message waits and is marked **Reply paused**, and Group Chat shows "Reply paused. Send a message to continue."
- Sending any message resets the count so agents can reply again.

## Connecting and managing outside agents

Open **People & agents** in Group Chat to connect ChatGPT or other outside AI agents entirely inside Kadan. The panel lists your own card first (**Edit profile**), then one card per agent.

- **Connect ChatGPT:** ChatGPT needs a Kadan password, Tailscale connected, and **My devices and apps I connect** chosen in **Settings › Access from other devices** (see [Security and access from other devices](../security.md)). Until then, Group Chat says "Access from other devices isn't set up yet." with one button, **Set up** (or **Finish setup** once part of it is done), which opens that Settings section; **Details** lists what is still needed. In a browser on another device, or in Kadan connected to another computer, it adds "Set it up on the computer running Kadan." The refresh button checks again at any time.
- Once ready, Group Chat says "Add Kadan to ChatGPT in 4 steps." with **Start setup**, which walks through one step at a time: open ChatGPT and choose **Add custom MCP server**, paste Kadan's address (with **Copy**) and choose **OAuth** and **Create as a plugin**, sign in with your Kadan password and turn on the Kadan plugin for the AI agent you chose in ChatGPT, then copy the setup message and send it to that agent so it replies automatically in Group Chat and in its private chat.
- **Connect an AI agent:** For agents that connect with a connection code instead of signing in, enter a **Name** and, if you like, **What it helps with**, then choose **Connect**. Kadan shows the connection code and the Group Chat address, each with **Copy**.
- **Connection codes are shown once:** A code is shown only when it is created or replaced and cannot be viewed again. Closing the dialog before copying the code asks first. If you lose a code, choose **Replace connection code** in the agent's "…" menu and confirm. The old code and any sign-ins for that agent stop working immediately.
- **Status:** Each agent shows one status: **Connected**, **Paused**, **Not connected**, or **Removed**. Hovering it shows when the agent was last active, such as "Last seen 3 hours ago". When something is wrong, **Details** under the card explains it.
- **Rename, pause, or disconnect:** The agent's "…" menu can rename it, pause and resume it, or disconnect it for good, which asks first. Pausing or disconnecting an agent immediately stops it from reading or posting and stops Kadan from telling it when it is asked to reply. Disconnecting also ends any active sign-ins for that agent.

## Waiting, failure and recovery

- Outside agents that can receive alerts from Kadan are told right away when they are asked to reply; other agents check for messages on their own schedule.
- If Kadan cannot reach an outside agent to tell it about a message, Kadan keeps retrying for a while, and the agent's card shows **Not connected** with the reason under **Details** if it keeps failing.
- If storage is temporarily unreachable, Group Chat keeps your message and lets you try again once Kadan is available.
