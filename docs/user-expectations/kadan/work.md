# Work threads and coding assistants

Kadan's **Work** workspace brings together threads from all computers registered with the same Kadan Server. You can see, search, read, organize, and delete those threads from any connected Kadan Desktop app or signed-in browser on your local network or private Tailscale network. Each thread works in its project folder on the computer you chose. Tsuchi on Kadan Server saves your projects, threads, transcripts, and pending requests, so they remain available when the computer doing the work goes offline.

## Sidebar buckets

Work threads appear in Kadan's sidebar in the same layout as T3 Code: your active threads at the top, with collapsible **Working**, **Snoozed**, and **Settled** shelves below them.

1. **Default (active list):** Threads that have finished work or need your attention, newest first. Each row shows the project, how long ago it changed, the thread title, its status (such as **Needs input**, **Done**, or **Failed**), and the coding assistant's icon. Threads paused on a question or approval are marked **Needs input**.
2. **Working:** Threads currently running an active turn. The shelf only appears while something is running and starts expanded.
3. **Snoozed:** Threads set aside for a chosen duration or until a chosen time, soonest to wake first, each showing how long is left. When the snooze expires, Kadan automatically moves the thread back to the active list even if your browser is closed. You can wake a snoozed thread early from its row or from the thread. The shelf only appears when something is snoozed.
4. **Settled:** Completed or older threads tucked out of the active workspace. The shelf is always shown with its count, starts collapsed, and loads older threads in pages with **Show more**. Move a thread back to the active list with **Un-settle** on its row or **Unsettle** in the thread.

Each shelf shows a count and opens or closes with a click; Kadan remembers which shelves you left open on that browser. Hovering an active thread offers **Settle** without opening it.

When two or more computers are registered, sidebar rows show **Project · Computer** and mark threads whose computer is offline. The **Search** box at the top of the sidebar filters every bucket by thread title, project, coding assistant, or computer name, and opens any shelf that has matches.

## Starting a thread and managing settings

Click the **New thread** button (pencil) at the top of the sidebar to open a new coding thread directly—no title or setup form required. The page asks "What should we build in *project*?" with the composer below it. Choose a project folder and model right there and send your first message; Kadan automatically names the thread from your prompt.

- **Projects:** The picker under the composer groups saved projects by computer and shows which computers are online. Choosing a project also chooses its computer. Use **Add folder…** or **Add folder on [computer]…** to register a folder. In Kadan Desktop, adding a folder on the current computer opens its usual folder picker. For another online computer, or when using a browser, Kadan opens a folder browser where you can browse Linux folders or Windows drives. Choose **Manage projects** or open **Settings → Projects** to manage saved folders. Removing a project removes its saved threads from Kadan and leaves the folder and its files in place.
- **Model picker:** The model button in the composer opens a picker laid out like T3 Code's:
  - A column of coding assistant icons on the left, with **Favorites** at the top. Assistants that are not ready are dimmed; selecting one explains what is needed and offers **Open settings**.
  - A searchable model list in the middle showing the models currently reported by each coding assistant on the selected computer. Search covers every assistant. Star a model to add it to **Favorites** (remembered on that browser). The first nine models can be picked with **Ctrl+1**–**Ctrl+9**, and the arrow keys and **Enter** work too.
  - A **Reasoning** column on the right listing the levels that model supports (for example Minimal, Low, Medium, High, Extra High), with each model's default level labelled (**Inkling** defaults to **High**). Choosing a level selects that model with that level. Models without reasoning levels say so.
  - A footer showing whether the assistant is ready, with **Manage assistants**.

  The chosen model and reasoning level are saved with the thread and remembered for your next new thread. The model cannot be changed while a turn is running. If you switch to a computer where the selected assistant is missing or signed out, Kadan keeps that assistant selected, explains what is needed, and disables **Send** until you choose a ready assistant or make the selected one available.
- **Coding assistants:** Manage connections under **Settings → Coding assistants** for **Inkling**, **Codex**, **Claude Code**, **Antigravity**, and **Grok**.
  - **Default access:** At the top of **Settings → Coding assistants**, choose whether new coding threads (including threads started by your chat agent) start in **Full access** (the default) or **Supervised** mode.
  - **Inkling** is ready on every online Work computer once Inkling 2 Mini is downloaded on Kadan Server. Hikari runs the model on Kadan Server, so the other computers need neither a model download nor an external account.
  - An external assistant must be installed on the computer doing the work. It can use a sign-in saved through Kadan or fall back to an existing sign-in on that computer. You can sign in or out from **Settings → Coding assistants**. Kadan keeps saved sign-in details private.

## Managing computers

