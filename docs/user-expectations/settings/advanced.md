# Advanced

**Settings › Advanced** changes how Kadan starts on this computer, restarts it, and helps fix problems. Everything beyond the basics is collapsed.

## Kadan on this computer

In the Kadan app on the computer that runs Kadan, one status line says **Kadan is running on this computer**, **Kadan is starting…**, **Kadan is stopped** or **Part of Kadan isn't working**, and checks again every few seconds. Its one button is **Restart**, or **Start** while Kadan is stopped. If part of Kadan is missing from the installation, the section says "Part of Kadan is missing. Reinstall Kadan."

Two switches save as soon as they change:

- **Open Kadan when I sign in to this computer**
- **Start Kadan when I open the app**

**More options** (collapsed) holds:

- **Where Kadan keeps its data and AI models**, shown by folder name with **Choose folder**. The full location is under **Details**.
- **Let other devices on my network use Kadan**.
- **Port**.

Saving these restarts Kadan if it is running (**Save and restart**, or **Save** while stopped). Choosing a different data folder does not move files already saved; they stay in the old folder. **Undo changes** puts back the saved choices.

When Kadan runs on another computer, the section says "Kadan is running on another computer." with **Change where Kadan runs**, which opens "Where should Kadan run?". In a browser, it says that starting, stopping and restarting happen in the Kadan app on the computer where Kadan runs. Troubleshooting stays available in both cases.

## Troubleshooting

Collapsed by default. Its parts only start checking Kadan once opened.

- **Parts of Kadan** lists each part (Main service, AI agent, AI models) with its status (Running, Starting…, Stopped or Not working) and its own **Restart**. **Stop Kadan** asks first ("Chat and tasks stop working until you start Kadan again."); **Start Kadan** starts it again. These appear only in the Kadan app on the computer that runs Kadan.
- **Logs** (collapsed) shows recent messages from Kadan, filtered by part, and refreshes every few seconds.
- **This computer** shows the computer's name and graphics card, or says no graphics card was found and AI models may run slowly or fail to run.
- **Memory in use** shows how much computer and graphics card memory is in use by every app on the computer running Kadan, not only Kadan. It does not prove an AI model will fit.
- **Activity** (collapsed) shows what the AI models have worked on recently, newest first, and refreshes every few seconds. Each row shows the time, what it was (Chat reply, Image, Dictation, Reading aloud or Decision), how long it took and the result: **Done**, **Couldn't run** or **Failed**. **Everything** and one filter per kind narrow the list; long histories split into pages with **Newer** and **Older**. Choosing a row shows which AI model ran, what it was asked and what it answered, and, where known, how long the reply took to start, how fast it came and how long it was. The request ID is listed there too. The history is short and lives only while Kadan runs; restarting clears it, and old entries drop off as new ones arrive. Activity does not cancel or retry work.
- **Connect other apps** shows the address that apps working with OpenAI can use to reach Kadan's AI models, with a copy button. No API key is needed. **Read the developer reference** opens the full reference.

Kadan provides no built-in protection for these addresses beyond what is described in [Security and operator responsibility](../security.md).
