# Routines and Heartbeat

Routines let your Kadan agent handle reminders, timers, and repeating tasks automatically in the background—even when the Kadan window is closed—while **Heartbeat** lets your agent quietly check once a minute whether something genuinely needs its attention. **Kadan** runs the schedule and background agent loops, **Tsuchi** stores routines, audit logs, and heartbeat state durably, and **Hikari** supplies local Inkling 2 Mini inference and Decisions.

## What Routines can schedule

A routine combines plain-language instructions with a timing rule:

- **One-time reminders (Date & time):** Run once at a specific local date and time. If you ask your agent in chat for a reminder on a specific day without mentioning a time (for example, *"On Tuesday remind me to move the turkey"*), it defaults to **9:00 AM** local time and confirms that time clearly.
- **One-time timers (Timer):** Run once after a chosen duration in minutes or hours (with quick presets for **15 min**, **30 min**, **1 hour**, and **2 hours**, or any custom duration).
- **Repeating fixed schedules:** Repeat on an interval (**Every…** minutes or hours), **Daily**, **Weekdays**, **Weekly** on chosen days of the week, or **Monthly** on a chosen day of the month (running on the last day of shorter months).
- **Natural fuzzy repeating schedules (Around this time):** Any repeating routine can turn on **Around this time** so each occurrence lands at a slightly different minute within a window around the target time (for example, *"around 9pm"*). The default window is **±10 minutes**, and you can configure it anywhere from **1 to 180 minutes**.

Routines also offer an optional **Only run when nothing else is busy** setting. When turned on, the routine will skip or wait if you are actively chatting, an image is generating, or another routine or Work thread is already running.

There is **no Paused state** for routines. A routine is either active on its schedule or cancelled. Cancelling a routine removes its schedule so it will not run again while keeping all of its past runs in **Settled**; you can create it again anytime if you want it back.

## Creating routines

You can set up routines in two ways:

- **In chat:** Ask your agent directly for a timer, reminder, or recurring task, or ask it to list, edit, or cancel existing routines. When you ask for ongoing maintenance (such as *"make sure my machine stays up to date"*), the agent translates it into a sensible recurring routine rather than claiming to watch continuously. If you ask your agent to *"constantly be doing some work"* (or similar open-ended ongoing work) without saying how often, it replies in its own voice offering a recurring check-in routine with **Only run when nothing else is busy** turned on and asks how often you would like it to check before creating it.
- **From New thread:** Click **New thread** at the top of the sidebar and switch the toggle at the top of the page from **Work thread** to **Routine** (when the sidebar is already on **Routines**, **New thread** opens directly to **Routine**). Enter what your agent should do, optionally give it a title (Kadan names it automatically from the instructions if left blank), pick the schedule, and choose **Create routine**.

## Sidebar, editing, and audit logs

Above the Work threads list in the sidebar, the **Threads / Routines** toggle switches between coding threads and your agent's routines. When **Routines** is selected, the sidebar shows:

- **Running:** A collapsible shelf that appears only while one or more routine or Heartbeat runs are queued or actively running.
- **Upcoming:** Scheduled routines whose next run falls **Today** or **Tomorrow** in local time.
- **Later:** Scheduled routines whose next run is after Tomorrow.
- **Settled:** A collapsible shelf (always shown with its count and starting collapsed) holding completed, failed, and cancelled runs from both scheduled routines and Heartbeat wake-ups. Older history loads in pages with **Show more**.

The **Search routines** box at the top of the sidebar filters scheduled routines and runs across shelves and automatically opens any shelf with matches.

- **Viewing and editing a routine:** Clicking a routine in **Upcoming** or **Later** shows its schedule summary, next run time (marked with `~` / `Around` for natural fuzzy schedules), instructions, and recent runs. Choose **Edit** to change its title, instructions, schedule, or idle setting, or **Cancel routine** to remove the schedule while keeping past **Settled** history. If the routine changed somewhere else while you were editing, Kadan warns you and offers **Reload routine** before saving.
- **Inspecting a run audit log:** Clicking a run in **Running**, **Settled**, or a routine's recent runs opens its read-only audit log showing its status, timestamps, the instructions or Heartbeat trigger, collapsible tool actions and agent notes, and any follow-up updates. If the run posted to your main chat, **View in chat** jumps straight there; if the parent routine still exists, its header badge links back to the routine (otherwise it shows that the routine was cancelled). Active runs update live and offer **Stop**.