Open **Settings → Computers** to see each computer's online or offline status, operating system, and whether it is the **Host** or **Connected**. You can rename computers, check which coding assistants are ready on each one, and add or remove its project folders. On the current Connected computer, **Keep this computer available for Work in the background** controls whether closing the window leaves Kadan in the system tray.

**Revoke** disconnects a Connected computer immediately and keeps its saved Work available. Sign in again on that computer to resume using it. **Remove computer** is available when a computer is offline and also removes its saved projects and Work threads from Kadan. Its folders and files stay on disk.

## Working in a thread

Opening a thread shows its title, **Project · Computer**, and status at the top, with **Snooze**, **Settle** (or **Unsettle**), and **Delete** buttons. Threads launched by an agent show **Started by** followed by the agent's name when available. The activity stream fills the page, and the composer with the model picker sits at the bottom with the project folder beneath it.

- **Live progress:** Assistant output, thinking progress, tool actions, and changed files stream into the thread as work runs and remain saved if you reload or restart Kadan. While an assistant is actively thinking, its live reasoning expands in place so you can follow along, then collapses into a compact summary row once it moves to tools, writes its reply, or finishes—and you can click any thinking row to expand or collapse it at any time. Context usage appears quietly in the footer beneath the composer rather than inside the conversation stream.
- **Screenshots and mockups:** In **Inkling (Local)** threads, you can attach PNG or JPEG screenshots with the paperclip button in the thread composer—and Inkling can also inspect image files or rendered screenshots inside your project folder directly—without needing an external vision service.
- **Questions, approvals, and Full access:** By default, new coding threads start in **Full access** mode so assistants can run commands and actions directly without pausing for approval prompts (including when started by your always-on chat agent). You can change the default for new threads to **Supervised** at the top of **Settings → Coding assistants**, or toggle **Full access** / **Supervised** for any individual thread in the composer bar. When a thread is in **Supervised** mode—or whenever a coding assistant asks a direct question—the thread moves to **Default** with an inline card where you can approve, approve for the session, decline, pick an option, or type an answer, while standard read-only, build, and test commands run automatically.
- **Long threads and memory limits:** **Inkling (Local)** does not impose arbitrary short reply caps that cut off large edits or deep reasoning. When a long thread approaches the active local memory window, Kadan first trims older completed thinking traces and stale tool output, and if more room is needed explicitly summarizes earlier steps into a working-memory checkpoint (keeping the goal, modified files, verified checks, open blockers, and next steps) rather than silently dropping messages. If a single request still does not fit available local memory or the active context limit, Kadan stops cleanly and explains what to do next instead of truncating or switching models.
- **Follow-ups and stopping:** While a thread is idle, send a new message to continue the same session. While it is running, you can **Steer** (when the assistant supports live updates), **Queue** a follow-up turn, or **Stop** active work with the stop button that replaces send. Stopping cancels active work without undoing edits already made.
- **Offline computers:** Once Kadan shows a computer as offline, attempts to start a thread, send a message, or browse its folders fail immediately with a notice to open Kadan there. You can still read, organize, and delete existing threads. If a computer loses its connection during work and stays offline, Kadan Server marks the interrupted turn as failed after waiting for it to reconnect. Saved activity stays in the thread. Once the computer is back online, review the last saved activity and send a follow-up if needed.
- **Deleting a thread:** Deleting a thread removes its saved transcript while leaving your project folder untouched.

## Delegation from chat

You can ask your Kadan agent in **Chat** or **Group Chat** to start and manage Work on any online computer and reply with a link to the thread. If a project is registered on more than one computer and you have no preference for it, the agent asks which computer to use. When you give the Kadan agent a standing preference for a project, it saves that preference to memory for future requests. [Connected external agents](group-chat.md#working-across-computers) can also use Work.

- **Automatic updates:** When an agent-started Work thread finishes, fails, stops, or pauses for a question or approval, Kadan automatically wakes your agent in the same chat conversation to report the result or relay the question. Background agent-started Inkling Work turns yield priority to your live chat so normal conversation stays responsive.
- **Autonomous runs from Routines:** Work threads started by a background [Routine](routines.md) always run in **Full access** mode so they never stall waiting in **Needs input** for approval prompts, and any clarifying questions are answered by the routine itself using your saved context (stopping cleanly and messaging you in chat only if a genuine blocker requires your input).
- **Optional T3 Code plugin:** If you prefer using an external T3 Code server, the [T3 Code plugin](plugins.md) remains available under **Plugins** and can be used alongside or instead of native Work.

## Validation status

Automated checks cover saved Work surviving upgrades, keeping work on the chosen computer, folder browsing, assistant readiness, offline recovery, thread organization and search, and Work updates for connected agents. Live runs across computers with Inkling or external coding assistants are part of the project owner's manual validation.
