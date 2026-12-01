# Plugins and T3 Code

Kadan lets you connect outside apps and services as **plugins** so your agent can use them in text chats. Plugins are set up once on Kadan's **Plugins** page and shared across all chats; Tsuchi stores the saved connections and tool lists. Voice calls do not use plugins.

## Browsing plugins

Open **Plugins** in the sidebar. The page lists **Installed** plugins with their status and an **Available** catalog of plugins you can add. Once there are seven or more plugins, a search box filters both lists by name. Choosing a plugin opens its page with its description, status, one main button, an on/off switch, and what it can do. **Back** returns to the list.

## Connecting T3 Code

Kadan also includes built-in [Work](work.md) tasks directly in the sidebar. Connecting an outside T3 Code server here remains optional for people who already use T3 Code and want it alongside or instead of Work.

Choose **T3 Code** under **Available**:

1. Paste the link from T3 Code into **Link** and choose **Connect T3 Code**.
2. If T3 Code asks you to sign in or approve access, Kadan opens a sign-in page in a new browser tab. Approve access there; the plugin's status switches to **Connected**. **Open the sign-in page again** reopens it if the tab was closed. If you opened Kadan from another device and the sign-in page cannot return to Kadan, Kadan says "Finish connecting {name} in two steps.": copy the address at the top of that tab, paste it into Kadan, and choose **Finish sign-in**. If sign-in does not finish, Kadan says so and offers **Sign in again**.

Choose **Custom plugin** to add any other app that gives you a link: enter a **Name** and the **Link**, then choose **Connect**. Browser sign-in is used unless you choose **I have an access key** or **No sign-in needed**; **Sign in with your browser instead** goes back. Saved keys are never shown back in the browser after you save them.

## Managing plugins and tools

Each installed plugin's page shows its status (**Connected**, **Needs attention**, **Not connected**, or **Off**) and one main button: **Sign in to {name}** or **Connect** while it is not connected, or **Open {name}** once it is. Next to it:

- The on/off switch turns the plugin off or back on without deleting its settings.
- **More** holds **Refresh tools** (reload the list of tools the app offers), **Sign out** (forget stored sign-in details), **Open {name}** when it is not the main button, and **Remove**, which asks first and then removes the plugin and its stored sign-in details.
- **What it can do** lists the plugin's tools in plain words, with a count. Their technical names and the plugin's link sit under **Details**.
- If the plugin can't connect, the page says so with **Sign in again** or **Try again**, and the reason sits under **Details**.

To keep chats fast and reliable, Kadan keeps a small curated set of T3 Code tools ready at all times (listing folders and tasks, reading tasks, starting or messaging tasks, stopping tasks, and answering waiting questions). Optional T3 Code tool groups, such as new and copied folders, pull requests and checks, issues, and scheduled tasks, can be switched on under **Advanced** › **Always ready** on the T3 Code page; **Use recommended settings** goes back to the recommended set. The agent can also search and call any other tool offered by a connected plugin when it needs one.

## How the agent works with T3 Code

When you ask the agent to write code, look into a folder's code, or follow up on a coding task, it hands the work to T3 Code and replies in chat with a link to the T3 Code task, where you can watch progress, review changes, and answer requests.

- **Background completion:** When a T3 Code task that the agent started finishes, fails, or is stopped, the agent reports what happened in the same chat without waiting for another message from you.
- **Questions mid-run:** If a T3 Code task pauses to ask a clarifying question, Kadan wakes the agent in chat so it can relay the question to you and pass your answer back to T3 Code.
- **Stopping work:** **Stop** in chat cancels only Kadan's reply; it does not stop a T3 Code task already running. Ask the agent to stop the task, or stop it directly in T3 Code.
- **Chats in Trash:** Background updates for a chat that has been moved to Trash are dropped.
- **Unavailable services:** If a connected service is offline, paused, or needs sign-in again, the agent sees the error and lets you know to check **Plugins**.

See [Agent actions](agent-actions.md), [Stopping chat work](stopping-chat-work.md), and [security and operator responsibility](../security.md).

## Validation status

End-to-end connection, OAuth browser approval, live T3 Code task launch, and background wakeup delivery are verified by the project owner's manual testing. Automated tests cover storage, protocol handling, tool binding, and watcher state transitions using mocked boundaries.
