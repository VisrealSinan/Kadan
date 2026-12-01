# Install and use

Kadan is one desktop app. To choose where Kadan runs, open **Settings → Computers & folders → Where Kadan runs → Change**. **Where should Kadan run?** offers two choices:

- **This computer:** Kadan and its AI models run here. Closing the window keeps it running in the system tray so your agent and other devices can still use it; choose **Quit Kadan** from the tray to stop it. This is the default for a new install.
- **Another computer:** Kadan uses Kadan already running on another computer, such as a home computer with a strong graphics card. Paste the address shown on that computer under **Settings → Access from other devices** into **Address from the other computer** and choose **Connect**. Kadan checks that the other computer answers before switching; if it can't be reached, it says so with **Try again** and leaves your current choice in place. Connected computers are remembered under **Saved computers** by name so you can choose them again later. Sign in to make this computer and its folders available for [Work](kadan/work.md).

Switching takes effect immediately. Kadan's settings live on one [Settings](settings/overview.md) page, which also opens in a browser that has signed in with the Kadan password. On the computer running Kadan, **Settings → Advanced** lets you start, stop, and restart Kadan, choose whether it starts with the app and when you sign in, and, under **More options** and **Troubleshooting**, change network access, the data folder, and the port, and see logs.

When you connect to another computer, closing the window keeps Kadan in the system tray by default. Once signed in, the tray shows **Ready for tasks**. Choose **Open Kadan** to reopen the window or **Quit Kadan** to stop tasks on this computer and take it offline. To quit automatically when you close the window, turn off **Keep this computer available when the window is closed** under **Settings → Computers & folders**. The same section lets you see and manage the computers connected to Kadan.

Kadan installed before this change keeps doing what it did: a computer that ran Kadan keeps running it with its existing data, and a Kadan app pointed at another computer keeps connecting to it.

Starting Kadan never downloads AI models or runs them. Open **Settings → AI models** to accept the licenses and download the AI models you need; each download waits for you to start it.

On Windows, Kadan runs as a native desktop app and manages its own background services. Running AI models locally on Windows requires a compatible NVIDIA graphics card and separately downloaded models. Finishing a download confirms the files are complete and verified, though individual requests still depend on available memory.

Kadan stores its settings, database, files, and downloaded models in a single data folder that you can change under **Settings → Advanced → More options** on the computer running Kadan; **Details** shows where it is. Stopping or restarting Kadan preserves all saved data.

Upgrades and service restarts can interrupt active requests. Saved conversations and durable work recover according to their feature's rules, while in-flight inference cancels cleanly when Hikari restarts. Refresh saved state before retrying uncertain work.

You can ask your agent at any time to check for Kadan updates or to update Kadan for you. When a newer release is available, the agent says so and offers to install it. If you confirm, Kadan downloads and checks the update before restarting; if the download or check fails, nothing restarts and your current version keeps running. On supported desktop installations (Linux AppImage, Windows installer, and macOS app bundle), Kadan on the computer running it, and any Kadan apps connected to it, install the update and restart automatically while keeping your settings, chats, memories, files, and downloaded AI models. Installations that cannot self-update (such as manual package or developer installations) report that plainly so you can update them manually.

Back up your data folder before replacing an installation or moving machines. [Tsuchi backups](tsuchi/backup.md) preserve agent memory and files; downloaded models can always be downloaded again from **Settings → AI models**. No automatic cloud backup is provided.
