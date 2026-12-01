# Service status

Kadan stays quiet when everything is working. A status line appears under **Settings** in the sidebar—and above the chat message box—only when something needs your attention. All controls for your agent's data and AI models live in [Settings](../settings/overview.md). Status checks run regularly, so these lines can take a few seconds to update after a change. Loading and connection failures are always shown clearly rather than looking ready or empty.

## Storage unavailable

If Kadan can't reach its storage (**Tsuchi**), it cannot reliably load agents or confirm that new messages were saved. Kadan never disguises a storage problem as an empty list or a successful save:

- **In chat:** Shows "{name} needs your help to reply." with **Open Advanced**.
- **In the sidebar:** Shows "Can't connect to Kadan." with **Try again**.

## Chat and AI model readiness

Chat may need an approved AI model download—or a restart if a part of Kadan isn't running—in [Settings › AI models](../settings/ai-models.md):

- **Model not downloaded yet:** Shows "{name} needs your help to reply." with **Set up chat** (or **Finish setup** if a previous download stopped or failed); both open **AI models**.
- **Download running:** Shows "{name} is getting ready…".
- **Other AI model problems:** Offers **Open AI models**, with the underlying service message tucked under **Details**.

Even when chat isn't ready, the message box remains usable for [saving chat notes](saving-chat-notes.md) as long as storage is reachable. Once chat returns, your agent does not automatically answer notes saved while it was unavailable.

Chat readiness indicates that the chat model is downloaded and available—not that it is already loaded into memory, that speech or image abilities are ready, or that work will [start instantaneously](runner-availability.md). A later request can still wait or fail.

An agent card's last-active label reflects its most recent delivered reply; it does not mean the agent is currently working or that all background work has finished.
