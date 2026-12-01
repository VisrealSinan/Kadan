# Service status

Kadan shows a status line under **Settings** at the bottom of the sidebar, and one status line above the chat box, only when something needs attention. Managing the agent's saved data and AI models lives in [Settings](../settings/overview.md). The lines refresh regularly and can lag a change. Loading and connection problems must remain distinguishable from readiness.

If Kadan can't reach its storage (Tsuchi), it cannot reliably load agents or confirm that new messages were saved. A problem must not be presented as an empty collection or a successful save. In chat, the status line then says "{name} needs your help to reply." with **Open Advanced**; in the sidebar it says "Can't connect to Kadan." with **Try again**.

Chat can require an approved AI model download or attention to a part of Kadan that isn't running, in [Settings › AI models](../settings/ai-models.md). Chat readiness does not mean the AI model is already loaded or that speech, images and other abilities are ready. A later request can still wait or fail.

When the chat AI model needs downloading, the chat status line says "{name} needs your help to reply." with **Set up chat**, or **Finish setup** once a download was started and stopped; both open AI models. While the download runs it says "{name} is getting ready…". For any other AI model problem it offers **Open AI models**. The service's own explanation, when there is one, is under **Details**. The chat box stays available for notes. Replies become available after Kadan sees the finished download.

When the agent can't reply, you can still [save chat notes](saving-chat-notes.md) if storage is working. When chat returns, your agent does not answer those notes automatically. Being ready also does not prove that the agent can [start work right away](runner-availability.md).

An agent card's last-active label is based on its latest delivered reply. It does not prove that the agent is currently working or that all of its background work has finished.