## Quiet background execution and autonomous handoffs

Routine runs execute in their own background log, separate from your main chat:

- **Quiet by default:** Ordinary notes and work stay inside the run's audit log and do not clutter your main conversation. Your agent only messages you in primary chat when it deliberately sends a reminder, answer, update, or heads-up.
- **Autonomous Work, T3 Code, and image handoffs:** When a routine starts a native [Work thread](work.md), a [T3 Code](plugins.md) thread, or an image generation job, it runs autonomously without pausing in **Needs input** for human approval prompts. If a delegated coding thread asks a clarifying question, your agent answers it directly on your behalf using your persona, memories, and recent chat context.
- **Genuine blockers:** If a delegated task hits something your agent cannot responsibly resolve alone—such as missing credentials, a required sign-in, or an irreversible personal choice—it stops the delegated thread cleanly and sends you a message in primary chat explaining what it needs.

## Missed schedules, priority, stopping, and failures

- **Missed schedules after sleep or downtime:**
  - **One-time reminders and timers** always catch up once as soon as Kadan is running again; if a run is delayed by two minutes or more, the agent knows how late it is and can acknowledge the delay naturally.
  - **Recurring routines** never stack multiple missed runs. If Kadan wakes up within a short relevance window (up to two hours, or half the repeat interval for short intervals), the routine catches up once with delay context; otherwise it skips cleanly straight to the next future occurrence.
- **No overlapping runs:** If a recurring routine is still running when its next scheduled time arrives, Kadan skips that overlapping trigger and moves on to the next scheduled time.
- **Interactive chat comes first:** Background routine inference yields priority to your live chat so normal conversation stays responsive.
- **Stopping an active run:** Opening a run in **Running** and choosing **Stop** cancels remaining work without undoing actions already taken (such as messages already posted or edits already made).
- **Failure visibility:** When a routine or Heartbeat run cannot finish, Kadan marks it with an error badge in **Settled**, shows a failure indicator dot on the **Routines** sidebar toggle until you open the failed run, and posts a brief plain-language heads-up in your primary chat. Opening the failed run shows what went wrong (with optional details behind **Show details**) and clears its unread indicator; you can also ask your agent in chat what happened.

## Heartbeat

**Heartbeat** is an always-on 1-minute background check powered by Hikari's local Inkling 2 Mini Decisions—no setup, toggle, or external account is required.

- **Subtle living-pet feedback:** While your agent is idle and Heartbeat is checking in, your agent's [pet](pets.md) briefly shows a subtle thinking animation. Active chat, typing, or drafting always takes priority over the Heartbeat pulse.
- **Quiet when nothing is needed:** If Heartbeat decides nothing needs attention right now, it stays completely silent—no chat message is sent and no entry is added to **Settled**.
- **Conservative and respectful:** Heartbeat only wakes your agent when there is a clear, timely, user-authorized reason (such as a pending follow-up, explicitly authorized proactive work, or an appropriate contextual check-in) that is not already covered by an upcoming routine or recent run. It waits for a **15-minute cooldown** after each wake-up finishes, respects late-night local quiet hours (**11:00 PM to 7:00 AM** unless you chatted recently), and stays paused whenever local inference is not ready, you are actively chatting, an image is generating, or a local coding thread is actively working without waiting for your input.
- **Auditable wake-ups:** Whenever Heartbeat does wake your agent, it runs quietly in the background just like a routine and leaves a read-only audit log in **Settled**, only messaging you in primary chat if it has something timely and worthwhile to share.

## Validation status

Automated unit tests cover durable storage, schedule and timezone calculations (including daylight saving time and fuzzy jitter), the routine scheduler and isolated background runner, autonomous handoff routing and cancellation, the 1-minute Heartbeat decision loop and suppression/cooldown rules, public Kadan API routes and error sanitization, and the sidebar, routine creator, detail/audit views, and pet pulse UI with mocked boundaries. Live end-to-end runs with local inference, Work threads, and real clocks are verified manually by the project owner.

See [Routines and Heartbeat architecture](../../architecture/kadan/routines.md) for service boundaries, storage contracts, and runner design.
