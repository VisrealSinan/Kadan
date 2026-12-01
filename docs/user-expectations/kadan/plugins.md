# Plugins and T3 Code

Plugins let you connect outside apps and services so your agent can use them in text chats. You set up each plugin once on the **Plugins** page and it is shared across all chats; **Tsuchi** stores saved connections and tool lists. Voice calls do not use plugins.

## Browsing plugins

Open **Plugins** in the sidebar to see your **Installed** plugins (with their status) and an **Available** catalog of plugins you can add. Once seven or more plugins are listed, a search box filters both lists by name.

Select any plugin to open its page—showing its description, status, one main action button, an on/off switch, and what it can do. Choose **Back** to return to the list.

## Connecting T3 Code

Kadan includes built-in [Work](work.md) tasks directly in the sidebar. Connecting an external T3 Code server here is optional if you already use T3 Code and want it alongside or instead of Work.

Choose **T3 Code** under **Available**:

1. Paste the link from T3 Code into **Link** and choose **Connect T3 Code**.
2. If T3 Code requires sign-in or approval, Kadan opens a sign-in page in a new browser tab. Approve access there and the plugin's status updates to **Connected**. If you close the tab early, choose **Open the sign-in page again**.
3. If you're using Kadan from another device and the sign-in page can't redirect back automatically, Kadan says "Finish connecting {name} in two steps.": copy the address from the top of that browser tab, paste it into Kadan, and choose **Finish sign-in**. If sign-in doesn't complete, Kadan reports it and offers **Sign in again**.

To add any other app that provides a link, choose **Custom plugin**, enter a **Name** and **Link**, and select **Connect**. Browser sign-in is the default unless you pick **I have an access key** or **No sign-in needed** (**Sign in with your browser instead** switches back). Saved access keys are never shown again in the browser after saving.

## Managing plugins and tools

Each installed plugin's page shows its status (**Connected**, **Needs attention**, **Not connected**, or **Off**) alongside one primary button: **Sign in to {name}** or **Connect** when disconnected, or **Open {name}** once connected.

Beside the main button:

- **On/off switch:** Turns the plugin off or back on without erasing its settings.
- **More menu:** Holds **Refresh tools** (reloads the app's tool list), **Sign out** (forgets saved sign-in details), **Open {name}** (when it isn't the primary button), and **Remove** (asks first, then deletes the plugin and its stored sign-in details).
- **What it can do:** Lists the plugin's tools in plain language with a count; technical names and the plugin link stay tucked under **Details**.
- **Connection problems:** Shown with **Sign in again** or **Try again**, with the underlying reason under **Details**.

To keep chats fast and reliable, Kadan keeps a small curated set of T3 Code tools ready at all times (listing folders and tasks, reading tasks, starting or messaging tasks, stopping tasks, and answering waiting questions). You can enable optional T3 Code tool groups—such as new and copied folders, pull requests and checks, issues, and scheduled tasks—under **Advanced › Always ready** on the T3 Code page, or choose **Use recommended settings** to reset. Your agent can also search for and call any other tool offered by a connected plugin when needed.

## How the agent works with T3 Code

When you ask your agent to write code, inspect a folder's code, or follow up on a coding task, it delegates the work to T3 Code and replies in chat with a link to the task so you can follow progress, review changes, and answer prompts.

- **Background completion:** When an agent-started T3 Code task finishes, fails, or stops, your agent reports back in the same chat automatically without waiting for you to message first.
- **Questions mid-run:** If a T3 Code task pauses to ask a clarifying question, Kadan wakes your agent in chat so it can relay the question and send your answer back.
- **Stopping work:** **Stop** in chat cancels only Kadan's reply—it does not stop a T3 Code task already running. Ask your agent to stop the task, or stop it directly in T3 Code.
- **Chats in Trash:** Background updates for a chat moved to Trash are dropped.
- **Unavailable services:** If a connected service is offline, paused, or needs sign-in again, the agent sees the error and lets you know to check **Plugins**.

See [Agent actions](agent-actions.md), [Stopping chat work](stopping-chat-work.md), and [Security and remote access](../security.md).

## Validation status

End-to-end connection, OAuth browser approval, live T3 Code task launch, and background wakeup delivery are verified manually by the project owner. Automated tests cover storage, protocol handling, tool binding, and watcher state transitions using mocked boundaries.
